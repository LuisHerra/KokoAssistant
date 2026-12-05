"""
Claude Code as Koko's "hands" for programming.

Koko launches the CLI headless (`claude -p … --output-format stream-json`) in the
right repo, turns the event stream into readable steps (shown live in the
island) and, when it finishes, returns Claude Code's summary.

It runs in the background: the request returns immediately and progress is read
from `ClaudeCodeRunner.snapshot()` (the daemon exposes it in `get_status`).
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

PERMISSION_MODES = ("acceptEdits", "plan", "default")


# ---------------------------------------------------------------- CLI discovery
def find_claude(explicit: str = "") -> Optional[str]:
    """Path to the `claude` CLI: config → PATH → usual install locations."""
    if explicit and Path(explicit).exists():
        return explicit
    found = shutil.which("claude")
    if found:
        return found
    home = Path.home()
    for c in (
        home / ".local" / "bin" / "claude.exe",
        home / ".claude" / "local" / "claude.exe",
        home / ".claude" / "local" / "claude.cmd",
        Path(os.environ.get("APPDATA", "")) / "npm" / "claude.cmd",
    ):
        if c.exists():
            return str(c)
    return None


INSTALL_HINT = (
    "No encuentro Claude Code en este equipo. Instálalo desde https://claude.com/claude-code "
    "(en PowerShell: irm https://claude.ai/install.ps1 | iex), inicia sesión una vez con `claude` "
    "y vuelve a probar."
)


# ---------------------------------------------------------------- project resolution
def default_projects_dir() -> Path:
    return Path.home() / "Documents" / "GitHub"


def resolve_project(hint: str, projects_dir: Optional[str] = None) -> Optional[Path]:
    """'kokomusic' → ~/Documents/GitHub/KokoMusic (case-insensitive and fuzzy-ish)."""
    if not hint:
        return None
    p = Path(hint).expanduser()
    if p.is_absolute() and p.is_dir():
        return p
    base = Path(projects_dir).expanduser() if projects_dir else default_projects_dir()
    if not base.is_dir():
        return None
    norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    target = norm(hint)
    dirs = [d for d in base.iterdir() if d.is_dir() and not d.name.startswith(".")]
    for d in dirs:
        if norm(d.name) == target:
            return d
    for d in dirs:
        if target and (target in norm(d.name) or norm(d.name) in target):
            return d
    return None


# ---------------------------------------------------------------- events → steps
def _short(path: str) -> str:
    return Path(path).name if path else ""


def step_label(name: str, inp: Dict) -> Optional[str]:
    """Readable text for each tool Claude Code uses."""
    n = name or ""
    if n == "Read":
        return f"Leyendo {_short(inp.get('file_path', ''))}"
    if n in ("Edit", "MultiEdit"):
        return f"Editando {_short(inp.get('file_path', ''))}"
    if n == "Write":
        return f"Creando {_short(inp.get('file_path', ''))}"
    if n == "Bash":
        cmd = (inp.get("description") or inp.get("command") or "").strip()
        return f"Ejecutando: {cmd[:60]}"
    if n in ("Grep", "Glob"):
        return f"Buscando {inp.get('pattern', '')[:40]}"
    if n in ("WebFetch", "WebSearch"):
        return "Consultando la web"
    if n in ("Task", "Agent"):
        return f"Subagente: {(inp.get('description') or '')[:50]}"
    if n == "TodoWrite":
        return None
    return n


@dataclass
class TaskState:
    id: str
    prompt: str
    project: str
    cwd: str
    status: str = "running"  # running | done | error | cancelled
    steps: List[str] = field(default_factory=list)
    result: str = ""
    error: str = ""
    cost_usd: float = 0.0
    started: float = field(default_factory=time.time)
    finished: float = 0.0

    def to_dict(self) -> Dict:
        return {
            "id": self.id, "prompt": self.prompt, "project": self.project, "status": self.status,
            "steps": self.steps[-8:], "step_count": len(self.steps), "result": self.result,
            "error": self.error, "cost_usd": round(self.cost_usd, 4),
            "elapsed": round((self.finished or time.time()) - self.started, 1),
        }


class ClaudeCodeRunner:
    """One task at a time (Claude Code is already parallel inside)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._task: Optional[TaskState] = None
        self._proc: Optional[subprocess.Popen] = None

    def snapshot(self) -> Optional[Dict]:
        with self._lock:
            return self._task.to_dict() if self._task else None

    @property
    def busy(self) -> bool:
        return bool(self._task and self._task.status == "running")

    def cancel(self) -> bool:
        p = self._proc
        if p and p.poll() is None:
            p.terminate()
            with self._lock:
                if self._task:
                    self._task.status = "cancelled"
                    self._task.finished = time.time()
            return True
        return False

    def start(
        self,
        prompt: str,
        cwd: Path,
        *,
        claude_path: str,
        permission_mode: str = "acceptEdits",
        model: str = "",
        on_done: Optional[Callable[[Dict], None]] = None,
    ) -> TaskState:
        if self.busy:
            raise RuntimeError("Claude Code ya está trabajando en otra tarea.")
        task = TaskState(id=uuid.uuid4().hex[:8], prompt=prompt, project=cwd.name, cwd=str(cwd))
        with self._lock:
            self._task = task
        args = [claude_path, "-p", prompt, "--output-format", "stream-json", "--verbose",
                "--permission-mode", permission_mode if permission_mode in PERMISSION_MODES else "acceptEdits"]
        if model:
            args += ["--model", model]
        threading.Thread(target=self._run, args=(task, args, on_done), daemon=True).start()
        return task

    # ---- internal
    def _run(self, task: TaskState, args: List[str], on_done) -> None:
        self._on_done = on_done
        flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
        try:
            self._proc = subprocess.Popen(
                args, cwd=task.cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                text=True, encoding="utf-8", errors="replace", creationflags=flags,
            )
        except OSError as e:
            self._finish(task, "error", error=f"No pude lanzar Claude Code: {e}", on_done=on_done)
            return
        assert self._proc.stdout is not None
        for line in self._proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            self._handle(task, ev)
        self._proc.wait()
        if task.status == "cancelled":
            self._finish(task, "cancelled", on_done=on_done)
        elif task.status == "running":
            err = (self._proc.stderr.read() if self._proc.stderr else "")[-400:]
            self._finish(task, "error", error=err.strip() or f"Claude Code terminó con código {self._proc.returncode}.", on_done=on_done)

    def _handle(self, task: TaskState, ev: Dict) -> None:
        t = ev.get("type")
        if t == "assistant":
            for block in (ev.get("message") or {}).get("content") or []:
                if block.get("type") == "tool_use":
                    label = step_label(block.get("name", ""), block.get("input") or {})
                    if label:
                        with self._lock:
                            task.steps.append(label)
        elif t == "result":
            ok = not ev.get("is_error") and ev.get("subtype") == "success"
            with self._lock:
                task.cost_usd = float(ev.get("total_cost_usd") or 0)
            self._finish(task, "done" if ok else "error",
                         result=str(ev.get("result") or ""), error="" if ok else str(ev.get("result") or ev.get("subtype")),
                         on_done=getattr(self, "_on_done", None))

    def _finish(self, task: TaskState, status: str, result: str = "", error: str = "", on_done=None) -> None:
        with self._lock:
            if task.finished:
                return
            task.status, task.result, task.error, task.finished = status, result, error, time.time()
        logger.info(f"[ClaudeCode] Task {task.id} {status} in {task.finished - task.started:.0f}s ({len(task.steps)} steps)")
        if on_done:
            try:
                on_done(task.to_dict())
            except Exception as e:
                logger.warning(f"[ClaudeCode] on_done failed: {e}")


RUNNER = ClaudeCodeRunner()


# ---------------------------------------------------------------- natural-language parsing
_TRIGGER = re.compile(r"\b(?:con\s+|usa(?:ndo)?\s+|dile\s+a\s+|pídele\s+a\s+|pidele\s+a\s+)?claude\s*code\b[,:]?\s*(?:que\s+)?", re.I)
_PROJECT = re.compile(r"\b(?:en|del|de)\s+(?:el\s+)?(?:repo(?:sitorio)?|proyecto|carpeta)\s+([\w.\-]+)", re.I)


def parse_request(text: str) -> Optional[Dict[str, str]]:
    """'con claude code, en el repo KokoMusic arregla el login' → {task, project}."""
    if not _TRIGGER.search(text or ""):
        return None
    task = _TRIGGER.sub("", text).strip(" ,.:")
    project = ""
    m = _PROJECT.search(task)
    if m:
        project = m.group(1)
        task = (task[: m.start()] + task[m.end():]).strip(" ,.:")
    return {"task": task, "project": project}
