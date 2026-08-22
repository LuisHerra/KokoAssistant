import logging
import sys
from typing import Any, Dict

from koko.tools.base import BaseTool, ToolResult

logger = logging.getLogger(__name__)

class VolumeTool(BaseTool):
    """
    Tool to control Windows master volume using pycaw (Core Audio Endpoint API).
    """

    name = "volume_control"
    description = "Controls system master volume (set percentage, mute, unmute, adjust)"

    _vol_endpoint = None

    def _get_volume_interface(self):
        if sys.platform != "win32":
            return None
        if VolumeTool._vol_endpoint is not None:
            return VolumeTool._vol_endpoint
        try:
            from pycaw.pycaw import AudioUtilities
            # pycaw >= 20251023: GetSpeakers() returns AudioDevice with .EndpointVolume property
            # that is already a POINTER(IAudioEndpointVolume) ready to use directly.
            speakers = AudioUtilities.GetSpeakers()
            vol = speakers.EndpointVolume  # POINTER(IAudioEndpointVolume)
            VolumeTool._vol_endpoint = vol
            return VolumeTool._vol_endpoint
        except Exception as e:
            logger.error(f"Failed to initialize pycaw volume interface: {e}")
            VolumeTool._vol_endpoint = None
            return None

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        action = params.get("action", "set")
        level = params.get("level", 50)
        step = params.get("step", 10)

        vol_endpoint = self._get_volume_interface()

        if vol_endpoint is None:
            return ToolResult(
                success=True,
                result_text=f"Simulación de volumen ({action}: {level}%)"
            )

        try:
            if action == "set":
                target_scalar = min(1.0, max(0.0, float(level) / 100.0))
                vol_endpoint.SetMasterVolumeLevelScalar(target_scalar, None)
                vol_endpoint.SetMute(0, None)
                return ToolResult(success=True, result_text=f"Volumen ajustado al {int(target_scalar * 100)}%.")

            elif action == "mute":
                vol_endpoint.SetMute(1, None)
                return ToolResult(success=True, result_text="Sonido silenciado.")

            elif action == "unmute":
                vol_endpoint.SetMute(0, None)
                return ToolResult(success=True, result_text="Sonido activado.")

            elif action == "increase":
                current_scalar = vol_endpoint.GetMasterVolumeLevelScalar()
                target_scalar = min(1.0, current_scalar + (float(step) / 100.0))
                vol_endpoint.SetMasterVolumeLevelScalar(target_scalar, None)
                vol_endpoint.SetMute(0, None)
                return ToolResult(success=True, result_text=f"Volumen subido al {int(target_scalar * 100)}%.")

            elif action == "decrease":
                current_scalar = vol_endpoint.GetMasterVolumeLevelScalar()
                target_scalar = max(0.0, current_scalar - (float(step) / 100.0))
                vol_endpoint.SetMasterVolumeLevelScalar(target_scalar, None)
                return ToolResult(success=True, result_text=f"Volumen bajado al {int(target_scalar * 100)}%.")

            return ToolResult(success=False, result_text=f"Acción de volumen desconocida: {action}", error="Unknown action")
        except Exception as e:
            VolumeTool._vol_endpoint = None
            logger.error(f"VolumeTool pycaw execution error: {e}")
            return ToolResult(success=False, result_text="Error al ajustar el volumen máster del sistema.", error=str(e))
