import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Callable, Deque, List, Optional, Tuple
import collections

logger = logging.getLogger(__name__)

DEFAULT_WAKEWORDS = [
    "koko", "oye koko", "hey koko", "hola koko", "ok koko",
    "coco", "oye coco", "hey coco", "hola coco", "ok coco",
    "asistente", "oye asistente", "alexa"
]
WAKEWORD_CONFIG_PATH = Path.home() / ".koko" / "wakeword.json"


class WakeWordListener:
    """
    Background listener for wake-word detection using openWakeWord or custom keyword matching.
    Designed for minimum CPU/GPU standby consumption in Gaming / Low-power mode.
    Features:
    - 2-Stage Gating: Instant RMS energy threshold check (< 0.01ms, 0% CPU) before running models.
    - Custom user-defined wakewords ("koko", "oye koko", "hey koko", etc.).
    - Automatic process priority adjustment (BELOW_NORMAL in Windows).
    """

    def __init__(
        self,
        model_name: str = "alexa",
        custom_wakewords: Optional[List[str]] = None,
        threshold: float = 0.5,
        energy_threshold: float = 25.0,
        sample_rate: int = 16000,
        chunk_size: int = 1280,
        on_wakeword: Optional[Callable[[str, float], None]] = None,
    ):
        self.model_name = model_name
        self.custom_wakewords = [w.lower().strip() for w in (custom_wakewords or self._load_custom_wakewords())]
        self.threshold = threshold
        self.energy_threshold = energy_threshold
        self.sample_rate = sample_rate
        self.chunk_size = chunk_size
        self.on_wakeword = on_wakeword
        self.is_running = False
        self._oww_model = None


    @staticmethod
    def _load_custom_wakewords() -> List[str]:
        try:
            if WAKEWORD_CONFIG_PATH.exists():
                with open(WAKEWORD_CONFIG_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    loaded = data.get("wakewords", DEFAULT_WAKEWORDS)
                    # Merge with default phonetic aliases
                    merged = list(dict.fromkeys(loaded + DEFAULT_WAKEWORDS))
                    return merged
        except Exception:
            pass
        return DEFAULT_WAKEWORDS

    @staticmethod
    def save_custom_wakewords(wakewords: List[str]):
        try:
            WAKEWORD_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            with open(WAKEWORD_CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump({"wakewords": [w.lower().strip() for w in wakewords]}, f, indent=2)
        except Exception as e:
            logger.warning(f"Failed to save wakewords: {e}")

    def add_custom_wakeword(self, phrase: str):
        phrase = phrase.lower().strip()
        if phrase and phrase not in self.custom_wakewords:
            self.custom_wakewords.append(phrase)
            self.save_custom_wakewords(self.custom_wakewords)

    def set_custom_wakewords(self, phrases: List[str]):
        self.custom_wakewords = [p.lower().strip() for p in phrases if p.strip()]
        self.save_custom_wakewords(self.custom_wakewords)

    def matches_text(self, text: str) -> Optional[Tuple[str, str]]:
        """
        Checks if the transcribed text begins with or contains any of the custom wakewords.
        Returns (wakeword, remainder_of_command) if matched, else None.
        """
        if not text:
            return None
        import re
        text_stripped = text.strip()
        text_lower = text_stripped.lower()

        sorted_ww = sorted(self.custom_wakewords, key=len, reverse=True)
        for w in sorted_ww:
            # Pattern matching with word boundary and optional trailing punctuation
            pattern = rf"^{re.escape(w)}(?:[\s,:\.!?]+(.*)|$)"
            m = re.match(pattern, text_lower)
            if m:
                remainder = m.group(1) if m.group(1) is not None else ""
                # Map to original text to preserve exact case and characters (like %)
                if remainder:
                    # Slice remainder from original text
                    orig_remainder = text_stripped[-len(remainder):].strip()
                    return (w, orig_remainder)
                return (w, "")

        for w in sorted_ww:
            m = re.search(rf"\b{re.escape(w)}\b(?:[\s,:\.!?]+(.*)|$)", text_stripped, flags=re.I)
            if m:
                remainder = m.group(1) if m.group(1) is not None else ""
                return (w, remainder.strip())

        return None

    def get_wakeword_prompt(self) -> str:
        """
        Returns a balanced, bilingual Whisper-compatible initial_prompt.
        Prevents Whisper from forcibly distorting natural English phrases (e.g. 'What's up')
        into Spanish soundalikes or app names ('WhatsApp, YouTube').
        """
        return "Koko Assistant, What's up, Hello, Oye Koko, Hey Koko, Asistente, Jarvis"

    def set_low_priority(self):
        """
        Sets process/thread priority to BELOW_NORMAL to avoid competing with games or heavy workloads.
        """
        try:
            import psutil
            p = psutil.Process()
            if sys.platform == "win32":
                p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
            else:
                p.nice(10)
            logger.debug("WakeWord listener priority set to BELOW_NORMAL.")
        except Exception as e:
            logger.warning(f"Could not set thread priority: {e}")

    def load_model(self):
        """
        Lazy-loads the openWakeWord model.
        """
        if self._oww_model is not None:
            return

        try:
            import openwakeword
            from openwakeword.model import Model

            # Download default models if needed
            openwakeword.utils.download_models()
            self._oww_model = Model(wakeword_models=[self.model_name], inference_framework="onnx")
            logger.info(f"Loaded openWakeWord model '{self.model_name}'.")
        except Exception as e:
            logger.debug(f"openWakeWord model loading skipped/unavailable ({e}). Using acoustic gating.")

    def _calculate_rms(self, pcm_data: bytes) -> float:
        try:
            import numpy as np
            samples = np.frombuffer(pcm_data, dtype=np.int16).astype(np.float32)
            if len(samples) == 0:
                return 0.0
            return float(np.sqrt(np.mean(samples**2)))
        except Exception:
            return 0.0

    def process_audio_chunk(self, pcm_data: bytes) -> Optional[Tuple[str, float]]:
        """
        Processes a raw PCM audio chunk (16-bit, 16kHz, mono).
        Stage 1: RMS Energy pre-filter (zero CPU consumption when silent).
        Stage 2: Model prediction (if openWakeWord available).
        """
        rms = self._calculate_rms(pcm_data)
        if rms < self.energy_threshold:
            return None

        # If openWakeWord model is available, use it
        if self._oww_model is not None:
            import numpy as np
            audio_int16 = np.frombuffer(pcm_data, dtype=np.int16)
            prediction = self._oww_model.predict(audio_int16)
            for model, score in prediction.items():
                if score >= self.threshold:
                    logger.info(f"WakeWord detected! Model: {model}, Score: {score:.3f}")
                    if self.on_wakeword:
                        self.on_wakeword(model, score)
                    return (model, float(score))

        return None

    def reset(self):
        """Resets the model state."""
        if self._oww_model:
            self._oww_model.reset()
