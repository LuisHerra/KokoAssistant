"""
koko.tools.timer_tool
=====================
CRUD timer, alarm, and recurring reminder manager for KokoAssistant.

Features
--------
- Timers  : countdown (e.g. "5 minutes")
- Alarms  : absolute time (e.g. "at 08:00")
- Repeat  : recurring alarms/timers ("none", "daily", "weekdays", "interval")
- Context : descriptive labels ("tomar agua", "reunión de equipo")
- CRUD    : create, list, cancel, cancel_all
- Persist : ~/.koko/timers.json survives app restarts
- Notify  : calls speak_fn callback when a timer fires (TTS)
- Daemon  : background thread checks every second & automatically reschedules recurring timers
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


def _compute_next_fire_at(fire_at: float, repeat: str, interval_seconds: int = 0) -> float:
    """Computes the next timestamp for a recurring timer/alarm."""
    dt = datetime.fromtimestamp(fire_at)
    now = datetime.now()

    if repeat == "daily":
        next_dt = dt + timedelta(days=1)
        while next_dt <= now:
            next_dt += timedelta(days=1)
        return next_dt.timestamp()

    elif repeat == "weekdays":
        # Monday=0, Tuesday=1, ... Friday=4, Saturday=5, Sunday=6
        next_dt = dt + timedelta(days=1)
        while next_dt <= now or next_dt.weekday() >= 5:
            next_dt += timedelta(days=1)
        return next_dt.timestamp()

    elif repeat == "interval" and interval_seconds > 0:
        next_ts = fire_at + interval_seconds
        while next_ts <= _now_ts():
            next_ts += interval_seconds
        return next_ts

    return fire_at + 86400.0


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
                    label = t.get("label", f"Temporizador #{t['id']}")
                    repeat = t.get("repeat", "none")
                    self._notify(label, repeat)

                    if repeat in ("daily", "weekdays", "interval"):
                        # Automatically reschedule
                        int_sec = t.get("interval_seconds", 0)
                        t["fire_at"] = _compute_next_fire_at(t["fire_at"], repeat, int_sec)
                        t["last_fired_at"] = _now_ts()
                        t["fired"] = False
                        logger.info(f"[Timer] Rescheduled recurring #{t['id']} to next fire_at={t['fire_at']}")
                    else:
                        t["fired"] = True
                    changed = True

            if changed:
                _save_timers(timers)

    def _notify(self, label: str, repeat: str = "none"):
        if repeat == "daily":
            msg = f"[Alarma Diaria] {label}."
        elif repeat == "weekdays":
            msg = f"[Alarma Laboral] {label}."
        elif repeat == "interval":
            msg = f"[Recordatorio Periódico] {label}."
        else:
            msg = f"[Aviso] {label}."

        logger.info(msg)
        try:
            from koko.utils.notifications import show_toast
            show_toast(title="Alarma / Recordatorio Koko", message=label)
        except Exception as toast_e:
            logger.debug(f"Toast notification failed: {toast_e}")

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
    CRUD timer, alarm, and recurring reminder manager.
    Intent name: 'timer_alarm'
    """

    name = "timer_alarm"
    description = "Create, list, and cancel timers, alarms, and recurring reminders with custom labels."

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
        label = params.get("label", "").strip()
        repeat = params.get("repeat", "none").lower()

        with _lock:
            timers = _load_timers()

            if timer_type == "alarm":
                raw_time = params.get("raw_time", "")
                fire_at = _parse_alarm_time(raw_time)
                if not fire_at:
                    return ToolResult(success=False, result_text=f"No pude entender la hora '{raw_time}'.")
                alarm_dt = datetime.fromtimestamp(fire_at).strftime("%H:%M")
                if not label:
                    if repeat == "daily":
                        label = f"Alarma diaria a las {alarm_dt}"
                    elif repeat == "weekdays":
                        label = f"Alarma de lunes a viernes a las {alarm_dt}"
                    else:
                        label = f"Alarma a las {alarm_dt}"
                interval_seconds = 0
            else:
                seconds = int(params.get("seconds", 0))
                raw_time = params.get("raw_time", "")
                if not seconds and raw_time:
                    m_hrs = re.search(r"(\d+)\s*(?:hora|h)", raw_time)
                    m = re.search(r"(\d+)\s*min", raw_time)
                    s = re.search(r"(\d+)\s*seg", raw_time)
                    seconds = (
                        (int(m_hrs.group(1)) * 3600 if m_hrs else 0)
                        + (int(m.group(1)) * 60 if m else 0)
                        + (int(s.group(1)) if s else 0)
                    )
                if not seconds:
                    return ToolResult(success=False, result_text="No pude determinar la duración del temporizador.")
                fire_at = _now_ts() + seconds
                interval_seconds = seconds
                mins, secs = divmod(seconds, 60)
                hrs, mins = divmod(mins, 60)
                dur_str = f"{hrs}h {mins}m" if hrs else (f"{mins}m {secs}s" if mins else f"{secs}s")
                if not label:
                    if repeat == "interval":
                        label = f"Recordatorio recurrente cada {dur_str}"
                    else:
                        label = f"Temporizador de {dur_str}"

            tid = _next_id(timers)
            entry = {
                "id": tid,
                "type": timer_type,
                "fire_at": fire_at,
                "repeat": repeat,
                "interval_seconds": interval_seconds,
                "label": label,
                "fired": False,
                "cancelled": False,
                "created_at": _now_ts(),
            }
            timers.append(entry)
            _save_timers(timers)

        # Format spoken response
        rep_suffix = ""
        if repeat == "daily":
            rep_suffix = " (repetir todos los días)" if lang != "en" else " (repeats daily)"
        elif repeat == "weekdays":
            rep_suffix = " (de lunes a viernes)" if lang != "en" else " (Monday to Friday)"
        elif repeat == "interval":
            rep_suffix = " (recurrente)" if lang != "en" else " (recurring interval)"

        if timer_type == "alarm":
            msg = (
                f"Alarma #{tid} programada: {label}{rep_suffix}."
                if lang != "en" else
                f"Alarm #{tid} scheduled: {label}{rep_suffix}."
            )
        else:
            remaining = _format_remaining(fire_at)
            msg = (
                f"Temporizador #{tid} iniciado: {label} (faltan {remaining}){rep_suffix}."
                if lang != "en" else
                f"Timer #{tid} started: {label} ({remaining} remaining){rep_suffix}."
            )

        return ToolResult(success=True, result_text=msg, data={"timer_id": tid, "repeat": repeat, "label": label})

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
            repeat_tag = ""
            rep = t.get("repeat", "none")
            if rep == "daily":
                repeat_tag = " [Diario]"
            elif rep == "weekdays":
                repeat_tag = " [Lunes a Viernes]"
            elif rep == "interval":
                repeat_tag = " [Recurrente]"

            lines.append(f"  #{t['id']} — {t['label']}{repeat_tag} (faltan {remaining})")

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
                msg = f"Temporizador #{tid} cancelado." if lang != "en" else f"Timer #{tid} cancelled."
            else:
                msg = "Último temporizador cancelado." if lang != "en" else "Last timer cancelled."
        else:
            msg = f"No encontré el temporizador #{tid}." if lang != "en" else f"Timer #{tid} not found."
        return ToolResult(success=found, result_text=msg)

    def _cancel_all(self, lang: str) -> ToolResult:
        with _lock:
            timers = _load_timers()
            n = sum(1 for t in timers if not t.get("fired") and not t.get("cancelled"))
            for t in timers:
                t["cancelled"] = True
            _save_timers(timers)
        msg = f"{n} temporizador(es) cancelado(s)." if lang != "en" else f"{n} timer(s) cancelled."
        return ToolResult(success=True, result_text=msg)
