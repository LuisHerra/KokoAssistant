import io
import logging
import sys
import threading
import time
import wave
from typing import Callable, Optional, Tuple

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from koko.utils.audio import AudioPlayer

logger = logging.getLogger(__name__)

def find_pyaudio_microphone_device(pyaudio_obj) -> Tuple[Optional[int], int]:
    """
    Finds the physical microphone device index and sample rate using PyAudio.
    Prioritizes 'varios micrófonos', 'micrófono', 'intel', ignoring 'mezcla' / 'stereo mix'.
    Returns (device_index, native_sample_rate).
    """
    try:
        count = pyaudio_obj.get_device_count()
        candidates = []
        
        for i in range(count):
            try:
                info = pyaudio_obj.get_device_info_by_index(i)
                if info.get("maxInputChannels", 0) > 0:
                    name = info.get("name", "").lower()
                    sr = int(info.get("defaultSampleRate", 44100))
                    
                    # Ignore stereo mix
                    if "mezcla" in name or "stereo mix" in name or "mapper" in name:
                        continue
                    
                    score = 0
                    if "varios mic" in name or "varios" in name:
                        score += 10
                    if "micr" in name or "microphone" in name:
                        score += 5
                    if "intel" in name or "realtek" in name:
                        score += 2
                    
                    candidates.append((score, i, info["name"], sr))
            except Exception:
                pass

        candidates.sort(key=lambda x: x[0], reverse=True)
        if candidates:
            best = candidates[0]
            logger.info(f"Selected PyAudio Microphone: [{best[1]}] {best[2]} @ {best[3]}Hz")
            return best[1], best[3]

    except Exception as e:
        logger.warning(f"Error selecting PyAudio microphone device: {e}")

    return None, 44100


class ContinuousVoicePipeline:
    """
    Full-duplex continuous streaming voice pipeline using PyAudio & Groq Whisper STT.
    Features:
    - Native PyAudio physical microphone capture ('Varios micrófonos').
    - Real-time Voice Activity Detection (VAD).
    - Immediate Barge-In: Interrupts assistant audio playback when user speaks or says "para/stop".
    - Multilingual & System Agent dispatch.
    """

    def __init__(
        self,
        orchestrator,
        silence_duration_seconds: float = 0.8,
        energy_threshold: float = 30.0,
        sample_rate: int = 16000
    ):
        self.orchestrator = orchestrator
        self.silence_duration = silence_duration_seconds
        self.energy_threshold = energy_threshold
        self.target_sample_rate = sample_rate

        self.is_running = False
        self.is_muted = False
        self._thread: Optional[threading.Thread] = None

    def toggle_mute(self) -> bool:
        """Toggles microphone mute state. Returns True if now muted."""
        self.is_muted = not self.is_muted
        status = "MUTED" if self.is_muted else "ACTIVE"
        logger.info(f"Continuous Voice Stream: [{status}]")
        return self.is_muted

    def set_mute(self, muted: bool):
        self.is_muted = muted
        status = "MUTED" if self.is_muted else "ACTIVE"
        logger.info(f"Continuous Voice Stream: [{status}]")

    def start(self):
        """
        Starts the continuous background microphone streaming thread.
        """
        if self.is_running:
            return

        self.is_running = True
        self._thread = threading.Thread(target=self._stream_loop, daemon=True)
        self._thread.start()
        logger.info("Continuous Voice Pipeline started in background.")

    def stop(self):
        """
        Stops the streaming thread.
        """
        self.is_running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        logger.info("Continuous Voice Pipeline stopped.")

    def _calculate_rms(self, audio_chunk: bytes) -> float:
        try:
            import numpy as np
            samples = np.frombuffer(audio_chunk, dtype=np.int16).astype(np.float32)
            if len(samples) == 0:
                return 0.0
            return float(np.sqrt(np.mean(samples**2)))
        except Exception:
            return 0.0

    def _resample_pcm(self, pcm_bytes: bytes, orig_sr: int, target_sr: int) -> bytes:
        if orig_sr == target_sr:
            return pcm_bytes
        try:
            import numpy as np
            samples = np.frombuffer(pcm_bytes, dtype=np.int16)
            num_target_samples = int(len(samples) * target_sr / orig_sr)
            resampled = np.interp(
                np.linspace(0, len(samples), num_target_samples, endpoint=False),
                np.arange(len(samples)),
                samples
            ).astype(np.int16)
            return resampled.tobytes()
        except Exception:
            return pcm_bytes

    def _stream_loop(self):
        import pyaudio
        p = pyaudio.PyAudio()
        dev_idx, native_sr = find_pyaudio_microphone_device(p)

        chunk_frames = int(native_sr * 0.1) # 100ms chunks
        speech_frames = []
        is_speaking = False
        silence_start_time = None

        logger.info(f"Continuous Voice Stream active on device [{dev_idx}] ({native_sr}Hz). Start speaking naturally!")

        barge_in_counter = 0

        try:
            stream = p.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=native_sr,
                input=True,
                input_device_index=dev_idx,
                frames_per_buffer=chunk_frames
            )

            while self.is_running:
                try:
                    if self.is_muted:
                        time.sleep(0.1)
                        continue

                    data = stream.read(chunk_frames, exception_on_overflow=False)
                    rms = self._calculate_rms(data)

                    # BARGE-IN: If assistant is playing, require higher threshold (2.5x) to avoid speaker self-echo cancellation
                    if AudioPlayer.is_playing():
                        barge_in_threshold = max(800.0, self.energy_threshold * 2.5)
                        if rms > barge_in_threshold:
                            barge_in_counter += 1
                            if barge_in_counter >= 2:
                                logger.info("[BARGE-IN] User speaking over assistant. Stopping playback.")
                                AudioPlayer.stop()
                                barge_in_counter = 0
                        else:
                            barge_in_counter = 0
                        continue
                    else:
                        barge_in_counter = 0

                    # Voice Activity Detection (VAD)
                    if rms > self.energy_threshold:
                        if not is_speaking:
                            logger.info("[VAD] User started speaking...")
                            is_speaking = True
                            speech_frames = []

                        silence_start_time = None
                        speech_frames.append(data)

                    elif is_speaking:
                        speech_frames.append(data)
                        if silence_start_time is None:
                            silence_start_time = time.time()
                        elif time.time() - silence_start_time >= self.silence_duration:
                            logger.info("[VAD] Speech ended. Processing voice segment...")
                            is_speaking = False
                            silence_start_time = None

                            pcm_raw = b"".join(speech_frames)
                            speech_frames = []

                            if len(pcm_raw) > native_sr * 0.5 * 2: # At least 0.5s audio
                                pcm_16k = self._resample_pcm(pcm_raw, native_sr, 16000)
                                self._process_speech_segment(pcm_16k)

                except Exception as stream_e:
                    logger.warning(f"Audio chunk read warning: {stream_e}")
                    time.sleep(0.05)

            stream.stop_stream()
            stream.close()

        except Exception as e:
            logger.error(f"Continuous Voice Stream loop error: {e}")
        finally:
            p.terminate()
            self.is_running = False

    def _process_speech_segment(self, pcm_16k: bytes):
        """
        Encodes PCM 16kHz frames to WAV and sends to Groq Whisper STT -> Orchestrator pipeline.
        Handles interrupt commands ('para', 'stop') & mute commands ('mute', 'silencio').
        """
        try:
            wav_buffer = io.BytesIO()
            with wave.open(wav_buffer, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(16000)
                wf.writeframes(pcm_16k)

            wav_bytes = wav_buffer.getvalue()

            # Transcribe audio using active STT (Groq Whisper BYOK)
            transcription = self.orchestrator.active_stt_provider.transcribe(wav_bytes)
            if transcription:
                clean_text = transcription.strip().lower()

                # M-1 Fix: "pausa" solo muta si es la única palabra o no hay contexto de reproducción
                _playback_words = ["spotify", "música", "musica", "canción", "cancion", "reproduccion", "reproducción"]
                _is_mute_cmd = (
                    any(w in clean_text for w in ["silencio", "mute", "mutear", "silenciar"])
                    or ("pausa" in clean_text and not any(pw in clean_text for pw in _playback_words) and len(clean_text.split()) <= 2)
                )
                if _is_mute_cmd:
                    self.is_muted = True
                    AudioPlayer.stop()
                    print("\n[MUTED] Micrófono silenciado. Di 'desmutea' o presiona 'M' para reactivar.")
                    return

                if any(w in clean_text for w in ["desmutea", "unmute", "escucha", "reactivar", "reanudar"]):
                    self.is_muted = False
                    print("\n[MIC ACTIVE] Micrófono reactivado.")
                    return

                print(f"\nUser: '{transcription}'")

                # Check for explicit stop / interrupt voice commands
                if clean_text in ("para", "parar", "stop", "cállate", "callate", "hush", "shut up"):
                    logger.info("[STOP] Interrupcion explicita por comando de voz.")
                    AudioPlayer.stop()
                    return

                self.orchestrator.process_user_input(transcription)
            else:
                logger.info("No text transcribed from speech segment.")
        except Exception as e:
            logger.error(f"Error processing speech segment: {e}")
