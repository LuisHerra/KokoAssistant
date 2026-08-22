"""
koko.tools.timer_tool
=====================
CRUD timer and alarm manager for KokoAssistant.

Features
--------
- Timers  : countdown (e.g. "5 minutes")
- Alarms  : absolute time (e.g. "at 08:00")
- CRUD    : create, list, cancel, cancel_all
- Persist : ~/.koko/timers.json survives app restarts
- Notify  : calls speak_fn callback when a timer fires (TTS)
- Daemon  : background thread checks every second

Public API
----------
TimerTool(speak_fn=None) — pass the orchestrator's speak() as callback
execute(params)           — intent dispatch

params examples
---------------
create timer : {"action": "create", "type": "timer", "seconds": 300}
create alarm : {"action": "create", "type": "alarm", "raw_time": "08:00"}
list         : {"action": "list"}
cancel       : {"action": "cancel", "timer_id": 1}
cancel_all   : {"action": "cancel_all"}
"""

import json
import logging
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from koko.tools.base import BaseTool, ToolResult

logger = logging.getLogger(__name__)

KOKO_DIR = Path.home() / ".koko"
TIMERS_FILE = KOKO_DIR / "timers.json"

_lock = threading.Lock()


# ── Data model ─────────────────────────────────────────────────────────────────
def _now_ts() -> float:
    return time.time()


def _load_timers() -> List[Dict]:
    try:
        if TIMERS_FILE.exists():
            with open(TIMERS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception as e:
        logger.warning(f"Could not load timers: {e}")
    return []


def _save_timers(timers: List[Dict]) -> None:
    try:
        KOKO_DIR.mkdir(parents=True, exist_ok=True)
        with open(TIMERS_FILE, "w", encoding="utf-8") as f:
            json.dump(timers, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.warning(f"Could not save timers: {e}")


def _next_id(timers: List[Dict]) -> int:
    return max((t["id"] for t in timers), default=0) + 1


def _parse_alarm_time(raw: str) -> Optional[float]:
    """
    Parse an absolute time string like '08:00', '8h30', 'a las 9', '3 de la tarde' → Unix timestamp.
    Always returns the NEXT occurrence of that time (today or tomorrow).
    Supports AM/PM and Spanish time-of-day expressions (mañana, tarde, noche).
    """
    raw = raw.strip().lower()
    # Extract HH:MM or H:MM
    m = re.search(r"(\d{1,2})[h:](\d{2})", raw)
    if not m:
        m = re.search(r"(\d{1,2})", raw)
        if not m:
            return None
        hour, minute = int(m.group(1)), 0
    else:
        hour, minute = int(m.group(1)), int(m.group(2))

    # m-1 Fix: detectar PM / tarde / noche para ajustar hora
    is_pm = any(w in raw for w in ["pm", "tarde", "noche", "p.m"])
    is_am = any(w in raw for w in ["am", "mañana", "madrugada", "a.m"])
    if is_pm and hour < 12:
        hour += 12
    elif is_am and hour == 12:
        hour = 0

    now = datetime.now()
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return target.timestamp()


def _format_remaining(fire_at: float) -> str:
    remaining = max(0, fire_at - _now_ts())
    m, s = divmod(int(remaining), 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}h {m}m {s}s"
    if m:
        return f"{m}m {s}s"
    return f"{s}s"


# ── Background monitor ─────────────────────────────────────────────────────────
class _TimerDaemon(threading.Thread):
    def __init__(self, speak_fn: Optional[Callable[[str], None]] = None):
        super().__init__(daemon=True, name="KokoTimerDaemon")
        self.speak_fn = speak_fn
        self._stop_event = threading.Event()

    def run(self):
        logger.info("TimerDaemon started.")
        while not self._stop_event.is_set():
            time.sleep(1)
            self._check()

    def _check(self):
        with _lock:
            timers = _load_timers()
            changed = False
            for t in timers:
                if t.get("fired") or t.get("cancelled"):
                    continue
                if _now_ts() >= t["fire_at"]:
                    t["fired"] = True
                    changed = True
                    label = t.get("label", f"Temporizador #{t['id']}")
                    self._notify(label)
            if changed:
                _save_timers(timers)

    def _notify(self, label: str):
        msg = f"[Timer] {label} completado."
        logger.info(msg)
        if self.speak_fn:
            try:
                self.speak_fn(msg)
            except Exception as e:
                logger.warning(f"TimerDaemon speak failed: {e}")


# Global daemon — started on first TimerTool instantiation
_daemon: Optional[_TimerDaemon] = None


def _ensure_daemon(speak_fn=None):
    global _daemon
    if _daemon is None or not _daemon.is_alive():
        _daemon = _TimerDaemon(speak_fn=speak_fn)
        _daemon.start()


# ── Tool ───────────────────────────────────────────────────────────────────────
class TimerTool(BaseTool):
    """
    CRUD timer and alarm manager.
    Intent name: 'timer_alarm'
    """

    name = "timer_alarm"
    description = "Create, list, and cancel timers and alarms. Notifies via TTS when they fire."

    def __init__(self, speak_fn: Optional[Callable[[str], None]] = None):
        self.speak_fn = speak_fn
        _ensure_daemon(speak_fn)

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        action = params.get("action", "list")
        lang = params.get("lang", "es")

        if action == "create":
            return self._create(params, lang)
        elif action == "list":
            return self._list(lang)
        elif action == "cancel":
            return self._cancel(params, lang)
        elif action == "cancel_all":
            return self._cancel_all(lang)
        else:
            return ToolResult(success=False, result_text=f"Acción desconocida: '{action}'.")

    def _create(self, params: Dict, lang: str) -> ToolResult:
        timer_type = params.get("type", "timer")
        label = params.get("label", "")

        with _lock:
            timers = _load_timers()

            if timer_type == "alarm":
                raw_time = params.get("raw_time", "")
                fire_at = _parse_alarm_time(raw_time)
                if not fire_at:
                    return ToolResult(success=False, result_text=f"No pude entender la hora '{raw_time}'.")
                alarm_dt = datetime.fromtimestamp(fire_at).strftime("%H:%M")
                label = label or f"Alarma a las {alarm_dt}"
            else:
                seconds = int(params.get("seconds", 0))
                raw_time = params.get("raw_time", "")
                if not seconds and raw_time:
                    # Try to parse "5 minutos", "30 segundos"
                    m = re.search(r"(\d+)\s*min", raw_time)
                    s = re.search(r"(\d+)\s*seg", raw_time)
                    seconds = (int(m.group(1)) * 60 if m else 0) + (int(s.group(1)) if s else 0)
                if not seconds:
                    return ToolResult(success=False, result_text="No pude determinar la duración del temporizador.")
                fire_at = _now_ts() + seconds
                mins, secs = divmod(seconds, 60)
                label = label or (f"Temporizador {mins}m {secs}s" if mins else f"Temporizador {secs}s")

            tid = _next_id(timers)
            entry = {"id": tid, "type": timer_type, "fire_at": fire_at, "label": label,
                     "fired": False, "cancelled": False, "created_at": _now_ts()}
            timers.append(entry)
            _save_timers(timers)

        if timer_type == "alarm":
            msg = (f"Alarma #{tid} programada: {label}." if lang != "en"
                   else f"Alarm #{tid} set: {label}.")
        else:
            remaining = _format_remaining(fire_at)
            msg = (f"Temporizador #{tid} iniciado: {label} ({remaining})." if lang != "en"
                   else f"Timer #{tid} started: {label} ({remaining}).")

        return ToolResult(success=True, result_text=msg, data={"timer_id": tid})

    def _list(self, lang: str) -> ToolResult:
        with _lock:
            timers = _load_timers()

        active = [t for t in timers if not t.get("fired") and not t.get("cancelled")]
        if not active:
            msg = "No hay temporizadores ni alarmas activos." if lang != "en" else "No active timers or alarms."
            return ToolResult(success=True, result_text=msg)

        lines = []
        for t in active:
            remaining = _format_remaining(t["fire_at"])
            lines.append(f"  #{t['id']} — {t['label']} (faltan {remaining})")

        header = f"Tienes {len(active)} activo(s):" if lang != "en" else f"You have {len(active)} active:"
        return ToolResult(success=True, result_text=header + "\n" + "\n".join(lines))

    def _cancel(self, params: Dict, lang: str) -> ToolResult:
        tid = params.get("timer_id")
        with _lock:
            timers = _load_timers()
            found = False
            for t in timers:
                if (tid is None or t["id"] == tid) and not t.get("fired") and not t.get("cancelled"):
                    t["cancelled"] = True
                    found = True
                    if tid is not None:
                        break
            _save_timers(timers)

        if found:
            if tid is not None:
                msg = (f"Temporizador #{tid} cancelado." if lang != "en" else f"Timer #{tid} cancelled.")
            else:
                msg = ("Último temporizador cancelado." if lang != "en" else "Last timer cancelled.")
        else:
            msg = (f"No encontré el temporizador #{tid}." if lang != "en" else f"Timer #{tid} not found.")
        return ToolResult(success=found, result_text=msg)

    def _cancel_all(self, lang: str) -> ToolResult:
        with _lock:
            timers = _load_timers()
            n = sum(1 for t in timers if not t.get("fired") and not t.get("cancelled"))
            for t in timers:
                t["cancelled"] = True
            _save_timers(timers)
        msg = (f"{n} temporizador(es) cancelado(s)." if lang != "en" else f"{n} timer(s) cancelled.")
        return ToolResult(success=True, result_text=msg)
