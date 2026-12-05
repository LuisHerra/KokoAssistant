"""
koko.security.voice_auth
========================
Voice-based confirmation stub for KokoAssistant.

In solo-user mode (voice_auth_enabled = False in config), all calls
auto-approve so nothing blocks the assistant.

When enabled, the assistant asks aloud, records the user's reply, and
checks for a "yes/no" response. A speaker-verification profile can be
enrolled at ~/.koko/speaker_profile.npy to add a second factor (requires
the `resemblyzer` package).
"""

import logging
import os
from pathlib import Path
from typing import Optional
from koko.providers.models import models

logger = logging.getLogger(__name__)

KOKO_DIR = Path.home() / ".koko"
SPEAKER_PROFILE_PATH = KOKO_DIR / "speaker_profile.npy"

# Positive / negative response keywords (multilingual)
_YES_WORDS = {"sí", "si", "yes", "oui", "ja", "confirm", "confirmo", "dale", "adelante", "ok", "okay"}
_NO_WORDS  = {"no", "nope", "non", "nein", "cancel", "cancela", "abort", "para", "stop"}


def _transcribe_short(wav_bytes: bytes, model_name: str = "medium") -> str:
    """
    Quick transcription of a short audio clip (yes/no response).
    Uses Groq Whisper if available, otherwise tries local faster-whisper.
    Returns empty string on failure.
    """
    groq_key = os.getenv("GROQ_API_KEY", "")
    if groq_key.startswith("gsk_"):
        try:
            import io
            from groq import Groq
            client = Groq(api_key=groq_key)
            transcription = client.audio.transcriptions.create(
                file=("response.wav", io.BytesIO(wav_bytes)),
                model=models().groq_stt,
                language=None,  # auto-detect
            )
            return transcription.text.strip().lower()
        except Exception as e:
            logger.warning(f"Groq transcription in voice_auth failed: {e}")

    # Fallback: local faster-whisper (configurable model, default 'medium')
    try:
        import io, tempfile
        from faster_whisper import WhisperModel
        model = WhisperModel(model_name, device="cpu", compute_type="int8")
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp.write(wav_bytes)
        tmp.close()
        segments, _ = model.transcribe(tmp.name, beam_size=1, language=None)
        os.unlink(tmp.name)
        return " ".join(seg.text for seg in segments).strip().lower()
    except Exception as e:
        logger.warning(f"Local whisper transcription in voice_auth failed: {e}")

    return ""


def _check_speaker_similarity(wav_bytes: bytes, threshold: float = 0.75) -> bool:
    """
    Optional speaker verification using resemblyzer.
    Returns True if no profile exists (skip verification) or similarity >= threshold.
    """
    if not SPEAKER_PROFILE_PATH.exists():
        logger.debug("No speaker profile found — skipping speaker verification.")
        return True

    try:
        import numpy as np
        from resemblyzer import VoiceEncoder, preprocess_wav
        import io
        import soundfile as sf

        profile = np.load(str(SPEAKER_PROFILE_PATH))
        audio, sr = sf.read(io.BytesIO(wav_bytes))
        encoder = VoiceEncoder()
        wav_proc = preprocess_wav(audio, source_sr=sr)
        embed = encoder.embed_utterance(wav_proc)
        similarity = float(np.dot(profile, embed) / (np.linalg.norm(profile) * np.linalg.norm(embed)))
        logger.info(f"Speaker similarity: {similarity:.3f} (threshold: {threshold})")
        return similarity >= threshold
    except ImportError:
        logger.debug("resemblyzer not installed — skipping speaker verification.")
        return True
    except Exception as e:
        logger.warning(f"Speaker verification failed: {e}")
        return True  # Fail-open so we don't block the user


def enroll_speaker(wav_bytes: bytes) -> bool:
    """
    Enroll the user's voice profile from a WAV recording.
    Saves an embedding to ~/.koko/speaker_profile.npy.
    Returns True on success.
    """
    try:
        import numpy as np
        import io
        import soundfile as sf
        from resemblyzer import VoiceEncoder, preprocess_wav

        audio, sr = sf.read(io.BytesIO(wav_bytes))
        encoder = VoiceEncoder()
        wav_proc = preprocess_wav(audio, source_sr=sr)
        embed = encoder.embed_utterance(wav_proc)
        KOKO_DIR.mkdir(parents=True, exist_ok=True)
        np.save(str(SPEAKER_PROFILE_PATH), embed)
        logger.info(f"Speaker profile enrolled → {SPEAKER_PROFILE_PATH}")
        return True
    except ImportError:
        logger.warning("resemblyzer not installed — enrollment skipped.")
        return False
    except Exception as e:
        logger.error(f"Enrollment failed: {e}")
        return False


def request_voice_confirmation(
    action_label: str,
    speak_fn=None,
    listen_fn=None,
    auto_approve: bool = True,
) -> bool:
    """
    Ask the user to confirm an action verbally.

    Parameters
    ----------
    action_label : str
        Human-readable description of the action, e.g. "eliminar el archivo X".
    speak_fn : callable, optional
        Function that accepts a string and plays TTS. If None, logs instead.
    listen_fn : callable, optional
        Function that returns WAV bytes of a short recording (~3s).
        If None and auto_approve is True, returns True directly.
    auto_approve : bool
        If True (solo-user mode), skip listening and approve automatically.

    Returns
    -------
    bool
        True if confirmed, False if denied.
    """
    if auto_approve:
        logger.info(f"Voice confirmation auto-approved (solo mode): '{action_label}'")
        return True

    prompt = f"¿Confirmas que quieres {action_label}? Di sí o no."
    logger.info(f"Voice confirmation requested: {prompt}")

    if speak_fn:
        speak_fn(prompt)

    if listen_fn is None:
        # No listen function: fail-safe deny when voice_auth is enabled but no listener
        logger.warning("Voice auth enabled but no listen_fn provided — denying by default.")
        return False

    try:
        wav_bytes = listen_fn()
        if not wav_bytes:
            return False

        # Optional speaker check
        if not _check_speaker_similarity(wav_bytes):
            logger.warning("Speaker verification failed — action denied.")
            if speak_fn:
                speak_fn("No pude verificar tu voz. Acción cancelada.")
            return False

        # Transcribe and parse intent
        text = _transcribe_short(wav_bytes)
        logger.info(f"Voice confirmation response: '{text}'")

        words = set(text.lower().split())
        if words & _YES_WORDS:
            if speak_fn:
                speak_fn("Confirmado.")
            return True
        if words & _NO_WORDS:
            if speak_fn:
                speak_fn("Acción cancelada.")
            return False

        # Ambiguous — deny for safety
        if speak_fn:
            speak_fn("No entendí tu respuesta. Acción cancelada por seguridad.")
        return False

    except Exception as e:
        logger.error(f"Voice confirmation failed: {e}")
        return False
