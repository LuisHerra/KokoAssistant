import logging
from typing import Callable, Dict, Optional

from koko.nlu.schemas import ParsedIntent
from koko.tools.base import BaseTool, ToolResult
from koko.tools.file_ops_tool import FileOpsTool
from koko.tools.git_tool import GitTool
from koko.tools.koko_account import KokoAccountTool
from koko.tools.shutdown_tool import ShutdownTool
from koko.tools.spotify import SpotifyTool
from koko.tools.timer_tool import TimerTool
from koko.tools.volume import VolumeTool
from koko.tools.weather import WeatherTool
from koko.tools.web_research import WebResearchTool
from koko.tools.web_search import WebSearchTool
from koko.tools.youtube_tool import YouTubeTool
from koko.tools.screen_vision_tool import ScreenVisionTool
from koko.tools.browser_automation_tool import BrowserAutomationTool
from koko.tools.macro_tool import MacroTool
from koko.tools.whatsapp_tool import WhatsAppTool
from koko.tools.camera_tool import CameraTool
from koko.tools.email_tool import EmailTool
from koko.tools.calculator_tool import CalculatorTool
from koko.tools.notes_tool import NotesTool
from koko.tools.media_control_tool import MediaControlTool

logger = logging.getLogger(__name__)


class ToolRegistry:
    """
    Central registry for managing and executing tools safely based on ParsedIntent.
    """

    def __init__(
        self,
        speak_fn: Optional[Callable[[str], None]] = None,
        serper_api_key: Optional[str] = None,
        whatsapp_contacts: Optional[Dict[str, str]] = None,
        macro_manager: Optional[object] = None,
        extension_manager: Optional[object] = None,
    ):
        self._tools: Dict[str, BaseTool] = {}
        self._register_default_tools(
            speak_fn=speak_fn,
            serper_api_key=serper_api_key,
            whatsapp_contacts=whatsapp_contacts,
            macro_manager=macro_manager,
            extension_manager=extension_manager,
        )

    def _register_default_tools(
        self,
        speak_fn: Optional[Callable[[str], None]] = None,
        serper_api_key: Optional[str] = None,
        whatsapp_contacts: Optional[Dict[str, str]] = None,
        macro_manager: Optional[object] = None,
        extension_manager: Optional[object] = None,
    ):
        self.register(VolumeTool())
        self.register(WeatherTool())
        self.register(WebSearchTool())
        self.register(SpotifyTool())
        # New tools from primera_revision §6
        self.register(FileOpsTool())
        self.register(GitTool())
        self.register(ShutdownTool())
        self.register(TimerTool(speak_fn=speak_fn))      # needs TTS callback
        self.register(WebResearchTool(serper_api_key=serper_api_key))
        self.register(KokoAccountTool())
        self.register(YouTubeTool(serper_api_key=serper_api_key))
        self.register(ScreenVisionTool(serper_api_key=serper_api_key))
        # Automation tools
        self.register(BrowserAutomationTool())
        self.register(WhatsAppTool(contacts=whatsapp_contacts or {}))
        self.register(MacroTool(macro_manager=macro_manager))
        self.register(CameraTool())
        self.register(EmailTool(extension_manager=extension_manager))
        self.register(CalculatorTool())
        self.register(NotesTool())
        self.register(MediaControlTool())


    def register(self, tool: BaseTool):
        self._tools[tool.name] = tool
        logger.debug(f"Registered tool '{tool.name}'.")

    def get(self, name: str) -> Optional[BaseTool]:
        return self._tools.get(name)

    def dispatch(self, parsed_intent: ParsedIntent) -> ToolResult:
        """
        Dispatches the ParsedIntent to the corresponding tool if available.
        """
        tool_name = parsed_intent.intent.value

        # M-6 Fix: EXECUTE intent no tiene tool propio — redirigir a system_action
        if tool_name == "execute":
            tool_name = "system_action"
            parsed_intent.parameters.setdefault("action", "execute")

        tool = self.get(tool_name)

        if tool is None:
            # Fallback for general chat or unhandled intents
            response = parsed_intent.response_text or "No se requiere ninguna acción de herramienta."
            return ToolResult(success=True, result_text=response)

        try:
            logger.info(f"Executing tool '{tool_name}' with params: {parsed_intent.parameters}")
            return tool.execute(parsed_intent.parameters)
        except Exception as e:
            logger.error(f"Tool '{tool_name}' execution error: {e}", exc_info=True)
            return ToolResult(
                success=False,
                result_text=f"Error al ejecutar la herramienta '{tool_name}': {e}",
                error=str(e)
            )

