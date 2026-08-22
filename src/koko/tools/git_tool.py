"""
koko.tools.git_tool
===================
Full Git workflow tool for KokoAssistant.

Supported commands: status, pull, push, branch, commit, merge,
                    log, diff, stash, clone, checkout

Security:
- push and checkout-to-other-branch require elevated permission
  (PermissionBroker.elevate_for_action called upstream in orchestrator).

Auto-detects the active git repository:
1. Current working directory.
2. User's GitHub folder (C:\\Users\\<user>\\Documents\\GitHub).
"""

import logging
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from koko.tools.base import BaseTool, ToolResult

logger = logging.getLogger(__name__)

GITHUB_DIR = Path.home() / "Documents" / "GitHub"
GIT_TIMEOUT = 10  # seconds


def _run_git(args: List[str], cwd: Optional[str] = None) -> Tuple[bool, str]:
    """Run a git command and return (success, output)."""
    try:
        result = subprocess.run(
            ["git"] + args,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT,
            cwd=cwd or os.getcwd(),
        )
        output = (result.stdout + result.stderr).strip()
        return result.returncode == 0, output
    except subprocess.TimeoutExpired:
        return False, "Tiempo de espera agotado ejecutando git."
    except FileNotFoundError:
        return False, "Git no está instalado o no está en el PATH."
    except Exception as e:
        return False, f"Error ejecutando git: {e}"


def _find_git_repo() -> Optional[str]:
    """Return path of current or nearest git repository, deterministically."""
    cwd = Path(os.getcwd())
    # 1. Walk up from cwd — most reliable (always within the active project)
    for parent in [cwd] + list(cwd.parents):
        if (parent / ".git").exists():
            return str(parent)
    # 2. Fallback: look in GitHub dir, sorted by most recently modified (deterministic)
    if GITHUB_DIR.exists():
        candidates = [
            item for item in GITHUB_DIR.iterdir()
            if item.is_dir() and (item / ".git").exists()
        ]
        if candidates:
            candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            return str(candidates[0])
    return None


def _get_current_branch(repo_path: str) -> str:
    ok, out = _run_git(["branch", "--show-current"], cwd=repo_path)
    return out.strip() if ok else "unknown"


class GitTool(BaseTool):
    """
    Full git workflow tool.
    Intent name: 'git_control'
    """

    name = "git_control"
    description = "Executes git commands: status, pull, push, branch, commit, merge, log, diff, stash, clone, checkout."

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        command = params.get("command", "status")
        lang = params.get("lang", "es")
        branch = params.get("branch", "")
        message = params.get("message", "")

        repo = _find_git_repo()
        if not repo and command != "clone":
            msg = ("No encontré ningún repositorio git activo."
                   if lang != "en" else "No active git repository found.")
            return ToolResult(success=False, result_text=msg)

        handler = {
            "status":   self._status,
            "pull":     self._pull,
            "push":     self._push,
            "branch":   self._branch,
            "commit":   self._commit,
            "merge":    self._merge,
            "log":      self._log,
            "diff":     self._diff,
            "stash":    self._stash,
            "clone":    self._clone,
            "checkout": self._checkout,
        }.get(command, self._unknown)

        return handler(repo, branch, message, lang, params)

    # ── Individual commands ────────────────────────────────────────────────────
    def _status(self, repo, branch, message, lang, params) -> ToolResult:
        ok, out = _run_git(["status", "--short", "--branch"], cwd=repo)
        current = _get_current_branch(repo)
        if not out or out == f"## {current}":
            msg = (f"Rama '{current}': árbol de trabajo limpio." if lang != "en"
                   else f"Branch '{current}': working tree clean.")
        else:
            lines = out.splitlines()
            msg = (f"Rama '{current}' — {len(lines)} cambio(s):\n" + "\n".join(f"  {l}" for l in lines)
                   if lang != "en" else
                   f"Branch '{current}' — {len(lines)} change(s):\n" + "\n".join(f"  {l}" for l in lines))
        return ToolResult(success=ok, result_text=msg)

    def _pull(self, repo, branch, message, lang, params) -> ToolResult:
        ok, out = _run_git(["pull"], cwd=repo)
        if ok:
            msg = (f"Pull completado: {out[:120]}" if lang != "en" else f"Pull complete: {out[:120]}")
        else:
            msg = (f"Pull falló: {out[:200]}" if lang != "en" else f"Pull failed: {out[:200]}")
        return ToolResult(success=ok, result_text=msg)

    def _push(self, repo, branch, message, lang, params) -> ToolResult:
        current = _get_current_branch(repo)
        target = branch or current
        ok, out = _run_git(["push", "origin", target], cwd=repo)
        if ok:
            msg = (f"Push a '{target}' completado." if lang != "en" else f"Push to '{target}' complete.")
        else:
            msg = (f"Push falló: {out[:200]}" if lang != "en" else f"Push failed: {out[:200]}")
        return ToolResult(success=ok, result_text=msg)

    def _branch(self, repo, branch, message, lang, params) -> ToolResult:
        if branch:
            # Create new branch
            ok, out = _run_git(["checkout", "-b", branch], cwd=repo)
            msg = (f"Rama '{branch}' creada y activada." if ok
                   else f"Error creando rama: {out[:150]}")
        else:
            # List branches
            ok, out = _run_git(["branch", "-a"], cwd=repo)
            msg = f"Ramas disponibles:\n{out}" if ok else f"Error: {out}"
        return ToolResult(success=ok, result_text=msg)

    def _commit(self, repo, branch, message, lang, params) -> ToolResult:
        if not message:
            msg = ("Necesito un mensaje de commit. Di algo como: 'haz commit con mensaje Arreglo bug'."
                   if lang != "en" else "I need a commit message.")
            return ToolResult(success=False, result_text=msg)
        # Stage all changes first — m-2 Fix: verificar resultado de add
        add_ok, add_out = _run_git(["add", "-A"], cwd=repo)
        if not add_ok:
            msg = (f"Error al preparar archivos para commit: {add_out[:150]}" if lang != "en"
                   else f"Failed to stage files: {add_out[:150]}")
            return ToolResult(success=False, result_text=msg)
        ok, out = _run_git(["commit", "-m", message], cwd=repo)
        if ok:
            msg = (f"Commit creado: '{message}'." if lang != "en" else f"Commit created: '{message}'.")
        else:
            msg = (f"Commit falló: {out[:200]}" if lang != "en" else f"Commit failed: {out[:200]}")
        return ToolResult(success=ok, result_text=msg)

    def _merge(self, repo, branch, message, lang, params) -> ToolResult:
        if not branch:
            return ToolResult(success=False, result_text="Especifica la rama a fusionar.")
        ok, out = _run_git(["merge", branch], cwd=repo)
        msg = (f"Merge de '{branch}' completado." if ok
               else f"Merge falló: {out[:200]}")
        return ToolResult(success=ok, result_text=msg)

    def _log(self, repo, branch, message, lang, params) -> ToolResult:
        n = params.get("n", 5)
        ok, out = _run_git(["log", f"-{n}", "--oneline", "--decorate"], cwd=repo)
        msg = (f"Últimos {n} commits:\n{out}" if lang != "en" else f"Last {n} commits:\n{out}")
        return ToolResult(success=ok, result_text=msg)

    def _diff(self, repo, branch, message, lang, params) -> ToolResult:
        ok, out = _run_git(["diff", "--stat"], cwd=repo)
        if not out:
            msg = ("Sin cambios pendientes." if lang != "en" else "No pending changes.")
        else:
            msg = (f"Cambios:\n{out[:500]}" if lang != "en" else f"Changes:\n{out[:500]}")
        return ToolResult(success=ok, result_text=msg)

    def _stash(self, repo, branch, message, lang, params) -> ToolResult:
        action = params.get("stash_action", "save")
        if action == "pop":
            ok, out = _run_git(["stash", "pop"], cwd=repo)
            msg = "Stash restaurado." if ok else f"Error: {out[:150]}"
        else:
            ok, out = _run_git(["stash"], cwd=repo)
            msg = "Cambios guardados en stash." if ok else f"Error: {out[:150]}"
        return ToolResult(success=ok, result_text=msg)

    def _clone(self, repo, branch, message, lang, params) -> ToolResult:
        url = params.get("url", "").strip()
        if not url:
            return ToolResult(success=False, result_text="Especifica la URL del repositorio.")
        dest = str(GITHUB_DIR)
        ok, out = _run_git(["clone", url], cwd=dest)
        msg = (f"Repositorio clonado en '{dest}'." if ok else f"Clone falló: {out[:200]}")
        return ToolResult(success=ok, result_text=msg)

    def _checkout(self, repo, branch, message, lang, params) -> ToolResult:
        if not branch:
            return ToolResult(success=False, result_text="Especifica la rama a la que cambiar.")
        ok, out = _run_git(["checkout", branch], cwd=repo)
        msg = (f"Cambiado a rama '{branch}'." if ok else f"Checkout falló: {out[:200]}")
        return ToolResult(success=ok, result_text=msg)

    def _unknown(self, repo, branch, message, lang, params) -> ToolResult:
        return ToolResult(success=False, result_text=f"Comando git no reconocido: '{params.get('command')}'.")
