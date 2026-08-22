import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

class WindowsSandbox:
    """
    Sandboxed command runner enforcing directory boundaries and environment isolation on Windows.
    """

    def __init__(self, allowed_workspace_dir: Optional[str] = None):
        self.allowed_workspace_dir = Path(allowed_workspace_dir or os.getcwd()).resolve()

    def run_sandboxed_command(
        self,
        command: List[str],
        cwd: Optional[str] = None,
        timeout_seconds: float = 30.0
    ) -> subprocess.CompletedProcess:
        """
        Executes a command safely inside allowed workspace bounds with a sanitized environment.
        """
        target_cwd = Path(cwd or self.allowed_workspace_dir).resolve()
        
        # Enforce directory boundary safety
        try:
            target_cwd.relative_to(self.allowed_workspace_dir)
        except ValueError:
            raise PermissionError(f"Directory '{target_cwd}' is outside allowed workspace boundary '{self.allowed_workspace_dir}'.")

        # Sanitize environment variables
        safe_env = {
            "PATH": os.environ.get("PATH", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", "C:\\Windows"),
            "TEMP": os.environ.get("TEMP", "C:\\Temp"),
            "PYTHONPATH": os.environ.get("PYTHONPATH", "")
        }

        logger.info(f"Executing sandboxed command: {' '.join(command)} in {target_cwd}")
        
        return subprocess.run(
            command,
            cwd=str(target_cwd),
            env=safe_env,
            capture_output=True,
            text=True,
            timeout=timeout_seconds
        )
