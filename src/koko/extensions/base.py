import abc
import logging
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class ExtensionConfigField(BaseModel):
    name: str
    label: str
    type: str = "text"  # text, password, number, boolean, select, url
    description: Optional[str] = None
    default: Optional[Any] = None
    required: bool = False
    options: Optional[List[str]] = None  # for select type


class ExtensionMetadata(BaseModel):
    id: str
    name: str
    description: str
    icon: str = "Puzzle"  # Lucide icon name
    category: str = "productivity"  # productivity, communication, smart_home, developer, custom
    version: str = "1.0.0"
    author: str = "Koko Community"
    config_fields: List[ExtensionConfigField] = Field(default_factory=list)
    voice_triggers: List[str] = Field(default_factory=list)


class BaseExtension(abc.ABC):
    """
    Abstract base class for all Koko Assistant modular extensions.
    """

    metadata: ExtensionMetadata

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self.enabled = False

    @property
    def id(self) -> str:
        return self.metadata.id

    @property
    def name(self) -> str:
        return self.metadata.name

    def is_configured(self) -> bool:
        """Checks if all required config fields have values."""
        for field in self.metadata.config_fields:
            if field.required and not self.config.get(field.name):
                return False
        return True

    def on_enable(self):
        """Called when extension is activated by the user."""
        self.enabled = True
        logger.info(f"[Extension:{self.id}] Enabled.")

    def on_disable(self):
        """Called when extension is deactivated by the user."""
        self.enabled = False
        logger.info(f"[Extension:{self.id}] Disabled.")

    @abc.abstractmethod
    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        """Executes an action requested by the orchestrator/user."""
        raise NotImplementedError

    def get_nlu_prompt_snippet(self) -> str:
        """
        Returns a compact tool specification for the NLU/Ultra Mode system prompt when active.
        Can be overridden by subclasses to provide detailed intent parameters.
        """
        triggers_str = ", ".join(f'"{t}"' for t in self.metadata.voice_triggers[:6])
        return f"- '{self.metadata.id}': {self.metadata.description} Ejemplos/Triggers: [{triggers_str}]."

    def test_connection(self) -> Dict[str, Any]:
        """Tests live connectivity with the target API/service."""
        return {"success": True, "message": "Extension ready"}

    def to_dict(self) -> Dict[str, Any]:
        """Returns serialized representation for the UI frontend."""
        # Sanitize sensitive fields in output (e.g. passwords/api_keys)
        sanitized_config = {}
        for k, v in self.config.items():
            if any(sens in k.lower() for sens in ("key", "token", "password", "secret")):
                sanitized_config[k] = "••••••••" if v else ""
            else:
                sanitized_config[k] = v

        return {
            "metadata": self.metadata.model_dump(),
            "enabled": self.enabled,
            "configured": self.is_configured(),
            "config": sanitized_config,
        }
