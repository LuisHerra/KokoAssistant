import enum
from typing import Dict, Optional
from pydantic import BaseModel, Field


class IntentType(str, enum.Enum):
    # Existing
    VOLUME_CONTROL  = "volume_control"
    GET_WEATHER     = "get_weather"
    WEB_SEARCH      = "web_search"
    SPOTIFY_CONTROL = "spotify_control"
    GENERAL_CHAT    = "general_chat"
    SYSTEM_ACTION   = "system_action"   # open file/folder with associated app
    ACP_DEV_TASK    = "acp_dev_task"
    UNKNOWN         = "unknown"
    # New — §6 native commands
    FILE_OPS        = "file_ops"        # list/delete/move/rename files & folders
    GIT_CONTROL     = "git_control"     # full git workflow
    SHUTDOWN        = "shutdown"        # shutdown/reboot/sleep (immediate or scheduled)
    TIMER_ALARM     = "timer_alarm"     # CRUD timers & alarms
    EXECUTE         = "execute"         # launch a binary directly
    WEB_RESEARCH    = "web_research"    # explicit web search
    KOKO_ACCOUNT    = "koko_account"    # kokoMusic / airme / iDo / kokoAI / KokoStackflow
    YOUTUBE_CONTROL      = "youtube_control"      # search, open channels, play videos on YouTube
    SCREEN_VISION        = "screen_vision"        # multimodal screen vision & context inspection
    BROWSER_AUTOMATION   = "browser_automation"   # open Claude/ChatGPT and send a prompt
    WHATSAPP             = "whatsapp"             # send WhatsApp messages via WhatsApp Web
    MACRO_CONTROL        = "macro_control"        # manage/run user defined macros
    ULTRA_MODE_TOGGLE    = "ultra_mode_toggle"    # toggle ultra mode (LLM only NLU classification)
    SESSION_CONTROL      = "session_control"      # create, restore, list, clear conversation sessions
    VERBOSITY_CONTROL    = "verbosity_control"    # switch verbosity levels (concise, detailed, normal)
    MIC_CALIBRATE        = "mic_calibrate"        # calibrate microphone VAD threshold
    GAMING_MODE_TOGGLE   = "gaming_mode_toggle"   # toggle gaming performance mode (minimal CPU/GPU BYOK)
    WAKEWORD_MODE_TOGGLE = "wakeword_mode_toggle" # toggle wakeword continuous listening standby mode
    EMAIL                = "email"                # send, check, classify, and summarize emails via EmailExtension
    CAMERA               = "camera"               # capture photo from webcam or screen snapshot
    SYSTEM_TELEMETRY     = "system_telemetry"     # get internal system telemetry and latency metrics
    MODEL_CHANGE         = "model_change"         # switch AI model for NLU classification or response generation
    CLARIFICATION_NEEDED = "clarification_needed" # AI needs more info to classify/execute intent
    NOTE_CONTROL         = "note_control"          # quick notes: add, list, search, delete
    CALCULATOR           = "calculator"            # local math evaluation and unit conversions
    MEDIA_CONTROL        = "media_control"         # system media keys: play/pause/next/prev
    CLAUDE_CODE          = "claude_code"          # hand off programming tasks to Claude Code (background)
    EXTERNAL_AI          = "external_ai"           # delegate query to external AI (claude/chatgpt/perplexity/gemini/deepseek) or reconfigure layers




class ParsedIntent(BaseModel):
    intent: IntentType
    parameters: Dict = Field(default_factory=dict)
    confidence: float = 1.0
    response_text: Optional[str] = None
    id: Optional[int] = None
    depends_on: Optional[int] = None
    cooperative: bool = False
    input_binding: Optional[Dict[str, str]] = None

