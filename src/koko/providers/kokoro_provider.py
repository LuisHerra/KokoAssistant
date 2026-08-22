"""
koko.providers.kokoro_provider
==============================
TTS provider backed by kokoro-onnx — fully offline, high quality.

Voice IDs used
--------------
  af_heart   — warm female English (default)
  af_bella   — clear female English
  am_fenrir  — deep male English ("Jarvis" style)  ← DEFAULT for KokoAssistant
  af_nicole  — soft female English
  es_*       — Spanish voices (if model supports them)

The model file (kokoro-v1.0.onnx) and voices.bin are downloaded automatically
by kokoro-onnx on first call and cached in ~/.cache/kokoro-onnx/.

Fallback chain
--------------
KokoroTTSProvider → (if kokoro fails) → pyttsx3 → silence

Language routing
----------------
ES/FR/DE/PT text → am_fenrir (English Kokoro, no multilingual model yet)
EN text          → am_fenrir
Any              → pyttsx3 offline if kokoro model not yet downloaded

Public API
----------
KokoroTTSProvider.synthesize(text) -> bytes (WAV PCM 24kHz)
"""

import io
import logging
import os
import wave
from pathlib import Path
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)

# Default voice — deep male, closest to Iron Man's JARVIS
DEFAULT_VOICE = "am_fenrir"
# Speed multiplier: 1.0 = normal, 0.9 = slightly slower (more deliberate)
DEFAULT_SPEED = 0.95

KOKORO_CACHE = Path.home() / ".cache" / "kokoro-onnx"
MODEL_PATH   = KOKORO_CACHE / "kokoro-v1.0.onnx"
VOICES_PATH  = KOKORO_CACHE / "voices-v1.0.bin"

MODEL_URL  = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx"
VOICES_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"


def _numpy_to_wav_bytes(audio: np.ndarray, sample_rate: int = 24000) -> bytes:
    """Convert float32 numpy array to 16-bit mono WAV bytes."""
    audio_int16 = (audio * 32767).clip(-32768, 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(audio_int16.tobytes())
    return buf.getvalue()


def _download_if_missing(url: str, dest: Path) -> bool:
    """Download a model file if not already cached. Returns True on success."""
    if dest.exists() and dest.stat().st_size > 1_000:
        return True
    try:
        import urllib.request
        dest.parent.mkdir(parents=True, exist_ok=True)
        logger.info(f"Downloading {dest.name} from {url} ...")
        urllib.request.urlretrieve(url, dest)
        logger.info(f"Downloaded {dest.name} ({dest.stat().st_size:,} bytes)")
        return True
    except Exception as e:
        logger.error(f"Failed to download {dest.name}: {e}")
        return False


class KokoroTTSProvider:
    """
    Offline neural TTS using kokoro-onnx.
    Voice: am_fenrir — deep male English, closest to JARVIS.

    Model files auto-downloaded to ~/.cache/kokoro-onnx/ on first use.
    Falls back to pyttsx3 if model unavailable.
    """

    def __init__(self, voice: str = DEFAULT_VOICE, speed: float = DEFAULT_SPEED):
        self.voice = voice
        self.speed = speed
        self._kokoro = None
        self._init_attempted = False

    def _ensure_kokoro(self) -> bool:
        """Lazy-load Kokoro. Auto-downloads model files if missing. Returns True if ready."""
        if self._kokoro is not None:
            return True
        if self._init_attempted:
            return False

        self._init_attempted = True
        try:
            # Ensure model files exist
            if not _download_if_missing(MODEL_URL, MODEL_PATH):
                logger.error("Kokoro model not available — will use pyttsx3.")
                return False
            if not _download_if_missing(VOICES_URL, VOICES_PATH):
                logger.error("Kokoro voices not available — will use pyttsx3.")
                return False

            from kokoro_onnx import Kokoro
            self._kokoro = Kokoro(str(MODEL_PATH), str(VOICES_PATH))
            logger.info(f"KokoroTTSProvider ready: voice='{self.voice}', speed={self.speed}")
            return True
        except Exception as e:
            logger.error(f"KokoroTTSProvider init failed: {e}")
            return False

    def synthesize_stream(self, text: str):
        """
        Yields WAV audio bytes chunk by chunk (sentence by sentence)
        for instant voice playback (< 300ms latency to first sentence).
        """
        if not text or not text.strip():
            return

        import re
        # Split by sentence boundaries (. ! ? ; or newline)
        sentences = [s.strip() for s in re.split(r'(?<=[.!?;\n])\s+', text) if s.strip()]
        if not sentences:
            sentences = [text.strip()]

        for sentence in sentences:
            wav_bytes = self.synthesize(sentence)
            if wav_bytes:
                yield wav_bytes

    def synthesize(self, text: str) -> bytes:
        """
        Synthesize text to WAV bytes with language-aware voice selection.
        Spanish  → em_alex (Spanish male, native accent)
        English  → am_fenrir (English deep male, native JARVIS)
        Falls back to pyttsx3 on any failure.
        """
        if not text or not text.strip():
            return b""

        from koko.utils.lang_detect import detect_language
        detected_lang = detect_language(text)

        if detected_lang == "es":
            chosen_voice = "em_alex"
            kokoro_lang = "es"
        else:
            chosen_voice = self.voice or "bm_george"
            kokoro_lang = "en-us"

        if self._ensure_kokoro():
            try:
                samples, sample_rate = self._kokoro.create(
                    text,
                    voice=chosen_voice,
                    speed=self.speed,
                    lang=kokoro_lang,
                )
                return _numpy_to_wav_bytes(samples, sample_rate)
            except Exception as e:
                logger.warning(f"Kokoro synthesis failed for voice='{chosen_voice}' lang='{kokoro_lang}': {e} — falling back to pyttsx3")

        return self._pyttsx3_fallback(text)

    @staticmethod
    def _pyttsx3_fallback(text: str) -> bytes:
        try:
            import pyttsx3
            import tempfile
            import os
            engine = pyttsx3.init()
            engine.setProperty("rate", 175)
            # Set a slightly deeper voice if available
            voices = engine.getProperty("voices")
            male_voices = [v for v in voices if "male" in v.name.lower() or "david" in v.name.lower()]
            if male_voices:
                engine.setProperty("voice", male_voices[0].id)
            tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
            tmp.close()
            engine.save_to_file(text, tmp.name)
            engine.runAndWait()
            with open(tmp.name, "rb") as f:
                data = f.read()
            os.unlink(tmp.name)
            logger.info("KokoroTTSProvider: pyttsx3 fallback used.")
            return data
        except Exception as e:
            logger.error(f"pyttsx3 fallback also failed: {e}")
            return b""
