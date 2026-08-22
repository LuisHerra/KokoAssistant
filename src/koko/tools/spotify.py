import logging
import subprocess
import sys
from typing import Any, Dict

from koko.tools.base import BaseTool, ToolResult

logger = logging.getLogger(__name__)

class SpotifyTool(BaseTool):
    """
    Tool to control media playback (Spotify / System media player) via media keys.
    """

    name = "spotify_control"
    description = "Controls Spotify playback (play, pause, next, previous)"

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        action = params.get("action", "play")

        if sys.platform != "win32":
            return ToolResult(
                success=True,
                result_text=f"Simulación de reproducción media en SO no-Windows ({action})"
            )

        try:
            # Map action to VK virtual key codes via WScript.Shell SendKeys
            if action in ("play", "pause", "toggle"):
                ps_script = "(New-Object -ComObject WScript.Shell).SendKeys([char]179)" # VK_MEDIA_PLAY_PAUSE
                msg = "Reproducción/pausa activada."
            elif action == "next":
                ps_script = "(New-Object -ComObject WScript.Shell).SendKeys([char]176)" # VK_MEDIA_NEXT_TRACK
                msg = "Siguiente canción."
            elif action in ("prev", "previous"):
                ps_script = "(New-Object -ComObject WScript.Shell).SendKeys([char]177)" # VK_MEDIA_PREV_TRACK
                msg = "Canción anterior."
            else:
                return ToolResult(success=False, result_text=f"Acción no soportada: {action}", error="Unknown action")

            subprocess.run(["powershell", "-Command", ps_script], capture_output=True, timeout=5)
            return ToolResult(success=True, result_text=msg)

        except Exception as e:
            logger.error(f"SpotifyTool error: {e}")
            return ToolResult(success=False, result_text="No se pudo controlar la reproducción de medios.", error=str(e))
