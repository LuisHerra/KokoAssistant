"""
koko.tools.media_control_tool
=============================
System media key controller for KokoAssistant (Play, Pause, Next, Prev, Stop).
Intent: 'media_control'
"""

import logging
import subprocess
import sys
from typing import Any, Dict

from koko.tools.base import BaseTool, ToolResult

logger = logging.getLogger(__name__)


class MediaControlTool(BaseTool):
    name = "media_control"
    description = "Controls system-wide media playback using virtual media keys (play, pause, next, prev, stop)."

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        action = params.get("action", "play").lower().strip()

        if sys.platform != "win32":
            return ToolResult(
                success=True,
                result_text=f"Simulación de reproducción de medios ({action}) en entorno no-Windows."
            )

        try:
            if action in ("play", "pause", "toggle", "despausa", "reanuda"):
                ps_script = "(New-Object -ComObject WScript.Shell).SendKeys([char]179)"  # VK_MEDIA_PLAY_PAUSE
                msg = "Reproducción de medios pausada o reanudada."
            elif action in ("next", "siguiente"):
                ps_script = "(New-Object -ComObject WScript.Shell).SendKeys([char]176)"  # VK_MEDIA_NEXT_TRACK
                msg = "Siguiente pista de medios."
            elif action in ("prev", "previous", "anterior"):
                ps_script = "(New-Object -ComObject WScript.Shell).SendKeys([char]177)"  # VK_MEDIA_PREV_TRACK
                msg = "Pista anterior."
            elif action in ("stop", "detener"):
                ps_script = "(New-Object -ComObject WScript.Shell).SendKeys([char]178)"  # VK_MEDIA_STOP
                msg = "Reproducción de medios detenida."
            else:
                return ToolResult(success=False, result_text=f"Acción de medios no soportada: '{action}'.", error="Unknown action")

            subprocess.run(["powershell", "-Command", ps_script], capture_output=True, timeout=5)
            return ToolResult(success=True, result_text=msg)

        except Exception as e:
            logger.error(f"[MediaControlTool] error: {e}")
            return ToolResult(success=False, result_text="No se pudo controlar la reproducción de medios.", error=str(e))
