import abc
from typing import Any, Dict, Optional
from pydantic import BaseModel


class ToolResult(BaseModel):
    success: bool
    result_text: str
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


class BaseTool(abc.ABC):
    """
    Abstract Base Class for all KokoAssistant tools.
    """

    name: str
    description: str

    @abc.abstractmethod
    def execute(self, params: Dict[str, Any]) -> ToolResult:
        """
        Executes the tool logic with validated parameters.
        """
        pass
