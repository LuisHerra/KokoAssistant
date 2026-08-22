"""
koko.tools.shutdown_tool
========================
Shutdown / reboot / sleep tool for Windows.

Modes
-----
immediate  — executes right away
scheduled  — delay_minutes param (cancelable with 'cancel' action)

Security: requires elevated permission (PermissionBroker.elevate_for_action)
called upstream in the orchestrator before dispatch.
"""

import logging
import os
import subprocess
import sys
from typing import Any, Dict, Optional

from koko.tools.base import BaseTool, ToolResult

logger = logging.getLogger(__name__)

# Track the current scheduled shutdown PID so it can be cancelled
_SCHEDULED_PID: Optional[int] = None


def _windows_shutdown(action: str, delay_seconds: int = 0) -> tuple:
    """Execute Windows shutdown command. Returns (success, message)."""
    if action == "shutdown":
        flag = "/s"
    elif action == "reboot":
        flag = "/r"
    elif action == "sleep":
        # Windows: use rundll32 for sleep
        try:
            subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
            return True, "El equipo va a suspenderse ahora."
        except Exception as e:
            return False, f"Error al suspender: {e}"
    else:
        return False, f"Acción desconocida: {action}"

    cmd = ["shutdown", flag, "/t", str(delay_seconds)]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
        return result.returncode == 0, result.stderr.strip() or "OK"
    except Exception as e:
        return False, str(e)


def _cancel_windows_shutdown() -> tuple:
    """Cancel a pending Windows shutdown."""
    try:
        result = subprocess.run(["shutdown", "/a"], capture_output=True, text=True)
        return result.returncode == 0, result.stderr.strip() or "Apagado cancelado."
    except Exception as e:
        return False, str(e)


class ShutdownTool(BaseTool):
    """
    Tool to shutdown, reboot, or sleep the system (immediate or scheduled).
    Scheduled shutdowns are cancelable.
    Intent name: 'shutdown'
    """

    name = "shutdown"
    description = "Shutdown, reboot, or sleep the PC — immediately or after a delay."

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        action = params.get("action", "shutdown")
        delay_minutes = params.get("delay_minutes", 0)
        lang = params.get("lang", "es")

        if action == "cancel":
            return self._cancel(lang)

        delay_seconds = int(delay_minutes) * 60 if delay_minutes else 0

        if sys.platform != "win32":
            return self._linux_shutdown(action, delay_seconds, lang)

        ok, raw_msg = _windows_shutdown(action, delay_seconds)

        if ok:
            if delay_seconds > 0:
                msg = self._scheduled_msg(action, delay_minutes, lang)
            else:
                msg = self._immediate_msg(action, lang)
        else:
            msg = (f"Error al ejecutar '{action}': {raw_msg}" if lang != "en"
                   else f"Error executing '{action}': {raw_msg}")

        return ToolResult(success=ok, result_text=msg)

    def _cancel(self, lang: str) -> ToolResult:
        ok, raw = _cancel_windows_shutdown()
        if ok:
            msg = "Apagado programado cancelado." if lang != "en" else "Scheduled shutdown cancelled."
        else:
            msg = (f"No había ningún apagado programado (o error: {raw})."
                   if lang != "en" else f"No scheduled shutdown found (or error: {raw}).")
        return ToolResult(success=ok, result_text=msg)

    def _linux_shutdown(self, action: str, delay_seconds: int, lang: str) -> ToolResult:
        """Fallback for non-Windows platforms."""
        cmd_map = {"shutdown": "poweroff", "reboot": "reboot", "sleep": "systemctl suspend"}
        cmd = cmd_map.get(action, "poweroff")
        if delay_seconds > 0:
            cmd = f"sleep {delay_seconds} && {cmd}"
        try:
            subprocess.Popen(cmd, shell=True)
            return ToolResult(success=True, result_text=self._immediate_msg(action, lang))
        except Exception as e:
            return ToolResult(success=False, result_text=str(e))

    @staticmethod
    def _immediate_msg(action: str, lang: str) -> str:
        msgs = {
            "es": {"shutdown": "Apagando el equipo ahora.", "reboot": "Reiniciando el equipo ahora.", "sleep": "Suspendiendo el equipo."},
            "en": {"shutdown": "Shutting down now.", "reboot": "Rebooting now.", "sleep": "Suspending the PC."},
        }
        return msgs.get(lang, msgs["es"]).get(action, f"Ejecutando {action}.")

    @staticmethod
    def _scheduled_msg(action: str, delay_minutes: int, lang: str) -> str:
        if lang == "en":
            label = {"shutdown": "shutdown", "reboot": "reboot", "sleep": "sleep"}.get(action, action)
            return f"Scheduled {label} in {delay_minutes} minute(s). Say 'cancel shutdown' to abort."
        label = {"shutdown": "apagado", "reboot": "reinicio", "sleep": "suspensión"}.get(action, action)
        return f"{label.capitalize()} programado en {delay_minutes} minuto(s). Di 'cancela el apagado' para abortarlo."
