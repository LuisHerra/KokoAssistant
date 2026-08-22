import asyncio
import logging
from typing import Optional

try:
    import edge_tts
except ImportError:
    edge_tts = None

from koko.providers.base import BaseTTSProvider
from koko.utils.lang_detect import detect_language

logger = logging.getLogger(__name__)

VOICE_MAP_MALE = {
    "es": "es-ES-AlvaroNeural",
    "en": "en-GB-RyanNeural",
    "fr": "fr-FR-HenriNeural",
    "de": "de-DE-ConradNeural",
    "pt": "pt-PT-DuarteNeural",
    "it": "it-IT-DiegoNeural",
    "ja": "ja-JP-KeitaNeural",
}

VOICE_MAP_FEMALE = {
    "es": "es-ES-ElviraNeural",
    "en": "en-US-JennyNeural",
    "fr": "fr-FR-DeniseNeural",
    "de": "de-DE-KatjaNeural",
    "pt": "pt-PT-RaquelNeural",
    "it": "it-IT-ElsaNeural",
    "ja": "ja-JP-NanamiNeural",
}

FEMALE_VOICES = {
    "es-ES-ElviraNeural",
    "es-MX-DaliaNeural",
    "es-AR-ElenaNeural",
    "en-US-JennyNeural",
    "en-US-EmmaNeural",
    "en-US-AvaNeural",
    "es-ES-XimenaNeural",
}


def adapt_voice_to_language(selected_voice: Optional[str], text: str) -> str:
    """
    Dynamically adapts the TTS voice to match the dominant language of the response text,
    avoiding unnatural cross-language phoneme synthesis (e.g. Spanish voice speaking English
    or monolingual English voice speaking Spanish). Multilingual neural voices (like Brian)
    are preserved as they naturally speak both languages.
    """
    if not text or not text.strip():
        return selected_voice or "es-ES-AlvaroNeural"

    text_lang = detect_language(text)

    if not selected_voice or selected_voice == "default":
        return VOICE_MAP_MALE.get(text_lang, "es-ES-AlvaroNeural")

    # If it's a true multilingual voice, it natively supports multiple languages
    if "Multilingual" in selected_voice:
        return selected_voice

    is_female = selected_voice in FEMALE_VOICES or "Female" in selected_voice
    voice_lang = selected_voice[:2].lower()

    # If the response language matches the voice language, keep user's exact chosen voice!
    if voice_lang == text_lang:
        return selected_voice

    # Cross-language mismatch: adapt to avoid unnatural robotic pronunciation
    if text_lang == "en":
        adapted = "en-US-JennyNeural" if is_female else "en-GB-RyanNeural"
        logger.info(f"[TTS Adaptive] Response is English. Adapted voice from '{selected_voice}' to '{adapted}'.")
        return adapted
    elif text_lang == "es":
        adapted = "es-ES-ElviraNeural" if is_female else "es-ES-AlvaroNeural"
        logger.info(f"[TTS Adaptive] Response is Spanish. Adapted voice from '{selected_voice}' to '{adapted}'.")
        return adapted
    else:
        v_map = VOICE_MAP_FEMALE if is_female else VOICE_MAP_MALE
        return v_map.get(text_lang, selected_voice)


class EdgeTTSProvider(BaseTTSProvider):
    """
    TTS Provider using Edge-TTS neural voices.
    Selects the voice based on the language detected in the response text.
    Falls back to pyttsx3 (offline) if EdgeTTS is unavailable.
    """

    def __init__(self, voice: str = "es-ES-AlvaroNeural"):
        self.default_voice = voice

    def synthesize_stream(self, text: str, voice: Optional[str] = None):
        """
        Yields neural audio bytes chunk by chunk (sentence by sentence)
        for instant streamed voice playback.
        """
        if not text or not text.strip():
            return

        import re
        # Valid Python fixed-width look-behind: split on !?;\n or dot followed by capital letter
        split_pattern = r'(?:(?<=[!?;\n])\s+|(?<=\.)\s+(?=[A-Z¿¡ÁÉÍÓÚ]))'
        sentences = [s.strip() for s in re.split(split_pattern, text) if s.strip()]
        if not sentences:
            sentences = [text.strip()]

        for sentence in sentences:
            wav_bytes = self.synthesize(sentence, voice=voice)
            if wav_bytes:
                yield wav_bytes

    def _pyttsx3_fallback(self, text: str) -> bytes:
        """
        Offline TTS fallback using pyttsx3. Returns WAV bytes or empty bytes on failure.
        """
        try:
            import pyttsx3
            import tempfile
            import os

            engine = pyttsx3.init()
            engine.setProperty("rate", 175)
            tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
            tmp.close()
            engine.save_to_file(text, tmp.name)
            engine.runAndWait()

            with open(tmp.name, "rb") as f:
                wav_bytes = f.read()
            if os.path.exists(tmp.name):
                os.unlink(tmp.name)
            logger.info("pyttsx3 fallback TTS used successfully.")
            return wav_bytes
        except Exception as e:
            logger.error(f"pyttsx3 fallback also failed: {e}")
            return b""

    async def _async_synthesize(self, text: str, voice: str) -> bytes:
        """
        Internal async method to synthesize audio using edge_tts Communicate stream.
        """
        if edge_tts is None:
            raise RuntimeError("edge_tts module is not installed")
        
        communicate = edge_tts.Communicate(text, voice)
        audio_bytes = b""
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_bytes += chunk["data"]
        return audio_bytes

    def synthesize(self, text: str, voice: Optional[str] = None) -> bytes:
        """
        Synthesizes text into neural audio bytes using EdgeTTS in a clean thread loop.
        Dynamically adapts voice to the text language if needed for natural output.
        Falls back to pyttsx3 if EdgeTTS fails or is unavailable.
        """
        if not text or not text.strip():
            return b""

        if edge_tts is None:
            logger.warning("edge_tts not installed. Falling back to pyttsx3.")
            return self._pyttsx3_fallback(text)

        raw_voice = voice or self.default_voice
        target_voice = adapt_voice_to_language(raw_voice, text)

        logger.info(f"Synthesizing TTS with voice '{target_voice}' for: '{text[:40]}...'")

        import concurrent.futures

        def _run_synth():
            return asyncio.run(self._async_synthesize(text, target_voice))

        try:
            with concurrent.futures.ThreadPoolExecutor() as executor:
                future = executor.submit(_run_synth)
                return future.result(timeout=12.0)
        except Exception as e:
            logger.warning(f"EdgeTTS failed ({e}). Falling back to pyttsx3.")
            return self._pyttsx3_fallback(text)
