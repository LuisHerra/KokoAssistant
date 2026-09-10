import json
import logging
from typing import Any, Dict
import urllib.request

from koko.extensions.base import BaseExtension, ExtensionConfigField, ExtensionMetadata

logger = logging.getLogger(__name__)


class HomeAssistantExtension(BaseExtension):
    metadata = ExtensionMetadata(
        id="home_assistant",
        name="Home Assistant & Domótica",
        description="Controla luces, enchufes, interruptores y termostatos de tu casa inteligente por voz.",
        icon="Home",
        category="smart_home",
        version="1.0.0",
        author="Koko Team",
        config_fields=[
            ExtensionConfigField(
                name="ha_url",
                label="URL de Home Assistant",
                type="url",
                default="http://homeassistant.local:8123",
                description="Dirección de tu servidor Home Assistant",
                required=True,
            ),
            ExtensionConfigField(
                name="access_token",
                label="Token de Larga Duración (LLAT)",
                type="password",
                description="Token creado en tu perfil de Home Assistant",
                required=True,
            ),
        ],
        voice_triggers=[
            "enciende las luces", "apaga las luces", "enciende la luz", "apaga la luz",
            "temperatura del salón", "enciende el ventilador", "apaga el enchufe"
        ],
    )

    def test_connection(self) -> Dict[str, Any]:
        ha_url = self.config.get("ha_url", "http://homeassistant.local:8123").rstrip("/")
        token = self.config.get("access_token")
        if not token:
            return {"success": False, "message": "Falta el token de acceso de Home Assistant."}

        try:
            req = urllib.request.Request(
                f"{ha_url}/api/",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
            )
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = json.loads(resp.read().decode())
                msg = data.get("message", "API activa")
                return {"success": True, "message": f"Conectado a Home Assistant ({msg})."}
        except Exception as e:
            return {"success": False, "message": f"No se pudo conectar a Home Assistant: {e}"}

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        ha_url = self.config.get("ha_url", "http://homeassistant.local:8123").rstrip("/")
        token = self.config.get("access_token")
        if not token:
            return {"success": False, "message": "Home Assistant no está configurado."}

        domain = parameters.get("domain", "light")
        service = parameters.get("service") or ("turn_on" if "enciende" in action or "on" in action else "turn_off")
        entity_id = parameters.get("entity_id") or "all"

        try:
            payload = {}
            if entity_id != "all":
                payload["entity_id"] = entity_id

            req = urllib.request.Request(
                f"{ha_url}/api/services/{domain}/{service}",
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                if resp.status == 200:
                    verb = "encendido" if service == "turn_on" else "apagado"
                    return {"success": True, "message": f"Dispositivo domótico {verb} con éxito."}
            return {"success": False, "message": "Respuesta no satisfactoria de Home Assistant."}
        except Exception as e:
            return {"success": False, "message": f"Error al ejecutar comando domótico: {e}"}

    def get_nlu_prompt_snippet(self) -> str:
        return (
            "- 'home_assistant': Controlar domótica y dispositivos del hogar (luces, clima, enchufes).\n"
            "  * Control domótico: {\"action\": \"turn_on|turn_off|toggle\", \"entity_id\": \"<entidad_o_all>\"}"
        )
