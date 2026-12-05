"""
TTS engine selector with fallback.

Order: ElevenLabs (if the plugin is enabled and configured) → Edge TTS (which
itself falls back to pyttsx3 when offline). If ElevenLabs fails, that request
uses Edge and ElevenLabs is paused for `COOLDOWN_S` so we don't retry it on every sentence.
"""
from __future__ import annotations

import logging
import time
from typing import Iterator, Optional

from koko.providers.base import BaseTTSProvider
from koko.providers.tts_provider import EdgeTTSProvider

logger = logging.getLogger(__name__)

COOLDOWN_S = 60.0


class TTSRouter(BaseTTSProvider):
    def __init__(self, extension_manager=None, edge_voice: str = "es-ES-AlvaroNeural"):
        self.extension_manager = extension_manager
        self.edge = EdgeTTSProvider(voice=edge_voice)
        self._eleven_down_until = 0.0
        self.last_engine = "edge"

    # Compatible with profiles: Edge voices go to Edge, the rest to ElevenLabs
    def set_voice(self, voice_id: str) -> None:
        if voice_id and voice_id.endswith("Neural"):
            self.edge.default_voice = voice_id

    @property
    def default_voice(self) -> str:
        return self.edge.default_voice

    def _eleven(self):
        if time.time() < self._eleven_down_until or self.extension_manager is None:
            return None
        ext = self.extension_manager.get_extension("elevenlabs_tts")
        if ext and ext.enabled and ext.is_configured():
            try:
                return ext.build_provider()
            except Exception as e:
                logger.warning(f"[TTS] ElevenLabs not available: {e}")
        return None

    def _mark_down(self, err: Exception) -> None:
        self._eleven_down_until = time.time() + COOLDOWN_S
        logger.warning(f"[TTS] ElevenLabs failed ({err}); using Edge TTS for {int(COOLDOWN_S)} s.")

    def synthesize(self, text: str, voice: Optional[str] = None) -> bytes:
        el = self._eleven()
        if el is not None:
            try:
                audio = el.synthesize(text)
                if audio:
                    self.last_engine = "elevenlabs"
                    return audio
            except Exception as e:
                self._mark_down(e)
        self.last_engine = "edge"
        return self.edge.synthesize(text, voice=voice if voice and voice.endswith("Neural") else None)

    def synthesize_stream(self, text: str, voice: Optional[str] = None) -> Iterator[bytes]:
        el = self._eleven()
        if el is not None:
            try:
                first = True
                for chunk in el.synthesize_stream(text):
                    first = False
                    self.last_engine = "elevenlabs"
                    yield chunk
                if not first:
                    return
            except Exception as e:
                self._mark_down(e)
                if not first:
                    return  # part was already spoken: don't repeat it
        self.last_engine = "edge"
        yield from self.edge.synthesize_stream(text, voice=voice)
