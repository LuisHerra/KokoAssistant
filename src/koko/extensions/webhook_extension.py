import json
import logging
from typing import Any, Dict
import urllib.request

from koko.extensions.base import BaseExtension, ExtensionConfigField, ExtensionMetadata

logger = logging.getLogger(__name__)


class WebhookExtension(BaseExtension):
    metadata = ExtensionMetadata(
        id="custom_webhooks",
        name="Webhooks y APIs REST Personalizadas",
        description="Conecta Koko Assistant con cualquier servidor local, bot de Discord, Telegram, Zapier, n8n o webhook HTTP externo.",
        icon="Webhook",
        category="developer",
        version="1.0.0",
        author="Koko Team",
        config_fields=[
            ExtensionConfigField(
                name="webhook_url",
                label="URL del Webhook",
                type="url",
                description="Endpoint HTTP/HTTPS a invocar (ej. https://discord.com/api/webhooks/...)",
                required=True,
            ),
            ExtensionConfigField(
                name="http_method",
                label="Método HTTP",
                type="select",
                default="POST",
                options=["POST", "GET", "PUT"],
                required=True,
            ),
            ExtensionConfigField(
                name="auth_header",
                label="Cabecera de Autorización (Opcional)",
                type="password",
                description="Token de autorización (ej. Bearer ...)",
                required=False,
            ),
        ],
        voice_triggers=[
            "dispara el webhook", "envía webhook", "notifica a discord", "notifica a telegram",
            "lanza el trigger", "ejecuta webhook"
        ],
    )

    def test_connection(self) -> Dict[str, Any]:
        url = self.config.get("webhook_url")
        if not url:
            return {"success": False, "message": "Falta la URL del webhook."}

        try:
            return self._dispatch(payload={"event": "koko_ping", "message": "Prueba de conexión desde Koko Assistant"})
        except Exception as e:
            return {"success": False, "message": f"Error al probar webhook: {e}"}

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        msg = parameters.get("message") or parameters.get("text") or parameters.get("content") or action
        payload = {
            "event": "koko_command",
            "action": action,
            "message": msg,
            "parameters": parameters,
        }
        return self._dispatch(payload)

    def _dispatch(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        url = self.config.get("webhook_url")
        method = self.config.get("http_method", "POST").upper()
        auth = self.config.get("auth_header")

        if not url:
            return {"success": False, "message": "Webhook no configurado."}

        try:
            headers = {"Content-Type": "application/json", "User-Agent": "KokoAssistant/2.0"}
            if auth:
                headers["Authorization"] = auth

            data = json.dumps(payload).encode("utf-8") if method in ("POST", "PUT") else None
            req = urllib.request.Request(url, data=data, headers=headers, method=method)

            with urllib.request.urlopen(req, timeout=10) as resp:
                status_code = resp.status
                return {
                    "success": 200 <= status_code < 300,
                    "message": f"Webhook enviado con éxito (código {status_code}).",
                    "data": {"status_code": status_code},
                }
        except Exception as e:
            logger.error(f"[WebhookExtension] Dispatch error: {e}")
            return {"success": False, "message": f"Error al invocar webhook: {e}"}

    def get_nlu_prompt_snippet(self) -> str:
        return (
            "- 'custom_webhooks': Disparar automatizaciones o webhooks HTTP (Zapier, Make, n8n, APIs).\n"
            "  * Disparar: {\"action\": \"trigger\", \"event\": \"<nombre_evento>\", \"payload\": {...}}"
        )
