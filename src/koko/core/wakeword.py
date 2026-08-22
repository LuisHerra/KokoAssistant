import logging
import sys
import time
from typing import Callable, Optional

logger = logging.getLogger(__name__)

class WakeWordListener:
    """
    Background listener for wake-word detection using openWakeWord or Porcupine.
    Designed for minimum CPU/GPU standby consumption.
    """

    def __init__(
        self,
        model_name: str = "alexa",
        threshold: float = 0.5,
        sample_rate: int = 16000,
        chunk_size: int = 1280,
        on_wakeword: Optional[Callable[[str, float], None]] = None
    ):
        self.model_name = model_name
        self.threshold = threshold
        self.sample_rate = sample_rate
        self.chunk_size = chunk_size
        self.on_wakeword = on_wakeword
        self.is_running = False
        self._oww_model = None

    def _set_low_priority(self):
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
            logger.error(f"Failed to load openWakeWord model: {e}")
            raise

    def process_audio_chunk(self, pcm_data: bytes) -> Optional[tuple[str, float]]:
        """
        Processes a raw PCM audio chunk (16-bit, 16kHz, mono).
        Returns (model_name, score) if threshold is met, else None.
        """
        if self._oww_model is None:
            self.load_model()

        import numpy as np
        audio_int16 = np.frombuffer(pcm_data, dtype=np.int16)
        
        # Predict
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
