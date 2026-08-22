import io
import logging
import sys
import tempfile
import time
import wave
from typing import Optional

from koko.pipeline.continuous_voice import find_pyaudio_microphone_device

logger = logging.getLogger(__name__)

class VoiceRecorder:
    """
    Utility to record audio from physical microphone ('Varios micrófonos') using PyAudio.
    """

    @staticmethod
    def record_audio(duration_seconds: float = 4.0, sample_rate: int = 16000) -> bytes:
        """
        Records audio for duration_seconds from physical microphone and returns WAV bytes.
        """
        try:
            import pyaudio

            p = pyaudio.PyAudio()
            dev_idx, native_sr = find_pyaudio_microphone_device(p)
            logger.info(f"Recording microphone audio (dev: [{dev_idx}], sr: {native_sr}Hz) for {duration_seconds}s...")

            chunk_size = 1024
            stream = p.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=native_sr,
                input=True,
                input_device_index=dev_idx,
                frames_per_buffer=chunk_size
            )

            frames = []
            num_chunks = int((native_sr / chunk_size) * duration_seconds)
            for _ in range(num_chunks):
                data = stream.read(chunk_size, exception_on_overflow=False)
                frames.append(data)

            stream.stop_stream()
            stream.close()
            p.terminate()

            pcm_raw = b"".join(frames)

            # Resample to 16000 if native_sr != 16000
            if native_sr != sample_rate:
                import numpy as np
                samples = np.frombuffer(pcm_raw, dtype=np.int16)
                num_target = int(len(samples) * sample_rate / native_sr)
                resampled = np.interp(
                    np.linspace(0, len(samples), num_target, endpoint=False),
                    np.arange(len(samples)),
                    samples
                ).astype(np.int16)
                pcm_raw = resampled.tobytes()

            # Encode as WAV bytes
            wav_buffer = io.BytesIO()
            with wave.open(wav_buffer, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sample_rate)
                wf.writeframes(pcm_raw)

            return wav_buffer.getvalue()

        except Exception as e:
            logger.error(f"Error recording audio from microphone: {e}")
            return b""
