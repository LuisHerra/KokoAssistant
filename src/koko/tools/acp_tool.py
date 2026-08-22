import logging
from typing import Any, Dict, Optional

from koko.acp.client import ACPClient
from koko.tools.base import BaseTool, ToolResult

logger = logging.getLogger(__name__)

class ACPDevTaskTool(BaseTool):
    """
    Tool for offloading development, code analysis, and git tasks via Agent Client Protocol (ACP).
    """

    name = "acp_dev_task"
    description = "Delegates software engineering tasks (repo analysis, git status, code refactoring) to ACP background agents"

    def __init__(self, acp_client: Optional[ACPClient] = None):
        self.acp_client = acp_client or ACPClient()

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        prompt = params.get("prompt") or params.get("query") or "Análisis de repositorio"
        target_agent = params.get("agent", "codex")

        task_id = self.acp_client.submit_task(prompt=prompt, target_agent=target_agent)
        
        return ToolResult(
            success=True,
            result_text=f"Tarea de desarrollo enviada al agente {target_agent} (ID: {task_id}). La conversación puede continuar mientras se ejecuta.",
            data={"task_id": task_id}
        )
