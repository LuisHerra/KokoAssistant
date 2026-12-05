"""Phase 0: daemon authentication and confirmation of dangerous actions."""
import asyncio
import json

import pytest

from koko.security import confirmation
from koko.service import ipc_auth


# ── ipc_auth ──────────────────────────────────────────────────────────────────
def test_origin_allowlist():
    assert ipc_auth.origin_allowed(None)  # non-browser client
    assert ipc_auth.origin_allowed("http://tauri.localhost")
    assert ipc_auth.origin_allowed("http://localhost:5173")
    assert not ipc_auth.origin_allowed("https://evil.example")
    assert not ipc_auth.origin_allowed("null")


def test_host_check_blocks_dns_rebinding():
    assert ipc_auth.host_allowed("127.0.0.1:8765")
    assert ipc_auth.host_allowed("localhost:8765")
    assert not ipc_auth.host_allowed("attacker.example:8765")


def test_token_validation():
    t = "secret-token"
    assert ipc_auth.token_valid(t, {"authorization": "Bearer secret-token"})
    assert ipc_auth.token_valid(t, {"x-koko-token": "secret-token"})
    assert not ipc_auth.token_valid(t, {"authorization": "Bearer wrong"})
    assert not ipc_auth.token_valid(t, {})
    assert ipc_auth.raw_token_valid(t, "secret-token")
    assert not ipc_auth.raw_token_valid(t, None)


# ── Daemon over HTTP (without orchestrator) ───────────────────────────────────
class _FakeOrchestrator:
    def __init__(self):
        self.calls = []

    def process_user_input(self, text):
        self.calls.append(text)
        from koko.tools.base import ToolResult
        return ToolResult(success=True, result_text="ok")


async def _http(port: int, raw: bytes) -> bytes:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(raw)
    await writer.drain()
    data = await reader.read()
    writer.close()
    return data


def _request(path: str, body: dict, headers: dict) -> bytes:
    payload = json.dumps(body).encode()
    head = f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: {len(payload)}\r\n"
    for k, v in headers.items():
        head += f"{k}: {v}\r\n"
    return head.encode() + b"\r\n" + payload


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("KOKO_IPC_TOKEN", "test-token")
    from koko.service.ipc_server import KokoIPCServer
    orch = _FakeOrchestrator()
    srv = KokoIPCServer(port=0, orchestrator=orch)
    return srv, orch


def _run_with_server(srv, coro_factory):
    async def main():
        server = await asyncio.start_server(srv.handle_client, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        try:
            return await coro_factory(port)
        finally:
            server.close()
            await server.wait_closed()
    return asyncio.run(main())


def test_http_requires_token(server):
    srv, orch = server
    body = {"action": "process_input", "payload": {"text": "abre la calculadora"}}
    resp = _run_with_server(srv, lambda port: _http(port, _request("/api/process_input", body, {})))
    assert resp.startswith(b"HTTP/1.1 401")
    assert orch.calls == []


def test_http_rejects_foreign_origin_even_with_token(server):
    srv, orch = server
    body = {"action": "process_input", "payload": {"text": "x"}}
    hdrs = {"Origin": "https://evil.example", "Authorization": "Bearer test-token"}
    resp = _run_with_server(srv, lambda port: _http(port, _request("/api/process_input", body, hdrs)))
    assert resp.startswith(b"HTTP/1.1 403")
    assert orch.calls == []


def test_http_accepts_valid_token_and_echoes_origin(server):
    srv, orch = server
    body = {"action": "process_input", "payload": {"text": "hola"}}
    hdrs = {"Origin": "http://tauri.localhost", "Authorization": "Bearer test-token"}
    resp = _run_with_server(srv, lambda port: _http(port, _request("/api/process_input", body, hdrs)))
    assert resp.startswith(b"HTTP/1.1 200")
    assert b"Access-Control-Allow-Origin: http://tauri.localhost" in resp
    assert b"Access-Control-Allow-Origin: *" not in resp
    assert orch.calls == ["hola"]


def test_ping_is_public(server):
    srv, _ = server
    raw = b"GET /api/ping HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n"
    resp = _run_with_server(srv, lambda port: _http(port, raw))
    assert resp.startswith(b"HTTP/1.1 200")


# ── classification of dangerous actions ───────────────────────────────────────
@pytest.mark.parametrize(
    "tool,params,dangerous",
    [
        ("system_action", {"action": "execute_command", "target": "del /s C:\\x"}, True),
        ("system_action", {"action": "open", "target": "notas.txt"}, False),
        ("system_action", {"action": "close", "target": "chrome"}, True),
        ("file_ops", {"action": "delete", "target": "a.txt"}, True),
        ("file_ops", {"action": "list", "target": "Descargas"}, False),
        ("shutdown", {"action": "shutdown"}, True),
        ("shutdown", {"action": "cancel"}, False),
        ("git_control", {"command": "push"}, True),
        ("git_control", {"command": "status"}, False),
        ("whatsapp", {"contact": "Ana", "message": "hola"}, True),
        ("email", {"action": "check"}, False),
        ("volume_control", {"level": 50}, False),
    ],
)
def test_classify(tool, params, dangerous):
    assert (confirmation.classify(tool, params) is not None) is dangerous


def test_orchestrator_holds_dangerous_action_until_confirmed():
    from unittest.mock import MagicMock

    from koko.nlu.schemas import IntentType, ParsedIntent
    from koko.pipeline.orchestrator import KokoOrchestrator
    from koko.tools.base import ToolResult

    orch = KokoOrchestrator(play_audio=False)  # no callback → two-phase (UI)
    orch.tool_registry.dispatch = MagicMock(return_value=ToolResult(success=True, result_text="WhatsApp enviado"))
    intent = ParsedIntent(id=0, intent=IntentType.WHATSAPP, parameters={"contact": "Ana", "message": "hola"})
    orch.active_nlu_provider.parse_intent_list = MagicMock(return_value=[intent])

    res = orch.process_user_input("manda hola a Ana por WhatsApp")
    conf = (res.data or {}).get("confirmation")
    assert conf and conf["tool"] == "whatsapp"
    orch.tool_registry.dispatch.assert_not_called()  # nothing has been sent

    # Rejecting doesn't execute and uses up the id
    other = orch.confirm_pending(conf["id"], approved=False)
    assert other.success and orch.tool_registry.dispatch.call_count == 0
    assert orch.confirm_pending(conf["id"], approved=True).error == "confirmation_expired"

    # New request + approve → executes exactly once
    res = orch.process_user_input("manda hola a Ana por WhatsApp")
    cid = res.data["confirmation"]["id"]
    done = orch.confirm_pending(cid, approved=True)
    assert done.success
    assert orch.tool_registry.dispatch.call_count == 1


def test_pending_is_single_use():
    store = confirmation.PendingConfirmations()
    p = store.add(object(), {"title": "t", "detail": "d", "confirm_label": "c"}, "es")
    assert store.pop(p.id) is p
    assert store.pop(p.id) is None
