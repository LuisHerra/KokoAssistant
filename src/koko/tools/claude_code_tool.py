"""
`claude_code` tool: starts a Claude Code task in the background.

Parameters: task (what to do), project (repo name or path).
It's classified as dangerous (it modifies code) → always asks for confirmation first.
"""
from typing import Any, Callable, Dict, Optional

from koko.integrations.claude_code import INSTALL_HINT, RUNNER, find_claude, resolve_project
from koko.tools.base import BaseTool, ToolResult


class ClaudeCodeTool(BaseTool):
    name = "claude_code"
    description = "Hands a programming task off to Claude Code in a repo (background)."

    def __init__(self, extension_manager=None, on_done: Optional[Callable[[Dict], None]] = None):
        self.extension_manager = extension_manager
        self.on_done = on_done

    def _cfg(self) -> Dict[str, Any]:
        ext = self.extension_manager.get_extension("claude_code") if self.extension_manager else None
        return (ext.config if ext else {}) or {}

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        es = params.get("lang", "es") != "en"
        ext = self.extension_manager.get_extension("claude_code") if self.extension_manager else None
        if not ext or not ext.enabled:
            return ToolResult(success=False, error="plugin_disabled",
                              result_text="Activa el plugin Claude Code en Ajustes → Plugins." if es else "Enable the Claude Code plugin first.")
        cfg = self._cfg()
        task = (params.get("task") or "").strip()
        if not task:
            return ToolResult(success=False, result_text="¿Qué quieres que haga Claude Code?" if es else "What should Claude Code do?")
        claude = find_claude(cfg.get("claude_path", ""))
        if not claude:
            return ToolResult(success=False, error="not_installed", result_text=INSTALL_HINT)
        project = params.get("project") or ""
        cwd = resolve_project(project, cfg.get("projects_dir")) if project else None
        if project and not cwd:
            return ToolResult(success=False, result_text=f"No encuentro el proyecto «{project}» en tu carpeta de proyectos.")
        if not cwd:
            return ToolResult(success=False, result_text="¿En qué repo? Dime por ejemplo «en el repo KokoMusic».")
        if RUNNER.busy:
            return ToolResult(success=False, result_text="Claude Code ya está con otra tarea; te aviso cuando termine.")
        t = RUNNER.start(task, cwd, claude_path=claude, permission_mode=cfg.get("permission_mode", "acceptEdits"),
                         model=cfg.get("model", ""), on_done=self.on_done)
        return ToolResult(
            success=True,
            result_text=f"Claude Code está trabajando en {cwd.name}. Te enseño el progreso y te aviso al terminar.",
            data={"background_task": t.id, "intent": "claude_code"},
        )
