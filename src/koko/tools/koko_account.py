"""
koko.tools.koko_account
=======================
Intent dispatcher for KokoAccount ecosystem services.

Services handled
----------------
kokomusic     — music playback (requires kokoMusic integration)
airme         — cloud file operations (requires airme API)
ido           — goals/tasks (requires iDo API)
kokoai        — persistent AI history (requires kokoAI API)
koko_stackflow — KokoStackflow data access
<app_name>    — any of the user's own apps by name

When the account is not connected: responds with a clear message
and offers to connect — never fails silently.
"""

import logging
import os
from typing import Any, Dict

from koko.tools.base import BaseTool, ToolResult

logger = logging.getLogger(__name__)

# Service → friendly name + connection env var
_SERVICES = {
    "kokomusic":      {"name": "kokoMusic",      "env": "KOKOMUSIC_TOKEN"},
    "airme":          {"name": "Airme",           "env": "AIRME_TOKEN"},
    "ido":            {"name": "iDo",             "env": "IDO_TOKEN"},
    "kokoai":         {"name": "kokoAI",          "env": "KOKOAI_TOKEN"},
    "koko_stackflow": {"name": "KokoStackflow",   "env": "STACKFLOW_TOKEN"},
}


def _is_connected(service_id: str) -> bool:
    """Check if a service token is configured in the environment."""
    svc = _SERVICES.get(service_id, {})
    env_key = svc.get("env", "")
    token = os.getenv(env_key, "").strip()
    return bool(token and not token.startswith("${"))


class KokoAccountTool(BaseTool):
    """
    Routes KokoAccount service intents.
    Intent name: 'koko_account'

    If the service is connected, it delegates to the appropriate handler.
    If not, it returns a clear message offering to connect.
    """

    name = "koko_account"
    description = "Routes requests to KokoAccount services: kokoMusic, airme, iDo, kokoAI, KokoStackflow."

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        service = params.get("service", "").lower().replace("-", "_")
        raw = params.get("raw", "")
        lang = params.get("lang", "es")

        svc_info = _SERVICES.get(service)

        # Unknown service — try to infer from raw text
        if not svc_info:
            return self._unknown_service(service, raw, lang)

        name = svc_info["name"]

        if not _is_connected(service):
            return self._not_connected(name, lang)

        # ── Delegate to service-specific handler ──────────────────────────────
        handler = {
            "kokomusic":      self._kokomusic,
            "airme":          self._airme,
            "ido":            self._ido,
            "kokoai":         self._kokoai,
            "koko_stackflow": self._stackflow,
        }.get(service, self._stub)

        return handler(params, lang)

    # ── Not-connected fallback ─────────────────────────────────────────────────
    @staticmethod
    def _not_connected(service_name: str, lang: str) -> ToolResult:
        if lang == "en":
            msg = (f"{service_name} is not connected to your KokoAccount. "
                   f"To enable it, add the corresponding token to your .env or config.yaml.")
        else:
            msg = (f"{service_name} no está conectado a tu KokoAccount. "
                   f"Para activarlo, añade el token correspondiente a tu .env o config.yaml.")
        logger.info(f"KokoAccount: '{service_name}' not connected.")
        return ToolResult(success=False, result_text=msg, data={"connected": False})

    @staticmethod
    def _unknown_service(service: str, raw: str, lang: str) -> ToolResult:
        if lang == "en":
            msg = f"I couldn't identify which KokoAccount service you mean by '{service or raw}'."
        else:
            msg = f"No identifiqué qué servicio de KokoAccount quieres: '{service or raw}'."
        return ToolResult(success=False, result_text=msg)

    # ── Service handlers (stubs ready for real API integration) ───────────────
    def _kokomusic(self, params: Dict, lang: str) -> ToolResult:
        raw = params.get("raw", "")
        # Extract song/artist from raw text
        if lang == "en":
            msg = f"kokoMusic: I'll process '{raw}'. (API integration pending)"
        else:
            msg = f"kokoMusic: Procesando '{raw}'. (Integración API pendiente)"
        return ToolResult(success=True, result_text=msg, data={"service": "kokomusic", "raw": raw})

    def _airme(self, params: Dict, lang: str) -> ToolResult:
        raw = params.get("raw", "")
        msg = (f"Airme: Processing cloud operation for '{raw}'." if lang == "en"
               else f"Airme: Procesando operación en la nube para '{raw}'.")
        return ToolResult(success=True, result_text=msg, data={"service": "airme", "raw": raw})

    def _ido(self, params: Dict, lang: str) -> ToolResult:
        raw = params.get("raw", "")
        msg = (f"iDo: Creating goal from '{raw}'." if lang == "en"
               else f"iDo: Creando objetivo desde '{raw}'.")
        return ToolResult(success=True, result_text=msg, data={"service": "ido", "raw": raw})

    def _kokoai(self, params: Dict, lang: str) -> ToolResult:
        raw = params.get("raw", "")
        msg = (f"kokoAI: Saving to your AI history." if lang == "en"
               else f"kokoAI: Guardando en tu historial de IA.")
        return ToolResult(success=True, result_text=msg, data={"service": "kokoai", "raw": raw})

    def _stackflow(self, params: Dict, lang: str) -> ToolResult:
        raw = params.get("raw", "")
        msg = (f"KokoStackflow: Querying '{raw}'." if lang == "en"
               else f"KokoStackflow: Consultando '{raw}'.")
        return ToolResult(success=True, result_text=msg, data={"service": "koko_stackflow", "raw": raw})

    def _stub(self, params: Dict, lang: str) -> ToolResult:
        svc = params.get("service", "?")
        msg = (f"Service '{svc}' is recognized but not yet implemented." if lang == "en"
               else f"El servicio '{svc}' está reconocido pero aún no implementado.")
        return ToolResult(success=True, result_text=msg)
