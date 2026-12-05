"""
ElevenLabs TTS (BYOK).

Uses the REST API: POST /v1/text-to-speech/{voice_id}[/stream] with the
`xi-api-key` header. Returns MP3 (same format as Edge TTS, so the AudioPlayer
and the UI play it without changes).
"""
from __future__ import annotations

import logging
import re
from typing import Iterator, Optional

import requests

from koko.providers.base import BaseTTSProvider

logger = logging.getLogger(__name__)

API_BASE = "https://api.elevenlabs.io/v1"
DEFAULT_MODEL = "eleven_flash_v2_5"  # low latency, multilingual
# Default ElevenLabs voices that work via the API on the free plan
# (verified 2026-12: Rachel and Aria return 402 paid_plan_required).
PREMADE_VOICES = {
    "George": "JBFqnCBsd6RMkjVDRZzb",
    "Adam": "pNInz6obpgDQGcFmaJgB",
    "Brian": "nPczCjzI2devNBz1zQrb",
    "Sarah": "EXAVITQu4vr4xnSDxMaL",
    "Laura": "FGY2WhTYpPnrIDTdsKH5",
}
DEFAULT_VOICE = PREMADE_VOICES["George"]
OUTPUT_FORMAT = "mp3_44100_128"


class ElevenLabsError(RuntimeError):
    pass


class ElevenLabsTTSProvider(BaseTTSProvider):
    def __init__(
        self,
        api_key: str,
        voice_id: str = DEFAULT_VOICE,
        model_id: str = DEFAULT_MODEL,
        stability: float = 0.5,
        similarity_boost: float = 0.75,
        timeout: float = 20.0,
    ):
        if not api_key:
            raise ValueError("ElevenLabs requires an API key")
        self.api_key = api_key
        self.voice_id = voice_id or DEFAULT_VOICE
        self.model_id = model_id or DEFAULT_MODEL
        self.stability = stability
        self.similarity_boost = similarity_boost
        self.timeout = timeout
        self._session = requests.Session()

    # Compatible with the profiles code (orchestrator calls set_voice)
    def set_voice(self, voice_id: str) -> None:
        if voice_id and not voice_id.endswith("Neural"):  # ignore Edge voices
            self.voice_id = voice_id

    def _body(self, text: str) -> dict:
        return {
            "text": text,
            "model_id": self.model_id,
            "voice_settings": {"stability": self.stability, "similarity_boost": self.similarity_boost},
        }

    def _post(self, text: str, stream: bool) -> requests.Response:
        url = f"{API_BASE}/text-to-speech/{self.voice_id}{'/stream' if stream else ''}"
        resp = self._session.post(
            url,
            params={"output_format": OUTPUT_FORMAT},
            headers={"xi-api-key": self.api_key, "Accept": "audio/mpeg"},
            json=self._body(text),
            timeout=self.timeout,
            stream=stream,
        )
        if resp.status_code != 200:
            raise ElevenLabsError(explain_error(resp))
        return resp

    def synthesize(self, text: str, voice: Optional[str] = None) -> bytes:
        if not text or not text.strip():
            return b""
        return self._post(text, stream=False).content

    def synthesize_stream(self, text: str, voice: Optional[str] = None) -> Iterator[bytes]:
        """Yields one MP3 per sentence (playback starts after the first one)."""
        parts = [s.strip() for s in re.split(r"(?<=[.!?;])\s+", text or "") if s.strip()]
        for sentence in parts or [text]:
            audio = self.synthesize(sentence)
            if audio:
                yield audio

    def test(self) -> dict:
        """
        Tests with a minimal real synthesis. We don't use /voices or /user because
        restricted keys (text_to_speech permission only) don't have access to them.
        """
        try:
            audio = self.synthesize("Hola.")
            return {"success": bool(audio), "message": "Conectado: la voz funciona." if audio else "ElevenLabs no devolvió audio."}
        except ElevenLabsError as e:
            return {"success": False, "message": str(e)}
        except requests.RequestException as e:
            return {"success": False, "message": f"Sin conexión con ElevenLabs: {e}"}


def explain_error(resp: "requests.Response") -> str:
    """Turns ElevenLabs errors into a clear message."""
    try:
        d = resp.json().get("detail", {})
        code = d.get("code") or d.get("status") or ""
        msg = d.get("message") or ""
    except Exception:
        code, msg = "", resp.reason or ""
    if resp.status_code == 401 and code in ("missing_permissions", "unauthorized") and "permission" in msg:
        return f"Tu API key no tiene el permiso necesario ({msg}). Activa 'Text to Speech' en la key."
    if resp.status_code == 401:
        return "API key no válida."
    if code == "paid_plan_required" or resp.status_code == 402:
        return "Esa voz requiere un plan de pago de ElevenLabs. Elige una voz predeterminada (George, Adam, Brian, Sarah o Laura)."
    if code in ("quota_exceeded",) or resp.status_code == 429:
        return "Has agotado los créditos o el límite de ElevenLabs."
    if resp.status_code == 404:
        return "No encuentro esa voz (voice ID)."
    return f"ElevenLabs respondió {resp.status_code}: {msg or code}"[:200]
