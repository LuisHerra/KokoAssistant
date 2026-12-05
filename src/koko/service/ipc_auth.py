"""
Authentication and origin checks for the local IPC daemon (127.0.0.1:8765).

Threat model: any web page open in the browser can send requests to
127.0.0.1. Without these checks a malicious page could call `process_input`
and reach tools such as `system_action` (terminal commands).

Measures:
  1. Per-session token: the daemon generates it on startup (or takes it from
     KOKO_IPC_TOKEN) and writes it to ~/.koko/ipc_token, which only the user
     can read. Legitimate clients (Tauri, CLI) read it from there and send it
     in `Authorization: Bearer <token>`.
  2. Origin allowlist: if the request carries `Origin`, it must be the Tauri
     app's or the Vite dev server's. CORS echoes back the allowed origin and
     never `*`.
  3. Host check against DNS rebinding: only `127.0.0.1` / `localhost`.
"""
from __future__ import annotations

import hmac
import logging
import os
import secrets
from pathlib import Path
from typing import Mapping, Optional

logger = logging.getLogger(__name__)

TOKEN_ENV = "KOKO_IPC_TOKEN"
EXTRA_ORIGINS_ENV = "KOKO_IPC_EXTRA_ORIGINS"

# Actions that need no token (no side effects, used to detect whether the daemon is running).
PUBLIC_ACTIONS = frozenset({"ping"})

DEFAULT_ALLOWED_ORIGINS = frozenset(
    {
        "tauri://localhost",
        "http://tauri.localhost",
        "https://tauri.localhost",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    }
)

ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]"})


def token_path() -> Path:
    return Path(os.path.expanduser("~")) / ".koko" / "ipc_token"


def new_token() -> str:
    """Session token: KOKO_IPC_TOKEN if defined, otherwise a random one."""
    return os.environ.get(TOKEN_ENV, "").strip() or secrets.token_urlsafe(32)


def save_token(token: str) -> None:
    """Save the token to ~/.koko/ipc_token (only when the daemon actually starts listening)."""
    path = token_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Write with restrictive permissions (on Windows the user profile already restricts access).
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(token)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    except OSError as e:
        logger.error(f"[IPC auth] Could not write {path}: {e}")


def read_token() -> Optional[str]:
    """For Python clients: read the current daemon's token."""
    env = os.environ.get(TOKEN_ENV, "").strip()
    if env:
        return env
    try:
        return token_path().read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def allowed_origins() -> frozenset[str]:
    extra = {o.strip() for o in os.environ.get(EXTRA_ORIGINS_ENV, "").split(",") if o.strip()}
    return DEFAULT_ALLOWED_ORIGINS | extra


def origin_allowed(origin: Optional[str]) -> bool:
    """No Origin (a non-browser client) → allowed; the token still protects it."""
    if not origin:
        return True
    return origin in allowed_origins()


def host_allowed(host: Optional[str]) -> bool:
    if not host:
        return True  # HTTP/1.0 or raw clients
    name = host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]")[0] + "]"
    return name.lower() in ALLOWED_HOSTS


def token_valid(expected: str, headers: Mapping[str, str]) -> bool:
    auth = headers.get("authorization", "")
    supplied = ""
    if auth.lower().startswith("bearer "):
        supplied = auth[7:].strip()
    else:
        supplied = headers.get("x-koko-token", "").strip()
    return bool(supplied) and hmac.compare_digest(supplied.encode(), expected.encode())


def raw_token_valid(expected: str, supplied: Optional[str]) -> bool:
    return bool(supplied) and hmac.compare_digest(str(supplied).encode(), expected.encode())
