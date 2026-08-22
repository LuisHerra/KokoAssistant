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
    YOUTUBE_CONTROL = "youtube_control" # search, open channels, play videos on YouTube
    SCREEN_VISION   = "screen_vision"   # multimodal screen vision & context inspection


class ParsedIntent(BaseModel):
    intent: IntentType
    parameters: Dict = Field(default_factory=dict)
    confidence: float = 1.0
    response_text: Optional[str] = None
