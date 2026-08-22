import enum
import time
from typing import Any, Dict, Optional
from pydantic import BaseModel, Field


class ACPTaskStatus(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class ACPTaskRequest(BaseModel):
    task_id: str
    prompt: str
    target_agent: str = "codex"  # codex | claude_code
    workspace_path: Optional[str] = None
    parameters: Dict[str, Any] = Field(default_factory=dict)
    created_at: float = Field(default_factory=time.time)


class ACPTaskResult(BaseModel):
    task_id: str
    status: ACPTaskStatus
    summary_response: str
    details: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    completed_at: float = Field(default_factory=time.time)
