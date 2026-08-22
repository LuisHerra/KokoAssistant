import logging
import os
from typing import Optional

from koko.nlu.intent_parser import IntentParser
from koko.nlu.schemas import ParsedIntent
from koko.providers.base import BaseNLUProvider, BaseSTTProvider, BaseTTSProvider

logger = logging.getLogger(__name__)

class LocalNLUProvider(BaseNLUProvider):
    """
    Local/Hybrid NLU Provider using fast heuristic pattern matching engine
    with Gemini/Groq BYOK fallback for general conversation.
    """

    def __init__(self, groq_api_key: Optional[str] = None, gemini_api_key: Optional[str] = None):
        g_key = groq_api_key or os.getenv("GROQ_API_KEY")
        gem_key = gemini_api_key or os.getenv("GEMINI_API_KEY")
        self._parser = IntentParser(groq_api_key=g_key, gemini_api_key=gem_key)

    def parse_intent(self, text: str) -> ParsedIntent:
        return self._parser.parse(text)

    def parse_intent_list(self, text: str) -> list[ParsedIntent]:
        return self._parser.parse_intent_list(text)


class LocalSTTProvider(BaseSTTProvider):
    """
    Local STT Provider using faster-whisper with selectable model weights
    ('tiny', 'base', 'small', 'medium', 'large-v3-turbo', 'large-v3').
    Falls back to Groq Whisper API if local model is unavailable.
    """

    def __init__(
        self,
        model_name: str = "medium",
        device: str = "auto",
        compute_type: str = "auto",
        groq_api_key: Optional[str] = None
    ):
        self.model_name = model_name
        self.device = device
        self.compute_type = compute_type
        self.groq_api_key = groq_api_key or os.getenv("GROQ_API_KEY")
        self._whisper_model = None
        self._fallback_provider = None

        if self.groq_api_key and self.groq_api_key.startswith("gsk_"):
            try:
                from koko.providers.groq_provider import GroqSTTProvider
                self._fallback_provider = GroqSTTProvider(api_key=self.groq_api_key, model=model_name)
            except Exception as e:
                logger.debug(f"Failed to init Groq fallback STT: {e}")

    def set_model(self, model_name: str):
        """Allows switching the active model dynamically."""
        if self.model_name != model_name:
            logger.info(f"Switching Local STT Whisper model from '{self.model_name}' to '{model_name}'")
            self.model_name = model_name
            self._whisper_model = None  # Reload lazily on next transcribe call
            if self._fallback_provider and hasattr(self._fallback_provider, "set_model"):
                self._fallback_provider.set_model(model_name)

    def _get_whisper_model(self):
        if self._whisper_model is None:
            try:
                from faster_whisper import WhisperModel
                dev = "cuda" if self.device == "auto" else self.device
                comp = "int8" if self.compute_type == "auto" else self.compute_type
                logger.info(f"Loading faster-whisper model '{self.model_name}' (device={dev}, compute_type={comp})...")
                self._whisper_model = WhisperModel(self.model_name, device=dev, compute_type=comp)
            except Exception as e:
                logger.warning(f"Could not load faster-whisper model '{self.model_name}' ({e}). Trying CPU fallback...")
                try:
                    from faster_whisper import WhisperModel
                    self._whisper_model = WhisperModel(self.model_name, device="cpu", compute_type="int8")
                except Exception as ex:
                    logger.error(f"Failed to load faster-whisper model '{self.model_name}': {ex}")
                    self._whisper_model = False  # Mark as failed to avoid repeating load attempts
        return self._whisper_model if self._whisper_model is not False else None

    def transcribe(self, pcm_data: bytes) -> str:
        if not pcm_data:
            return ""

        model = self._get_whisper_model()
        if model:
            import tempfile
            try:
                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                    tmp.write(pcm_data)
                    tmp_path = tmp.name

                segments, _ = model.transcribe(tmp_path, beam_size=5, language="es")
                os.unlink(tmp_path)
                result_text = " ".join(seg.text for seg in segments).strip()
                logger.info(f"Local Whisper ({self.model_name}) Transcribed: '{result_text}'")
                return result_text
            except Exception as e:
                logger.error(f"Error during local whisper transcription: {e}")

        if self._fallback_provider:
            return self._fallback_provider.transcribe(pcm_data)

        return ""


class LocalTTSProvider(BaseTTSProvider):
    """
    Local TTS Provider using Piper / Kokoro.
    """

    def synthesize(self, text: str) -> bytes:
        return b"AUDIO_DATA"
