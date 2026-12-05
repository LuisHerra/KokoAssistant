"""
Mandatory confirmation for dangerous actions (Phase 0).

A dangerous action (running commands, deleting/moving files, shutting down,
sending messages, git push…) is not executed straight away: the orchestrator
stores it as *pending* and returns `confirmation_required` with an id. The UI
(the island's Danger view) asks the user and calls `confirm_action(id, approved)`.

Rules:
  * Pending actions expire after `TTL_S` seconds and are single-use.
  * They are not tied to any setting: there's no way to "always allow" a
    dangerous action.
"""
from __future__ import annotations

import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

TTL_S = 120.0

_RUN_COMMAND_ACTIONS = {"execute_command", "run_command", "cmd", "terminal", "powershell"}
_CLOSE_ACTIONS = {"close", "cerrar", "kill", "terminate", "finalizar", "stop", "detener", "quit", "exit"}
_DESTRUCTIVE_FILE_ACTIONS = {
    "delete", "eliminar", "delete_file", "delete_dir", "move", "mover", "move_out",
    "rename", "renombrar", "overwrite",
}
_DANGEROUS_GIT = {"push", "force_push", "checkout", "merge", "reset", "rebase"}
_SEND_ACTIONS = {"send", "enviar", "send_message", "send_email", "reply", "responder", "forward"}
_EXEC_EXTS = {".exe", ".bat", ".cmd", ".ps1", ".sh", ".py", ".vbs", ".msi"}


def _short(v: Any, n: int = 80) -> str:
    s = str(v or "").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def classify(tool_name: str, params: Dict[str, Any], lang: str = "es") -> Optional[Dict[str, str]]:
    """
    Returns {"title", "detail", "confirm_label"} if the action needs confirmation, or None.
    `tool_name` is the intent value (e.g. "system_action", "file_ops", "shutdown").
    """
    es = lang != "en"
    action = str(params.get("action", "") or "").lower()
    target = params.get("target") or params.get("path") or params.get("app") or params.get("process") or ""

    if tool_name in ("system_action", "execute"):
        command = params.get("command")
        is_exec_file = str(target).lower().endswith(tuple(_EXEC_EXTS))
        if command or action in _RUN_COMMAND_ACTIONS or (action == "execute" and (not is_exec_file or tool_name == "execute")):
            cmd = command or target
            return {
                "title": "¿Ejecutar este comando?" if es else "Run this command?",
                "detail": _short(cmd, 120),
                "confirm_label": "Ejecutar" if es else "Run",
            }
        if action == "execute" and is_exec_file:
            return {
                "title": "¿Abrir este programa?" if es else "Launch this program?",
                "detail": _short(target),
                "confirm_label": "Abrir" if es else "Launch",
            }
        if action in _CLOSE_ACTIONS:
            return {
                "title": f"¿Cerrar {_short(target, 40)}?" if es else f"Close {_short(target, 40)}?",
                "detail": "Puedes perder cambios sin guardar." if es else "Unsaved changes may be lost.",
                "confirm_label": "Cerrar" if es else "Close",
            }
        if action in _DESTRUCTIVE_FILE_ACTIONS:
            tool_name = "file_ops"  # handled below

    if tool_name == "file_ops" and action in _DESTRUCTIVE_FILE_ACTIONS:
        verb_es = "borrar" if action.startswith(("delete", "elimin")) else "mover" if action.startswith(("mov",)) else "modificar"
        verb_en = "delete" if action.startswith(("delete", "elimin")) else "move" if action.startswith(("mov",)) else "modify"
        dest = params.get("destination") or params.get("new_name") or ""
        detail = _short(target) + (f" → {_short(dest, 40)}" if dest else "")
        return {
            "title": f"¿Seguro que quieres {verb_es} esto?" if es else f"Are you sure you want to {verb_en} this?",
            "detail": detail,
            "confirm_label": verb_es.capitalize() if es else verb_en.capitalize(),
        }

    if tool_name == "shutdown":
        if action in ("cancel", "cancelar", "abort", "status"):
            return None  # cancelling a scheduled shutdown is not dangerous
        what = action or params.get("mode") or "shutdown"
        return {
            "title": "¿Apagar o reiniciar el equipo?" if es else "Shut down or restart the computer?",
            "detail": _short(what),
            "confirm_label": "Confirmar" if es else "Confirm",
        }

    if tool_name == "git_control":
        cmd = str(params.get("command", "") or "").lower()
        if cmd in _DANGEROUS_GIT:
            return {
                "title": f"¿Ejecutar git {cmd}?" if es else f"Run git {cmd}?",
                "detail": _short(params.get("repo") or params.get("path") or params.get("branch") or ""),
                "confirm_label": "Ejecutar" if es else "Run",
            }

    if tool_name == "claude_code":
        proj = params.get("project") or "?"
        return {
            "title": f"¿Dejar que Claude Code trabaje en {_short(proj, 40)}?" if es else f"Let Claude Code work on {_short(proj, 40)}?",
            "detail": _short(params.get("task", ""), 140),
            "confirm_label": "Empezar" if es else "Start",
        }

    if tool_name in ("whatsapp", "email"):
        if tool_name == "email" and action and action not in _SEND_ACTIONS:
            return None  # read/search emails: no confirmation needed
        to = params.get("contact") or params.get("to") or params.get("recipient") or ""
        body = params.get("message") or params.get("body") or params.get("text") or ""
        return {
            "title": (f"¿Enviar mensaje a {_short(to, 40)}?" if es else f"Send message to {_short(to, 40)}?"),
            "detail": _short(re.sub(r"\s+", " ", str(body)), 120),
            "confirm_label": "Enviar" if es else "Send",
        }

    return None


@dataclass
class Pending:
    id: str
    intent: Any
    info: Dict[str, str]
    lang: str
    expires_at: float = field(default_factory=lambda: time.time() + TTL_S)


class PendingConfirmations:
    def __init__(self) -> None:
        self._items: Dict[str, Pending] = {}
        self._lock = threading.Lock()

    def add(self, intent: Any, info: Dict[str, str], lang: str) -> Pending:
        p = Pending(id=secrets.token_urlsafe(12), intent=intent, info=info, lang=lang)
        with self._lock:
            self._purge()
            self._items[p.id] = p
        return p

    def pop(self, confirmation_id: str) -> Optional[Pending]:
        with self._lock:
            self._purge()
            return self._items.pop(confirmation_id, None)

    def _purge(self) -> None:
        now = time.time()
        for k in [k for k, v in self._items.items() if v.expires_at < now]:
            del self._items[k]
