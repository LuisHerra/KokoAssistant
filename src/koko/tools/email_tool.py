"""
koko.tools.email_tool
=====================
Tool wrapper for EmailExtension, providing direct NLU dispatch for sending emails,
checking inbox, intelligent drafting, and attaching files or photos.
"""

import logging
from typing import Any, Dict, Optional

from koko.extensions.email_extension import EmailExtension, GmailExtension, BaseEmailExtension
from koko.tools.base import BaseTool, ToolResult

logger = logging.getLogger(__name__)


class EmailTool(BaseTool):
    name = "email"
    description = "Envía correos electrónicos, consulta la bandeja de entrada, clasifica mensajes no leídos y adjunta fotos o documentos."

    def __init__(self, extension_manager: Optional[object] = None):
        super().__init__()
        self.extension_manager = extension_manager
        self._fallback_ext = GmailExtension()

    def _get_extension(self) -> BaseEmailExtension:
        if self.extension_manager and hasattr(self.extension_manager, "get_extension"):
            # 1. Prefer active configured Gmail extension
            ext_gmail = self.extension_manager.get_extension("gmail_manager")
            if ext_gmail and ext_gmail.enabled and ext_gmail.configured:
                return ext_gmail

            # 2. Check custom email extension
            ext_custom = self.extension_manager.get_extension("email_custom") or self.extension_manager.get_extension("email_manager")
            if ext_custom and ext_custom.enabled and ext_custom.configured:
                return ext_custom

            # 3. Fall back to whichever is enabled or present
            if ext_gmail and ext_gmail.enabled:
                return ext_gmail
            if ext_custom and ext_custom.enabled:
                return ext_custom
            if ext_gmail:
                return ext_gmail
            if ext_custom:
                return ext_custom

        return self._fallback_ext

    def execute(self, parameters: Dict[str, Any]) -> ToolResult:
        ext = self._get_extension()
        action = parameters.get("action", "send")
        logger.info(f"[EmailTool] Executing email action '{action}' with params: {parameters}")

        res = ext.execute_action(action, parameters)
        return ToolResult(
            success=res.get("success", False),
            result_text=res.get("message", ""),
            data=res.get("data", {}),
            error=None if res.get("success") else res.get("message")
        )
