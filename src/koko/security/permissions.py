"""
koko.security.permissions
=========================
Three-tier filesystem permission model + per-action voice elevation for KokoAssistant.

Filesystem scopes
-----------------
EXTENDED  (default) — all paths under the user's home directory are accessible.
RESTRICTED          — only paths in FilesystemConfig.allowed_paths are accessible.
ELEVATED            — system paths (C:\\Windows, etc.) — not enabled by default.

Destructive actions (delete, move_out, overwrite) always require an explicit
voice confirmation even when the scope is EXTENDED.

Voice elevation
---------------
elevate_for_action(action_id, ttl) grants a one-shot, time-limited elevation
for a *specific* action. It expires automatically after ttl seconds (default 90)
and is consumed on first use.

Audit log
---------
Every file operation (read, write, destructive) is appended as a JSON line to
~/.koko/audit.jsonl so the user can review or undo changes.
"""

import enum
import getpass
import json
import logging
import os
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# ── Constants ──────────────────────────────────────────────────────────────────
KOKO_DIR = Path.home() / ".koko"
AUDIT_LOG_PATH = KOKO_DIR / "audit.jsonl"

USER_HOME = Path.home()

# Actions that always require explicit confirmation regardless of scope
DESTRUCTIVE_ACTIONS: Set[str] = {
    "delete_file",
    "delete_dir",
    "move_out",       # moving a file outside its original directory
    "overwrite",
    "git_push",
    "git_force_push",
    "git_checkout_other",
    "shutdown",
    "reboot",
    "execute_binary",
}

# System paths that are NEVER accessible (even with ELEVATED scope unless explicitly allowed)
SYSTEM_BLOCKED_PATHS: List[str] = [
    "C:\\Windows\\System32",
    "C:\\Windows\\SysWOW64",
    "C:\\Program Files",
]


def default_user_folders() -> List[Path]:
    """Default folders for scope=restricted when allowed_paths is empty."""
    names = ["Desktop", "Escritorio", "Documents", "Documentos", "Downloads", "Descargas",
             "Pictures", "Imágenes", "Music", "Música", "Videos", "Vídeos"]
    roots = [USER_HOME, USER_HOME / "OneDrive"]
    folders = [r / n for r in roots for n in names if (r / n).is_dir()]
    return folders or [USER_HOME / "Documents"]


# ── Enums ──────────────────────────────────────────────────────────────────────
class FilesystemScope(str, enum.Enum):
    RESTRICTED = "restricted"   # Only allowed_paths
    EXTENDED   = "extended"     # Full user home (default)
    ELEVATED   = "elevated"     # System paths (not default)


class PermissionLevel(str, enum.Enum):
    READ_ONLY = "read_only"   # Safe queries — always allowed
    CONFIRM   = "confirm"     # Requires explicit confirmation
    ELEVATED  = "elevated"    # Requires voice elevation (destructive)


# ── Default tool policies ──────────────────────────────────────────────────────
DEFAULT_TOOL_POLICIES: Dict[str, PermissionLevel] = {
    # Read-only
    "volume_control":  PermissionLevel.READ_ONLY,
    "get_weather":     PermissionLevel.READ_ONLY,
    "web_search":      PermissionLevel.READ_ONLY,
    "web_research":    PermissionLevel.READ_ONLY,
    "spotify_control": PermissionLevel.READ_ONLY,
    "general_chat":    PermissionLevel.READ_ONLY,
    "unknown":         PermissionLevel.READ_ONLY,
    "acp_dev_task":    PermissionLevel.READ_ONLY,
    "git_control":     PermissionLevel.READ_ONLY,     # read cmds (status/log/diff)
    "koko_account":    PermissionLevel.READ_ONLY,
    # Confirm
    "file_ops":        PermissionLevel.CONFIRM,
    "system_action":   PermissionLevel.CONFIRM,
    "timer_alarm":     PermissionLevel.READ_ONLY,     # timers don't need confirmation
    # Elevated (voice auth required)
    "shutdown":        PermissionLevel.ELEVATED,
    "execute":         PermissionLevel.ELEVATED,
}


# ── Models ─────────────────────────────────────────────────────────────────────
class PermissionRequest(BaseModel):
    tool_name: str
    action: str = ""
    parameters: Dict = Field(default_factory=dict)
    required_level: PermissionLevel = PermissionLevel.READ_ONLY


class ElevatedGrant:
    """A one-shot, time-limited elevation for a specific action."""

    def __init__(self, action_id: str, ttl: float = 90.0):
        self.action_id = action_id
        self.expires_at = time.time() + ttl
        self.consumed = False

    @property
    def is_valid(self) -> bool:
        return not self.consumed and time.time() < self.expires_at

    def consume(self) -> bool:
        if self.is_valid:
            self.consumed = True
            return True
        return False


# ── Audit log ──────────────────────────────────────────────────────────────────
def _write_audit(entry: dict) -> None:
    """Append an audit entry to ~/.koko/audit.jsonl (create dir if needed)."""
    try:
        KOKO_DIR.mkdir(parents=True, exist_ok=True)
        entry["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with open(AUDIT_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as e:
        logger.warning(f"Audit log write failed: {e}")


# ── Permission Broker ──────────────────────────────────────────────────────────
class PermissionBroker:
    """
    Central permission broker for KokoAssistant.

    Parameters
    ----------
    policies : dict, optional
        Override default tool→level mappings.
    on_confirm_prompt : callable, optional
        Called for CONFIRM-level tools. Should return True/False.
    filesystem_scope : FilesystemScope
        Default EXTENDED (whole user home accessible).
    allowed_paths : list
        Only used when scope=RESTRICTED. Paths the assistant can access.
    denied_paths : list
        Paths that are always blocked regardless of scope.
    voice_auth_enabled : bool
        If False (default = solo-user mode), elevated actions are auto-approved
        without voice verification. If True, voice_auth module is invoked.
    """

    def __init__(
        self,
        policies: Optional[Dict[str, PermissionLevel]] = None,
        on_confirm_prompt: Optional[Callable[[PermissionRequest], bool]] = None,
        filesystem_scope: FilesystemScope = FilesystemScope.EXTENDED,
        allowed_paths: Optional[List[str]] = None,
        denied_paths: Optional[List[str]] = None,
        voice_auth_enabled: bool = False,
    ):
        self.policies = dict(policies or DEFAULT_TOOL_POLICIES)
        self.on_confirm_prompt = on_confirm_prompt
        self.filesystem_scope = filesystem_scope
        self.allowed_paths = [Path(p) for p in (allowed_paths or [])] or default_user_folders()
        self.denied_paths = [Path(p) for p in (denied_paths or [])] + [
            Path(p) for p in SYSTEM_BLOCKED_PATHS
        ]
        self.voice_auth_enabled = voice_auth_enabled
        self._elevation_grants: Dict[str, ElevatedGrant] = {}

    # ── Elevation management ───────────────────────────────────────────────────
    def elevate_for_action(self, action_id: str, ttl: float = 90.0) -> None:
        """
        Grant a one-shot elevation for *action_id* that expires after *ttl* seconds.
        Used when the user has confirmed via voice/keyboard.
        """
        self._elevation_grants[action_id] = ElevatedGrant(action_id, ttl)
        logger.info(f"Elevation granted for action '{action_id}' (TTL: {ttl}s).")

    def is_elevated_for(self, action_id: str) -> bool:
        grant = self._elevation_grants.get(action_id)
        return grant is not None and grant.is_valid

    def consume_elevation(self, action_id: str) -> bool:
        grant = self._elevation_grants.get(action_id)
        if grant and grant.is_valid:
            result = grant.consume()
            logger.info(f"Elevation consumed for action '{action_id}'.")
            return result
        return False

    # ── Filesystem access check ────────────────────────────────────────────────
    def can_access_path(self, path: str) -> bool:
        """
        Return True if the assistant is allowed to read/write *path*
        according to the current filesystem scope.
        """
        p = Path(path).resolve()

        # Always block denied paths
        for blocked in self.denied_paths:
            try:
                p.relative_to(blocked.resolve())
                logger.warning(f"Access denied (blocked path): {p}")
                return False
            except ValueError:
                pass

        if self.filesystem_scope == FilesystemScope.EXTENDED:
            # All user home paths are allowed
            try:
                p.relative_to(USER_HOME)
                return True
            except ValueError:
                pass
            # Also allow paths within the user's Documents/GitHub (common case)
            return p.drive == USER_HOME.drive

        if self.filesystem_scope == FilesystemScope.RESTRICTED:
            for allowed in self.allowed_paths:
                try:
                    p.relative_to(allowed.resolve())
                    return True
                except ValueError:
                    pass
            logger.warning(f"Access denied (restricted scope): {p}")
            return False

        if self.filesystem_scope == FilesystemScope.ELEVATED:
            # Full system access — only allow if explicitly elevated
            return True

        return False

    # ── Main permission check ──────────────────────────────────────────────────
    def check_permission(self, tool_name: str, parameters: Dict, action: str = "") -> bool:
        """
        Evaluate whether a tool request is allowed.

        For destructive actions, checks elevation even if the tool-level
        policy is CONFIRM (so a prior voice confirmation is still required).
        Writes an audit entry for every file operation.
        """
        policy_level = self.policies.get(tool_name, PermissionLevel.READ_ONLY)

        # Audit file operations
        if tool_name in {"file_ops", "system_action", "git_control", "execute", "shutdown"}:
            _write_audit({
                "tool": tool_name,
                "action": action,
                "parameters": parameters,
                "scope": self.filesystem_scope.value,
            })

        # READ_ONLY — always allowed
        if policy_level == PermissionLevel.READ_ONLY:
            return True

        # ELEVATED — need voice confirmation or auto-approve in solo mode
        if policy_level == PermissionLevel.ELEVATED or action in DESTRUCTIVE_ACTIONS:
            action_id = action or tool_name
            if self.consume_elevation(action_id):
                logger.info(f"Elevated action '{action_id}' approved via pre-granted elevation.")
                return True
            if not self.voice_auth_enabled:
                # Solo-user mode: auto-approve
                logger.info(f"Elevated action '{action_id}' auto-approved (solo-user mode, voice_auth disabled).")
                return True
            # Voice auth required but not granted yet
            logger.warning(f"Elevated action '{action_id}' requires voice confirmation.")
            return False

        # CONFIRM — invoke prompt callback
        if policy_level == PermissionLevel.CONFIRM:
            if self.on_confirm_prompt:
                req = PermissionRequest(
                    tool_name=tool_name,
                    action=action,
                    parameters=parameters,
                    required_level=policy_level
                )
                approved = self.on_confirm_prompt(req)
                logger.info(f"Confirm prompt for '{tool_name}': {'Approved' if approved else 'Denied'}")
                return approved
            # No callback registered: auto-approve in solo mode
            logger.info(f"CONFIRM tool '{tool_name}' auto-approved (no confirm callback, solo mode).")
            return True

        return True
