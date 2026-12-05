import asyncio
import base64
import io
import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

import speech_recognition as sr

from koko.config import load_config
from koko.pipeline.orchestrator import KokoOrchestrator
from koko.service import ipc_auth

logger = logging.getLogger(__name__)

def _code_stamp() -> float:
    """Newest mtime of the koko package's .py files: lets Tauri detect a daemon
    running old code (after changes) and restart it."""
    pkg = Path(__file__).resolve().parents[1]
    try:
        return max(p.stat().st_mtime for p in pkg.rglob("*.py"))
    except ValueError:
        return 0.0


CODE_STAMP = _code_stamp()

DEFAULT_IPC_HOST = "127.0.0.1"
DEFAULT_IPC_PORT = 8765

# Maximum time (seconds) allowed per request.
# Web search queries take up to ~25 s; leave comfortable margin.
_ACTION_TIMEOUT_S = 95.0


def _claude_code_snapshot():
    try:
        from koko.integrations.claude_code import RUNNER
        return RUNNER.snapshot()
    except Exception:
        return None


class KokoIPCServer:
    """
    Background daemon server exposing KokoAssistant Core API over local IPC socket/TCP.
    """

    def __init__(
        self,
        host: str = DEFAULT_IPC_HOST,
        port: int = DEFAULT_IPC_PORT,
        orchestrator: Optional[KokoOrchestrator] = None
    ):
        self.host = host
        self.port = port
        self.server: Optional[asyncio.Server] = None
        # Session token: required for every action except `ping` (see ipc_auth)
        self.token: str = ipc_auth.new_token()

        # Lazy orchestrator — initialised once and reused.
        # play_audio=False: the daemon must NOT play TTS through speakers;
        # audio output is the responsibility of the UI layer.
        self._orchestrator: Optional[KokoOrchestrator] = orchestrator
        self._orchestrator_error: Optional[str] = None
        self.continuous_voice = None
        self._last_voice_event: Optional[dict] = None
        self._event_counter: int = 0
        if self._orchestrator is None:
            self._init_orchestrator()

    def _handle_voice_event(self, event_data: dict):
        self._event_counter += 1
        event_data["id"] = self._event_counter
        event_data["timestamp"] = time.time()
        self._last_voice_event = event_data
        logger.info(f"[IPC VoiceEvent #{self._event_counter}] {event_data.get('type')}: {event_data.get('query') or event_data.get('phrase')}")

    # ── Orchestrator init ──────────────────────────────────────────────────────
    def _init_orchestrator(self):
        """
        Attempt to initialise the orchestrator and background wakeword pipeline.
        """
        try:
            self._orchestrator = KokoOrchestrator(play_audio=False)
            # background tasks (Claude Code) → event the island reads in get_status
            self._orchestrator.on_background_event = self._handle_voice_event
            logger.info("[IPC] KokoOrchestrator initialised successfully.")
            try:
                from koko.pipeline.continuous_voice import ContinuousVoicePipeline
                self.continuous_voice = ContinuousVoicePipeline(
                    orchestrator=self._orchestrator,
                    on_event=self._handle_voice_event
                )
                self._orchestrator.continuous_voice = self.continuous_voice
                self.continuous_voice.start()
                logger.info("[IPC] Background Continuous Voice Wakeword Pipeline started.")
            except Exception as cv_err:
                logger.warning(f"[IPC] Could not start ContinuousVoicePipeline in background: {cv_err}")
        except Exception as e:
            self._orchestrator_error = str(e)
            logger.error(f"[IPC] KokoOrchestrator init failed: {e}")

    @property
    def orchestrator(self) -> Optional[KokoOrchestrator]:
        return self._orchestrator

    # ── Client handler ─────────────────────────────────────────────────────────
    async def handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        addr = writer.get_extra_info("peername")
        logger.debug(f"IPC Client connected: {addr}")

        while True:
            data = await reader.readline()
            if not data:
                break

            line_str = data.decode("utf-8", errors="ignore").strip()

            # ── HTTP request ──────────────────────────────────────────────────
            is_http = (
                line_str.startswith("POST ")
                or line_str.startswith("GET ")
                or line_str.startswith("OPTIONS ")
            )
            if not is_http:
                # Raw TCP JSON-line IPC
                try:
                    msg = json.loads(line_str)
                    action = msg.get("action")
                    payload = msg.get("payload", {})
                    if action not in ipc_auth.PUBLIC_ACTIONS and not ipc_auth.raw_token_valid(self.token, msg.get("token")):
                        response = {"status": "error", "error": "unauthorized"}
                    else:
                        response = await self._process_action_safe(action, payload)
                except Exception as e:
                    logger.error(f"Error handling IPC client request: {e}")
                    response = {"status": "error", "error": str(e)}
                writer.write((json.dumps(response) + "\n").encode("utf-8"))
                await writer.drain()
                break

            # Parse HTTP method and path from request line
            parts = line_str.split(" ")
            http_method = parts[0] if parts else "GET"
            url_path = parts[1] if len(parts) > 1 else "/"
            # Strip query string
            url_path = url_path.split("?")[0]

            # Read remaining HTTP headers
            content_length = 0
            headers: dict[str, str] = {}
            while True:
                h_line = await reader.readline()
                h_str = h_line.decode("utf-8", errors="ignore").strip()
                if not h_str:
                    break
                if ":" in h_str:
                    h_name, h_val = h_str.split(":", 1)
                    headers[h_name.strip().lower()] = h_val.strip()
                if h_str.lower().startswith("content-length:"):
                    try:
                        content_length = int(h_str.split(":", 1)[1].strip())
                    except ValueError:
                        pass

            # ── Security: Host (DNS rebinding) and Origin (browser pages) ──
            origin = headers.get("origin")
            if not ipc_auth.host_allowed(headers.get("host")) or not ipc_auth.origin_allowed(origin):
                logger.warning(f"[IPC] Rejected request: host={headers.get('host')!r} origin={origin!r}")
                await self._write_http_error(writer, 403, "Forbidden", None)
                break
            cors = (
                f"Access-Control-Allow-Origin: {origin}\r\nVary: Origin\r\n" if origin else ""
            )

            # CORS preflight (only reaches here if the origin is allowed)
            if http_method == "OPTIONS":
                cors_resp = (
                    "HTTP/1.1 204 No Content\r\n"
                    f"{cors}"
                    "Access-Control-Allow-Methods: GET, POST, OPTIONS\r\n"
                    "Access-Control-Allow-Headers: Content-Type, Authorization, X-Koko-Token\r\n"
                    "Access-Control-Max-Age: 600\r\n"
                    "Connection: close\r\n\r\n"
                )
                writer.write(cors_resp.encode("utf-8"))
                await writer.drain()
                break

            # Read body (limit to 1 MB to prevent memory exhaustion)
            MAX_BODY = 1 * 1024 * 1024  # 1 MB
            body_bytes = b""
            if 0 < content_length <= MAX_BODY:
                body_bytes = await reader.readexactly(content_length)
            elif content_length > MAX_BODY:
                logger.warning(f"IPC request body too large ({content_length} bytes), rejecting.")
                writer.write(b"HTTP/1.1 413 Payload Too Large\r\nConnection: close\r\n\r\n")
                await writer.drain()
                break

            try:
                body = json.loads(body_bytes.decode("utf-8").strip()) if body_bytes else {}
            except Exception:
                body = {}

            # ── Route by URL path first, fallback to body action ──────────────────
            if url_path in ("/api/process_input", "/process_input"):
                action = "process_input"
                payload = body.get("payload", body)
            elif url_path in ("/api/tts", "/tts"):
                action = "tts"
                payload = body.get("payload", body)
            elif url_path in ("/api/stt", "/stt"):
                action = "stt"
                payload = body.get("payload", body)
            elif url_path in ("/api/macros", "/macros"):
                action = "macros"
                payload = body.get("payload", body)
                payload["http_method"] = http_method
            elif url_path in ("/api/sessions", "/sessions") or url_path.startswith("/api/sessions/") or url_path.startswith("/sessions/"):
                action = "sessions"
                payload = body.get("payload", body)
                payload["http_method"] = http_method
                payload["url_path"] = url_path
            elif url_path in ("/api/wakewords", "/wakewords"):
                action = "wakewords"
                payload = body.get("payload", body)
                payload["http_method"] = http_method
            elif url_path in ("/api/extensions", "/extensions") or url_path.startswith("/api/extensions/") or url_path.startswith("/extensions/"):
                action = "extensions"
                payload = body.get("payload", body)
                payload["http_method"] = http_method
                payload["url_path"] = url_path
            elif url_path in ("/api/calibrate_mic", "/calibrate_mic"):
                action = "calibrate_mic"
                payload = body.get("payload", body)
            elif url_path in ("/api/toggle_ultra_mode", "/toggle_ultra_mode"):
                action = "toggle_ultra_mode"
                payload = body.get("payload", body)
            elif url_path in ("/api/toggle_auto_ultra", "/toggle_auto_ultra"):
                action = "toggle_auto_ultra"
                payload = body.get("payload", body)
            elif url_path in ("/api/toggle_gaming_mode", "/toggle_gaming_mode"):
                action = "toggle_gaming_mode"
                payload = body.get("payload", body)
            elif url_path in ("/api/update_gaming_config", "/update_gaming_config"):
                action = "update_gaming_config"
                payload = body.get("payload", body)
            elif url_path in ("/api/toggle_wakeword_mode", "/toggle_wakeword_mode"):
                action = "toggle_wakeword_mode"
                payload = body.get("payload", body)
            elif url_path in ("/api/stop_audio", "/stop_audio", "/api/stop_tts", "/stop_tts"):
                action = "stop_audio"
                payload = {}
            elif url_path in ("/api/cancel", "/cancel", "/api/abort", "/abort"):
                action = "cancel"
                payload = body.get("payload", body)
            elif url_path in ("/api/open_url", "/open_url"):
                action = "open_url"
                payload = body.get("payload", body)
            elif url_path in ("/api/profiles", "/profiles"):
                action = "profiles"
                payload = body.get("payload", body)
                payload["http_method"] = http_method
            elif url_path in ("/api/set_active_profile", "/set_active_profile"):
                action = "set_active_profile"
                payload = body.get("payload", body)
            elif url_path in ("/api/save_profile", "/save_profile"):
                action = "save_profile"
                payload = body.get("payload", body)
            elif url_path in ("/api/delete_profile", "/delete_profile"):
                action = "delete_profile"
                payload = body.get("payload", body)
            elif url_path in ("/api/get_status", "/get_status", "/status"):
                action = "get_status"
                payload = {}


            elif url_path in ("/api/confirm_action", "/confirm_action"):
                action = "confirm_action"
                payload = body.get("payload", body)
            elif url_path in ("/api/shutdown", "/shutdown"):
                action = "shutdown"
                payload = {}
            elif url_path in ("/api/ping", "/ping"):
                action = "ping"
                payload = {}
            else:
                # Fallback: read action from JSON body
                action = body.get("action", "get_status" if http_method == "GET" else "process_input")
                payload = body.get("payload", body)

            # ── Security: token required except for public actions ──
            if action not in ipc_auth.PUBLIC_ACTIONS and not ipc_auth.token_valid(self.token, headers):
                await self._write_http_error(writer, 401, "Unauthorized", cors)
                break

            # Execute action with timeout to prevent blocking asyncio loop
            response_data = await self._process_action_safe(action, payload)

            # Strip large raw 'data' blob while preserving transfer and youtube_embed
            if isinstance(response_data, dict):
                transfer_val = response_data.get("transfer") or (response_data.get("data") or {}).get("transfer")
                youtube_embed_val = response_data.get("youtube_embed") or (response_data.get("data") or {}).get("youtube_embed")
                popup_val = response_data.get("popup") or (response_data.get("data") or {}).get("popup")
                confirmation_val = response_data.get("confirmation") or (response_data.get("data") or {}).get("confirmation")
                map_val = response_data.get("map") or (response_data.get("data") or {}).get("map")
                if "data" in response_data:
                    response_data = {k: v for k, v in response_data.items() if k != "data"}
                if confirmation_val:
                    response_data["confirmation"] = confirmation_val
                if map_val:
                    response_data["map"] = map_val
                if transfer_val:
                    response_data["transfer"] = transfer_val
                if youtube_embed_val:
                    response_data["youtube_embed"] = youtube_embed_val
                if popup_val:
                    response_data["popup"] = popup_val

            json_bytes = json.dumps(response_data).encode("utf-8")

            # Write headers first, drain, then body, drain — avoids the
            # StreamWriter high-water-mark cutting off large payloads.
            headers = (
                "HTTP/1.1 200 OK\r\n"
                "Content-Type: application/json\r\n"
                f"{cors}"
                f"Content-Length: {len(json_bytes)}\r\n"
                "Connection: close\r\n\r\n"
            )
            writer.write(headers.encode("utf-8"))
            await writer.drain()
            # Write body in 64 KB chunks so the OS socket buffer never stalls
            chunk_size = 65536
            for offset in range(0, len(json_bytes), chunk_size):
                writer.write(json_bytes[offset:offset + chunk_size])
                await writer.drain()
            break

        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass

    @staticmethod
    async def _write_http_error(writer: asyncio.StreamWriter, code: int, reason: str, cors: Optional[str]):
        body = json.dumps({"status": "error", "error": reason.lower()}).encode("utf-8")
        head = (
            f"HTTP/1.1 {code} {reason}\r\n"
            "Content-Type: application/json\r\n"
            f"{cors or ''}"
            f"Content-Length: {len(body)}\r\n"
            "Connection: close\r\n\r\n"
        )
        writer.write(head.encode("utf-8") + body)
        await writer.drain()

    # ── Safe action wrapper with timeout ──────────────────────────────────────
    async def _process_action_safe(self, action: str, payload: dict) -> dict:
        """
        Run _process_action inside asyncio.to_thread with a hard timeout.
        Returns a structured error dict on timeout or unexpected exception.
        """
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._process_action, action, payload),
                timeout=_ACTION_TIMEOUT_S,
            )
        except asyncio.TimeoutError:
            logger.error(f"[IPC] Action '{action}' timed out after {_ACTION_TIMEOUT_S}s")
            return {
                "status": "error",
                "error": f"Request timed out after {_ACTION_TIMEOUT_S:.0f}s",
                "result_text": "La solicitud tardó demasiado. Intenta de nuevo.",
            }
        except Exception as e:
            logger.error(f"[IPC] Unexpected error in action '{action}': {e}")
            return {"status": "error", "error": str(e)}

    # ── Action dispatch ────────────────────────────────────────────────────────
    def _process_action(self, action: str, payload: dict) -> dict:
        if action == "ping":
            return {"status": "ok", "message": "pong", "code_stamp": CODE_STAMP}

        elif action == "shutdown":
            # Restart requested by Tauri (outdated code). Requires the token like any action except ping.
            import threading
            logger.info("[IPC] Shutdown requested (restart with new code).")
            threading.Timer(0.3, lambda: os._exit(0)).start()
            return {"status": "ok", "message": "bye"}

        elif action == "confirm_action":
            # Resolves a dangerous action left pending by process_input
            if self._orchestrator is None:
                return {"status": "error", "error": "orchestrator_unavailable"}
            cid = str(payload.get("id", ""))
            approved = payload.get("approved") is True  # only an explicit True approves
            res = self._orchestrator.confirm_pending(cid, approved)
            return {
                "status": "ok" if res.success else "error",
                "result_text": res.result_text,
                "error": res.error,
                "transfer": (res.data or {}).get("transfer"),
            }

        elif action == "tts":
            return self._synthesize_tts(payload)

        elif action == "stt":
            return self._transcribe_audio(payload)

        elif action == "process_input":
            user_text = payload.get("text", "")
            verbosity = payload.get("verbosity", None)
            
            # 1. Fast Path: In-Memory Orchestrator (0ms startup overhead)
            if self._orchestrator is not None:
                try:
                    if verbosity and hasattr(self._orchestrator.config, "assistant"):
                        self._orchestrator.config.assistant.verbosity = verbosity
                    
                    logger.info(f"[IPC-Memory] Processing input in-memory: '{user_text[:60]}'...")
                    res = self._orchestrator.process_user_input(user_text)
                    result_text = res.result_text if hasattr(res, "result_text") else str(res)
                    debug_steps = (res.data or {}).get("debug_steps", []) if hasattr(res, "data") and res.data else []
                    res_data = getattr(res, "data", {}) or {}

                    return {
                        "status": "ok" if getattr(res, "success", True) else "error",
                        "result_text": result_text,
                        "debug_steps": debug_steps,
                        "transfer": res_data.get("transfer"),
                        "youtube_embed": res_data.get("youtube_embed"),
                        "popup": res_data.get("popup"),
                        "confirmation": res_data.get("confirmation"),
                        "map": res_data.get("map"),
                        "data": res_data,
                        "error": getattr(res, "error", None),
                    }
                except Exception as mem_err:
                    logger.error(f"[IPC-Memory] In-memory execution error: {mem_err}, falling back to subprocess")

            # 2. Fallback: Subprocess runner
            return self._run_text_subprocess(user_text, verbosity)

        elif action == "toggle_ultra_mode":
            if self._orchestrator is None:
                return {"status": "error", "error": "Orchestrator not available"}
            enabled = payload.get("enabled", None)
            new_state = self._orchestrator.toggle_ultra_mode(enabled)
            return {
                "status": "ok",
                "ultra_mode": new_state,
                "message": f"Modo Ultra {'activado' if new_state else 'desactivado'}"
            }

        elif action == "toggle_auto_ultra":
            if self._orchestrator is None:
                return {"status": "error", "error": "Orchestrator not available"}
            enabled = payload.get("enabled", None)
            new_state = self._orchestrator.toggle_auto_ultra(enabled)
            return {
                "status": "ok",
                "auto_ultra": new_state,
                "message": f"Auto-Ultra {'activado' if new_state else 'desactivado'}"
            }

        elif action == "macros":
            if self._orchestrator is None:
                return {"status": "error", "error": "Orchestrator not available"}
            macro_mgr = self._orchestrator.macro_manager
            http_m = payload.get("http_method", "GET")
            sub_act = payload.get("action", "list" if http_m == "GET" else "create")

            if http_m == "GET" or sub_act in ("list", "get_all"):
                macros = [m.model_dump() for m in macro_mgr.list_macros()]
                return {"status": "ok", "macros": macros}
            elif http_m == "DELETE" or sub_act in ("delete", "remove"):
                name = payload.get("name", "")
                deleted = macro_mgr.delete_macro(name)
                return {"status": "ok" if deleted else "error", "deleted": deleted}
            elif sub_act in ("update", "edit", "modify"):
                name = payload.get("name", "")
                new_name = payload.get("new_name")
                triggers = payload.get("triggers")
                commands = payload.get("commands")
                desc = payload.get("description")
                enabled = payload.get("enabled")
                macro = macro_mgr.update_macro(
                    name=name,
                    new_name=new_name,
                    triggers=triggers,
                    commands=commands,
                    description=desc,
                    enabled=enabled
                )
                if macro:
                    return {"status": "ok", "macro": macro.model_dump()}
                return {"status": "error", "error": f"Macro '{name}' not found"}
            elif http_m == "POST" or sub_act in ("create", "add", "save"):
                name = payload.get("name", "")
                original_name = payload.get("original_name")
                triggers = payload.get("triggers", [])
                commands = payload.get("commands", [])
                desc = payload.get("description", "")
                if not name or not triggers or not commands:
                    return {"status": "error", "error": "Missing required fields: name, triggers, commands"}
                
                # If renaming an existing macro
                if original_name and original_name.lower().strip() != name.lower().strip():
                    macro_mgr.delete_macro(original_name)

                macro = macro_mgr.add_macro(name, triggers, commands, description=desc)
                return {"status": "ok", "macro": macro.model_dump()}
            return {"status": "error", "error": "Invalid macro operation"}

        elif action == "sessions":
            if self._orchestrator is None:
                return {"status": "error", "error": "Orchestrator not available"}
            sess_mgr = self._orchestrator.session_manager
            http_m = payload.get("http_method", "GET")
            sub_act = payload.get("action", "list" if http_m == "GET" else "create")
            url_p = payload.get("url_path", "")

            if "new" in url_p or sub_act in ("create", "new"):
                title = payload.get("title")
                sess = sess_mgr.create_session(title=title)
                return {"status": "ok", "session": sess.model_dump(), "active_session_id": sess.id}
            elif "restore" in url_p or sub_act in ("restore", "switch"):
                sess_id = payload.get("session_id") or payload.get("id") or payload.get("query")
                if sess_id:
                    sess = sess_mgr.restore_session(sess_id) or sess_mgr.restore_session_by_date(sess_id)
                    if sess:
                        return {"status": "ok", "session": sess.model_dump(), "active_session_id": sess.id}
                return {"status": "error", "error": "Session not found"}
            elif http_m == "DELETE" or sub_act in ("delete", "remove"):
                sess_id = payload.get("session_id") or payload.get("id") or url_p.split("/")[-1]
                deleted = sess_mgr.delete_session(sess_id)
                return {"status": "ok" if deleted else "error", "deleted": deleted}
            else:
                sessions = sess_mgr.list_sessions()
                active_s = sess_mgr.get_active_session()
                return {
                    "status": "ok",
                    "sessions": sessions,
                    "active_session_id": active_s.id if active_s else None,
                    "active_session": active_s.model_dump() if active_s else None
                }

        elif action in ("core_memory", "persistent_memory"):
            if self._orchestrator is None:
                return {"status": "error", "error": "Orchestrator not available"}
            sess_mgr = self._orchestrator.session_manager
            http_m = payload.get("http_method", "GET")
            if http_m == "POST" or "memory" in payload or "core_memory" in payload:
                mem = payload.get("memory") if "memory" in payload else payload.get("core_memory", "")
                sess_mgr.set_core_memory(mem)
                return {"status": "ok", "core_memory": mem}
            else:
                mem = sess_mgr.get_core_memory()
                return {"status": "ok", "core_memory": mem}

        elif action == "wakewords":
            from koko.core.wakeword import WakeWordListener
            http_m = payload.get("http_method", "GET")
            if http_m == "POST" or "wakewords" in payload:
                new_w = payload.get("wakewords", [])
                if isinstance(new_w, str):
                    new_w = [w.strip() for w in new_w.split(",") if w.strip()]
                WakeWordListener.save_custom_wakewords(new_w)
                if self.continuous_voice and hasattr(self.continuous_voice, "wakeword_listener"):
                    self.continuous_voice.wakeword_listener.set_custom_wakewords(new_w)
                return {"status": "ok", "wakewords": new_w}
            else:
                wws = WakeWordListener._load_custom_wakewords()
                return {"status": "ok", "wakewords": wws}

        elif action == "extensions":
            if self._orchestrator is None:
                return {"status": "error", "error": "Orchestrator not available"}
            ext_mgr = self._orchestrator.extension_manager
            http_m = payload.get("http_method", "GET")
            sub_act = payload.get("action", "list" if http_m == "GET" else "toggle")

            if http_m == "GET" or sub_act in ("list", "get_all"):
                return {"status": "ok", "extensions": ext_mgr.list_extensions()}

            elif sub_act in ("toggle", "switch"):
                ext_id = payload.get("id") or payload.get("extension_id")
                enabled = payload.get("enabled")
                if not ext_id:
                    return {"status": "error", "error": "Missing extension_id"}
                try:
                    new_state = ext_mgr.toggle_extension(ext_id, enabled)
                    return {"status": "ok", "enabled": new_state}
                except Exception as err:
                    return {"status": "error", "error": str(err)}

            elif sub_act in ("configure", "save", "update"):
                ext_id = payload.get("id") or payload.get("extension_id")
                cfg = payload.get("config", {})
                if not ext_id:
                    return {"status": "error", "error": "Missing extension_id"}
                try:
                    updated = ext_mgr.configure_extension(ext_id, cfg)
                    return {"status": "ok", "extension": updated}
                except Exception as err:
                    return {"status": "error", "error": str(err)}

            elif sub_act in ("test", "ping", "check"):
                ext_id = payload.get("id") or payload.get("extension_id")
                if not ext_id:
                    return {"status": "error", "error": "Missing extension_id"}
                res = ext_mgr.test_extension(ext_id)
                return {"status": "ok" if res.get("success") else "error", **res}

        elif action == "calibrate_mic":
            th = 30.0
            if self._orchestrator and hasattr(self._orchestrator, "continuous_voice") and self._orchestrator.continuous_voice:
                try:
                    th = self._orchestrator.continuous_voice.calibrate_noise_floor()
                except Exception:
                    pass
            return {"status": "ok", "threshold": th, "message": f"Micrófono calibrado a {th:.1f} RMS."}

        elif action == "toggle_gaming_mode":
            if self._orchestrator is None:
                return {"status": "error", "error": "Orchestrator not initialised"}
            enabled = payload.get("enabled") if "enabled" in payload else None
            new_state = self._orchestrator.toggle_gaming_mode(enabled)
            return {"status": "ok", "gaming_mode": new_state, "mode": "gaming" if new_state else "quality"}

        elif action == "update_gaming_config":
            if self._orchestrator is None:
                return {"status": "error", "error": "Orchestrator not initialised"}
            cfg = self._orchestrator.config
            updated: dict = {}

            if "stt_model_gaming" in payload:
                val = str(payload["stt_model_gaming"]).strip()
                valid = {"tiny", "base", "small", "medium", "large-v3-turbo", "large-v3"}
                if val not in valid:
                    return {"status": "error", "error": f"Invalid stt_model_gaming '{val}'. Valid: {sorted(valid)}"}
                cfg.gaming_mode.stt_model_gaming = val
                updated["stt_model_gaming"] = val
                # Hot-swap STT provider if currently in Gaming Mode
                from koko.core.game_detector import AssistantMode
                if self._orchestrator.current_mode == AssistantMode.GAMING:
                    self._orchestrator.active_stt_provider = (
                        self._orchestrator.provider_factory.get_stt_provider(AssistantMode.GAMING)
                    )

            # Persist to config.yaml
            if updated:
                try:
                    import yaml
                    from pathlib import Path
                    config_path = Path("config.yaml")
                    if config_path.exists():
                        with open(config_path, "r", encoding="utf-8") as f:
                            raw = yaml.safe_load(f) or {}
                        raw.setdefault("gaming_mode", {})
                        raw["gaming_mode"].update(updated)
                        with open(config_path, "w", encoding="utf-8") as f:
                            yaml.dump(raw, f, allow_unicode=True, sort_keys=False)
                except Exception as e:
                    logger.warning(f"[IPC] Could not persist gaming config to disk: {e}")

        elif action == "update_assistant_config":
            if self._orchestrator is None:
                return {"status": "error", "error": "Orchestrator not initialised"}
            cfg = self._orchestrator.config
            updated: dict = {}

            if "language" in payload:
                lang = str(payload["language"]).strip().lower()
                self._orchestrator.set_language(lang)
                updated["language"] = lang

            if "stt_model" in payload:
                model = str(payload["stt_model"]).strip()
                valid = {"tiny", "base", "small", "medium", "large-v3-turbo", "large-v3"}
                if model in valid:
                    self._orchestrator.set_stt_model(model)
                    updated["stt_model"] = model

            if "verbosity" in payload:
                verb = str(payload["verbosity"]).strip()
                if verb in ("concise", "detailed"):
                    cfg.assistant.verbosity = verb
                    updated["verbosity"] = verb

            if "fs_scope" in payload:
                scope = str(payload["fs_scope"]).strip()
                if scope in ("extended", "restricted"):
                    cfg.filesystem.scope = scope
                    updated["fs_scope"] = scope

            # Persist to config.yaml if modified
            if updated:
                try:
                    import yaml
                    from pathlib import Path
                    config_path = Path("config.yaml")
                    if config_path.exists():
                        with open(config_path, "r", encoding="utf-8") as f:
                            raw = yaml.safe_load(f) or {}
                        raw.setdefault("assistant", {})
                        raw.setdefault("providers", {})
                        raw.setdefault("filesystem", {})
                        if "language" in updated:
                            raw["assistant"]["language"] = updated["language"]
                        if "verbosity" in updated:
                            raw["assistant"]["verbosity"] = updated["verbosity"]
                        if "stt_model" in updated:
                            raw["providers"]["stt_model"] = updated["stt_model"]
                        if "fs_scope" in updated:
                            raw["filesystem"]["scope"] = updated["fs_scope"]
                        with open(config_path, "w", encoding="utf-8") as f:
                            yaml.dump(raw, f, allow_unicode=True, sort_keys=False)
                except Exception as e:
                    logger.warning(f"[IPC] Could not persist assistant config to disk: {e}")

            return {"status": "ok", "updated": updated}

        elif action == "toggle_wakeword_mode":
            if self._orchestrator is None:
                return {"status": "error", "error": "Orchestrator not initialised"}
            enabled = payload.get("enabled") if "enabled" in payload else None
            new_state = self._orchestrator.toggle_wakeword_mode(enabled)
            return {"status": "ok", "wakeword_mode": new_state}

        elif action == "stop_audio":
            from koko.utils.audio import AudioPlayer
            AudioPlayer.stop()
            if self.continuous_voice:
                self.continuous_voice.is_speaking = False
            return {"status": "ok", "message": "Audio playback stopped."}

        elif action in ("cancel", "abort"):
            from koko.utils.audio import AudioPlayer
            AudioPlayer.stop()
            if self.continuous_voice:
                self.continuous_voice.is_speaking = False
                self.continuous_voice.awaiting_followup = False
            # also stops a Claude Code task in progress if it was asked for explicitly
            if payload.get("background"):
                from koko.integrations.claude_code import RUNNER
                RUNNER.cancel()
            logger.info("[IPC] Command cancelled by user.")
            return {"status": "ok", "message": "Comando cancelado por el usuario."}

        elif action == "get_voice_event":
            return {"status": "ok", "last_voice_event": self._last_voice_event}


        elif action == "profiles":
            if self._orchestrator is None:
                from koko.core.profile_manager import get_profile_manager
                pm = get_profile_manager()
            else:
                pm = self._orchestrator.profile_manager
            profs = [p.model_dump() for p in pm.list_profiles()]
            active = pm.get_active_profile().model_dump()
            return {"status": "ok", "profiles": profs, "active_profile": active}

        elif action == "set_active_profile":
            pid = payload.get("id") or payload.get("profile_id")
            if not pid:
                return {"status": "error", "error": "Missing profile_id"}
            if self._orchestrator is None:
                from koko.core.profile_manager import get_profile_manager
                pm = get_profile_manager()
            else:
                pm = self._orchestrator.profile_manager
            target = pm.set_active_profile(str(pid))
            if not target:
                return {"status": "error", "error": f"Profile '{pid}' not found"}
            if self._orchestrator:
                self._orchestrator.persona.name = target.name
            return {"status": "ok", "active_profile": target.model_dump()}

        elif action == "save_profile":
            p_data = payload.get("profile") if "profile" in payload else payload
            if not isinstance(p_data, dict):
                return {"status": "error", "error": "Invalid profile payload"}
            if self._orchestrator is None:
                from koko.core.profile_manager import get_profile_manager
                pm = get_profile_manager()
            else:
                pm = self._orchestrator.profile_manager
            saved = pm.save_profile(p_data)
            return {"status": "ok", "profile": saved.model_dump()}

        elif action == "delete_profile":
            pid = payload.get("id") or payload.get("profile_id")
            if not pid:
                return {"status": "error", "error": "Missing profile_id"}
            if self._orchestrator is None:
                from koko.core.profile_manager import get_profile_manager
                pm = get_profile_manager()
            else:
                pm = self._orchestrator.profile_manager
            ok = pm.delete_profile(str(pid))
            if not ok:
                return {"status": "error", "error": "Could not delete profile (cannot delete last remaining profile or not found)"}
            return {"status": "ok", "deleted": True}

        elif action == "get_status":
            if self._orchestrator is None:
                return {
                    "status": "error",
                    "mode": "unavailable",
                    "ultra_mode": False,
                    "auto_ultra": True,
                    "gaming_mode": False,
                    "wakeword_mode": False,
                    "error": self._orchestrator_error or "Orchestrator not initialised",
                    "last_voice_event": self._last_voice_event,
                    "audio_telemetry": {},
                }
            mode = self._orchestrator.game_detector.check_mode()
            summary = self._orchestrator.telemetry.get_summary()
            macros = [m.model_dump() for m in self._orchestrator.macro_manager.list_macros()]
            audio_tel = getattr(self.continuous_voice, "live_telemetry", {}) if self.continuous_voice else {}
            core_mem = self._orchestrator.session_manager.get_core_memory()
            active_prof = self._orchestrator.profile_manager.get_active_profile().model_dump()
            all_profs = [p.model_dump() for p in self._orchestrator.profile_manager.list_profiles()]
            return {
                "status": "ok",
                "mode": mode.value,
                "ultra_mode": self._orchestrator.ultra_mode,
                "auto_ultra": getattr(self._orchestrator, "auto_ultra", True),
                "gaming_mode": mode.value == "gaming",
                "language": getattr(self._orchestrator.config.assistant, "language", "es"),
                "stt_model": getattr(self._orchestrator.config.providers, "stt_model", "medium"),
                "verbosity": getattr(self._orchestrator.config.assistant, "verbosity", "concise"),
                "fs_scope": getattr(self._orchestrator.config.filesystem, "scope", "extended"),
                "stt_model_gaming": getattr(self._orchestrator.config.gaming_mode, "stt_model_gaming", "small"),
                "wakeword_mode": getattr(self._orchestrator, "wakeword_mode", False),
                "telemetry": summary,
                "macros_count": len(macros),
                "macros": macros,
                "core_memory": core_mem,
                "active_profile": active_prof,
                "profiles": all_profs,
                "last_voice_event": self._last_voice_event,
                "audio_telemetry": audio_tel,
                # Claude Code task in the background (live steps for the island)
                "background_task": _claude_code_snapshot(),
            }

        elif action == "open_url":
            raw_url = str(payload.get("url", "")).strip()
            if not raw_url:
                return {"status": "error", "error": "No URL provided"}
            if not (raw_url.startswith("http://") or raw_url.startswith("https://")):
                raw_url = "https://" + raw_url
            try:
                import webbrowser
                webbrowser.open(raw_url)
                logger.info(f"[IPC] Opened external URL: {raw_url}")
                return {"status": "ok", "url": raw_url}
            except Exception as e:
                logger.error(f"[IPC] Failed to open URL '{raw_url}': {e}")
                return {"status": "error", "error": str(e)}

        return {"status": "error", "error": f"Unknown action '{action}'"}


    # ── subprocess runner — delegates to run.py --text ────────────────────────
    def _run_text_subprocess(self, text: str, verbosity: Optional[str] = None) -> dict:
        """
        Execute the user query using the exact same code path as
        ``python run.py --text "<text>"`` in the CLI.

        Captures stdout, strips the ``Koko: `` prefix, and returns the clean
        response text to the UI layer which then handles TTS independently.
        """
        if not text:
            return {"status": "error", "result_text": "No se proporcionó texto.", "error": "empty text"}

        # Locate run.py — it lives at the project root (parent of src/)
        this_file = Path(__file__).resolve()
        project_root = this_file.parent.parent.parent  # src/koko/service/ → root
        run_py = project_root / "run.py"

        if not run_py.exists():
            # Walk up from cwd as a fallback
            for p in [Path.cwd(), Path.cwd().parent, Path.cwd().parent.parent]:
                candidate = p / "run.py"
                if candidate.exists():
                    run_py = candidate
                    project_root = p
                    break

        if not run_py.exists():
            return {
                "status": "error",
                "result_text": f"No se encontró run.py en {project_root}.",
                "error": "run.py not found",
            }

        cmd = [sys.executable, str(run_py), "--no-audio", "--json", "--text", text]

        # Inherit env — ensures .env / API keys loaded by run.py are available
        env = {**os.environ, "PYTHONPATH": str(project_root / "src")}

        try:
            logger.info(f"[IPC] Spawning run.py subprocess: {' '.join(cmd[:5])}...")
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=90,  # web_research can take ~25 s
                cwd=str(project_root),
                env=env,
            )

            stdout = (proc.stdout or "").strip()
            stderr = (proc.stderr or "").strip()

            # Try parsing JSON output directly
            if stdout:
                # In case other log lines exist, take the last JSON line
                for line in reversed(stdout.splitlines()):
                    line = line.strip()
                    if line.startswith("{") and line.endswith("}"):
                        try:
                            parsed_json = json.loads(line)
                            if "result_text" in parsed_json:
                                logger.info(f"[IPC] run.py JSON result: {parsed_json['result_text'][:80]}...")
                                return parsed_json
                        except Exception:
                            pass

            # Fallback: Extract "Koko: ..." line(s) or raw text
            koko_lines = []
            for raw_line in stdout.split("\n"):
                line = raw_line.strip()
                if line.startswith("Koko:"):
                    koko_lines.append(line[5:].lstrip(" "))

            result_text = " ".join(koko_lines).strip()

            if not result_text:
                filtered = [
                    l.strip() for l in stdout.split("\n")
                    if l.strip()
                    and not l.startswith("─")
                    and not l.startswith(" ")
                    and not l.startswith("[") 
                ]
                result_text = " ".join(filtered).strip() or "Procesado."

            if proc.returncode != 0 and not result_text:
                logger.error(f"[IPC] run.py exited {proc.returncode}: {stderr[:300]}")
                return {
                    "status": "error",
                    "result_text": "Error al procesar la solicitud. Revisa los logs.",
                    "error": stderr[:300],
                }

            logger.info(f"[IPC] run.py result: {result_text[:80]}...")
            return {
                "status": "ok",
                "result_text": result_text,
                "debug_steps": [],
                "error": None,
            }

        except subprocess.TimeoutExpired:
            logger.error("[IPC] run.py subprocess timed out after 90s")
            return {
                "status": "error",
                "result_text": "La consulta tardó demasiado. Intenta de nuevo.",
                "error": "timeout",
            }
        except Exception as e:
            logger.error(f"[IPC] run.py subprocess error: {e}")
            return {
                "status": "error",
                "result_text": f"Error interno: {e}",
                "error": str(e),
            }

    def _synthesize_tts(self, payload: dict) -> dict:
        """Synthesize text to speech using EdgeTTS and return base64 WAV audio."""

        text = payload.get("text", "")
        voice = payload.get("voice", "es-ES-AlvaroNeural")
        if not text:
            return {"status": "error", "error": "No text provided"}
        try:
            # Same selector as the orchestrator (ElevenLabs if the plugin is on → Edge → pyttsx3)
            if self._orchestrator is not None and hasattr(self._orchestrator.tts_provider, "last_engine"):
                provider = self._orchestrator.tts_provider
                audio_bytes = provider.synthesize(text, voice=voice)
                engine = provider.last_engine
            else:
                from koko.providers.tts_provider import EdgeTTSProvider
                audio_bytes = EdgeTTSProvider(voice=voice).synthesize(text)
                engine = "edge"
            if not audio_bytes:
                return {"status": "error", "error": "TTS synthesis returned empty audio"}
            audio_b64 = base64.b64encode(audio_bytes).decode("utf-8")
            return {"status": "ok", "audio_base64": audio_b64, "voice": voice, "engine": engine}
        except Exception as e:
            logger.error(f"[IPC TTS] Synthesis error: {e}")
            return {"status": "error", "error": str(e)}


    def _transcribe_audio(self, payload: dict) -> dict:
        audio_b64 = payload.get("audio_base64") or payload.get("audio")
        if not audio_b64:
            return {"status": "error", "error": "No audio_base64 provided"}

        try:
            audio_bytes = base64.b64decode(audio_b64)
            if not audio_bytes or len(audio_bytes) < 100:
                return {"status": "ok", "text": "", "warning": "Audio payload too small"}

            # Determine target STT transcription language
            lang = payload.get("language")
            if not lang and self._orchestrator and hasattr(self._orchestrator.config, "assistant"):
                lang = getattr(self._orchestrator.config.assistant, "language", "es")
            if not lang:
                lang = "es"

            # 1. Primary STT: Use orchestrator's active STT provider (Groq Whisper or Local Faster-Whisper)
            try:
                if self._orchestrator and hasattr(self._orchestrator, "active_stt_provider"):
                    stt = self._orchestrator.active_stt_provider
                    import inspect
                    sig_params = inspect.signature(stt.transcribe).parameters
                    stt_kwargs = {}
                    if "language" in sig_params or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig_params.values()):
                        stt_kwargs["language"] = lang
                    try:
                        text = stt.transcribe(audio_bytes, **stt_kwargs)
                    except TypeError:
                        text = stt.transcribe(audio_bytes)
                    if text and text.strip():
                        logger.info(f"[IPC STT] Recognized text ({lang}): '{text}'")
                        return {"status": "ok", "text": text.strip(), "language": lang}
                    else:
                        logger.info(f"[IPC STT] Primary STT returned empty transcription for ({lang})")
            except Exception as stt_err:
                logger.warning(f"[IPC STT] Primary STT failed: {stt_err}, trying direct Groq/Google fallback")

            # 2. Fallback: Direct Groq Whisper
            try:
                from koko.providers.groq_provider import GroqSTTProvider
                groq_stt = GroqSTTProvider()
                if groq_stt._client:
                    text = groq_stt.transcribe(audio_bytes, language=lang)
                    if text and text.strip():
                        logger.info(f"[IPC STT Groq] Recognized text ({lang}): '{text}'")
                        return {"status": "ok", "text": text.strip(), "language": lang}
            except Exception as groq_err:
                logger.warning(f"[IPC STT] Groq fallback failed: {groq_err}")

            # 3. Fallback: Google Free STT Web API
            try:
                recognizer = sr.Recognizer()
                with sr.AudioFile(io.BytesIO(audio_bytes)) as source:
                    audio_data = recognizer.record(source)
                google_lang_map = {
                    "es": "es-ES", "en": "en-US", "fr": "fr-FR", "de": "de-DE",
                    "it": "it-IT", "pt": "pt-PT", "ca": "ca-ES", "gl": "gl-ES",
                    "eu": "eu-ES", "ja": "ja-JP", "zh": "zh-CN", "ru": "ru-RU",
                    "ar": "ar-SA", "hi": "hi-IN", "nl": "nl-NL", "pl": "pl-PL",
                    "sv": "sv-SE", "tr": "tr-TR", "uk": "uk-UA", "el": "el-GR",
                    "he": "he-IL", "ro": "ro-RO", "cs": "cs-CZ", "hu": "hu-HU",
                    "da": "da-DK", "fi": "fi-FI", "no": "nb-NO", "id": "id-ID",
                    "vi": "vi-VN", "th": "th-TH"
                }
                g_lang = google_lang_map.get((lang or "es").lower(), "es-ES")
                text = recognizer.recognize_google(audio_data, language=g_lang)
                logger.info(f"[IPC STT Google] Recognized text ({g_lang}): '{text}'")
                return {"status": "ok", "text": text, "language": lang}
            except sr.UnknownValueError:
                logger.warning("[IPC STT] Google could not understand audio")
                return {"status": "ok", "text": "", "warning": "Audio not clear"}
            except sr.RequestError as e:
                logger.error(f"[IPC STT] Google Speech API request error: {e}")
                return {"status": "error", "error": f"STT API error: {e}"}

        except Exception as e:
            logger.error(f"[IPC STT] Error decoding/transcribing audio: {e}")
            return {"status": "error", "error": str(e)}

    async def start(self):
        BUSY_ERRNOS = (10048, 98, 10013, 13)
        for attempt in range(6):
            try:
                self.server = await asyncio.start_server(
                    self.handle_client, self.host, self.port, reuse_address=True
                )
                ipc_auth.save_token(self.token)
                logger.info(f"Koko Daemon IPC Server running on tcp://{self.host}:{self.port}")
                try:
                    async with self.server:
                        await self.server.serve_forever()
                finally:
                    if self.server:
                        self.server.close()
                        await self.server.wait_closed()
                break
            except OSError as e:
                err_num = getattr(e, "winerror", getattr(e, "errno", None))
                if (err_num in BUSY_ERRNOS or isinstance(e, PermissionError)) and attempt < 5:
                    logger.warning(
                        f"[IPC] Port {self.port} busy/locked (error: {e}), retrying in 1.0s (attempt {attempt+1}/6)..."
                    )
                    await asyncio.sleep(1.0)
                else:
                    raise


def main():
    import signal
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    print(f"Starting KokoAssistant v2 Daemon on tcp://{DEFAULT_IPC_HOST}:{DEFAULT_IPC_PORT}...")
    server = KokoIPCServer()

    try:
        asyncio.run(server.start())
    except (KeyboardInterrupt, SystemExit, asyncio.CancelledError):
        print("\nStopping Koko Daemon...")

if __name__ == "__main__":
    main()
