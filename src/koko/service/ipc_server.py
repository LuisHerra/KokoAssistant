import asyncio
import base64
import io
import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional

import speech_recognition as sr

from koko.config import load_config
from koko.pipeline.orchestrator import KokoOrchestrator

logger = logging.getLogger(__name__)

DEFAULT_IPC_HOST = "127.0.0.1"
DEFAULT_IPC_PORT = 8765

# Maximum time (seconds) allowed per request.
# Web search queries take up to ~25 s; leave comfortable margin.
_ACTION_TIMEOUT_S = 95.0


class KokoIPCServer:
    """
    Background daemon server exposing KokoAssistant Core API over local IPC socket/TCP.
    """

    def __init__(self, host: str = DEFAULT_IPC_HOST, port: int = DEFAULT_IPC_PORT):
        self.host = host
        self.port = port
        self.server: Optional[asyncio.Server] = None

        # Lazy orchestrator — initialised once and reused.
        # play_audio=False: the daemon must NOT play TTS through speakers;
        # audio output is the responsibility of the UI layer.
        self._orchestrator: Optional[KokoOrchestrator] = None
        self._orchestrator_error: Optional[str] = None
        self._init_orchestrator()

    # ── Orchestrator init ──────────────────────────────────────────────────────
    def _init_orchestrator(self):
        """
        Attempt to initialise the orchestrator.  If anything goes wrong we
        store the error and keep serving — the server stays online and returns
        descriptive error payloads instead of crashing entirely.
        """
        try:
            self._orchestrator = KokoOrchestrator(play_audio=False)
            logger.info("[IPC] KokoOrchestrator initialised successfully.")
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
            while True:
                h_line = await reader.readline()
                h_str = h_line.decode("utf-8", errors="ignore").strip()
                if not h_str:
                    break
                if h_str.lower().startswith("content-length:"):
                    try:
                        content_length = int(h_str.split(":", 1)[1].strip())
                    except ValueError:
                        pass

            # CORS preflight
            if http_method == "OPTIONS":
                cors_resp = (
                    "HTTP/1.1 204 No Content\r\n"
                    "Access-Control-Allow-Origin: *\r\n"
                    "Access-Control-Allow-Methods: GET, POST, OPTIONS\r\n"
                    "Access-Control-Allow-Headers: Content-Type, Authorization\r\n"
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
            elif url_path in ("/api/get_status", "/get_status", "/status"):
                action = "get_status"
                payload = {}
            elif url_path in ("/api/ping", "/ping"):
                action = "ping"
                payload = {}
            else:
                # Fallback: read action from JSON body
                action = body.get("action", "get_status" if http_method == "GET" else "process_input")
                payload = body.get("payload", body)

            # Execute action with timeout to prevent blocking asyncio loop
            response_data = await self._process_action_safe(action, payload)

            # Strip the raw 'data' blob (may contain large web-search context) —
            # the UI only needs result_text, status, debug_steps, transfer, and error.
            if isinstance(response_data, dict):
                transfer_val = response_data.get("transfer") or (response_data.get("data") or {}).get("transfer")
                if "data" in response_data:
                    response_data = {k: v for k, v in response_data.items() if k != "data"}
                if transfer_val:
                    response_data["transfer"] = transfer_val

            json_bytes = json.dumps(response_data).encode("utf-8")

            # Write headers first, drain, then body, drain — avoids the
            # StreamWriter high-water-mark cutting off large payloads.
            headers = (
                "HTTP/1.1 200 OK\r\n"
                "Content-Type: application/json\r\n"
                "Access-Control-Allow-Origin: *\r\n"
                "Access-Control-Allow-Headers: Content-Type\r\n"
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
            return {"status": "ok", "message": "pong"}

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

                    return {
                        "status": "ok" if getattr(res, "success", True) else "error",
                        "result_text": result_text,
                        "debug_steps": debug_steps,
                        "error": getattr(res, "error", None),
                    }
                except Exception as mem_err:
                    logger.error(f"[IPC-Memory] In-memory execution error: {mem_err}, falling back to subprocess")

            # 2. Fallback: Subprocess runner
            return self._run_text_subprocess(user_text, verbosity)

        elif action == "get_status":
            if self._orchestrator is None:
                return {
                    "status": "error",
                    "mode": "unavailable",
                    "error": self._orchestrator_error or "Orchestrator not initialised",
                }
            mode = self._orchestrator.game_detector.check_mode()
            summary = self._orchestrator.telemetry.get_summary()
            return {
                "status": "ok",
                "mode": mode.value,
                "telemetry": summary,
            }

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
            from koko.providers.tts_provider import EdgeTTSProvider
            provider = EdgeTTSProvider(voice=voice)
            audio_bytes = provider.synthesize(text)
            if not audio_bytes:
                return {"status": "error", "error": "TTS synthesis returned empty audio"}
            audio_b64 = base64.b64encode(audio_bytes).decode("utf-8")
            return {"status": "ok", "audio_base64": audio_b64, "voice": voice}
        except Exception as e:
            logger.error(f"[IPC TTS] Synthesis error: {e}")
            return {"status": "error", "error": str(e)}


    def _transcribe_audio(self, payload: dict) -> dict:
        audio_b64 = payload.get("audio_base64") or payload.get("audio")
        if not audio_b64:
            return {"status": "error", "error": "No audio_base64 provided"}

        try:
            audio_bytes = base64.b64decode(audio_b64)
            recognizer = sr.Recognizer()
            with sr.AudioFile(io.BytesIO(audio_bytes)) as source:
                audio_data = recognizer.record(source)

            # Recognize speech using Google Free STT Web API in Spanish
            text = recognizer.recognize_google(audio_data, language="es-ES")
            logger.info(f"[IPC STT] Recognized text: '{text}'")
            return {"status": "ok", "text": text}
        except sr.UnknownValueError:
            logger.warning("[IPC STT] Could not understand audio")
            return {"status": "ok", "text": "", "warning": "Audio not clear"}
        except sr.RequestError as e:
            logger.error(f"[IPC STT] Speech API request error: {e}")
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
