import inspect
import io
import logging
import os
import sys
import threading
import time
import wave
from pathlib import Path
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


_JARVIS_ACK_AUDIO_CACHE: Optional[bytes] = None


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
        silence_duration_seconds: float = 1.1,
        energy_threshold: float = 12.0,
        sample_rate: int = 16000,
        on_event: Optional[Callable[[dict], None]] = None
    ):
        self.orchestrator = orchestrator
        self.silence_duration = silence_duration_seconds
        self.energy_threshold = energy_threshold
        self.target_sample_rate = sample_rate
        self.on_event = on_event

        self.is_running = False
        self.is_muted = False
        self._thread: Optional[threading.Thread] = None

        from koko.core.wakeword import WakeWordListener
        self.wakeword_listener = WakeWordListener(energy_threshold=self.energy_threshold)
        self.awaiting_followup = False
        self.followup_timeout = 0.0
        self._warmup_jarvis_ack()

    # Path to the local pre-rendered wake acknowledgement audio file.
    # Generated once with edge-tts and committed to the repo root so playback
    # is instant (no network, no TTS synthesis latency on every wakeword trigger).
    _WAKE_ACK_MP3 = str(
        (Path(__file__).parent.parent.parent.parent / "wake_ack.mp3").resolve()
    )

    def _warmup_jarvis_ack(self):
        """Pre-loads the local wake_ack.mp3 into the audio cache for 0ms instant playback."""
        def _warm():
            global _JARVIS_ACK_AUDIO_CACHE
            if _JARVIS_ACK_AUDIO_CACHE is None:
                # 1. Try local pre-rendered MP3 file first (instant, no network)
                try:
                    mp3_path = self._WAKE_ACK_MP3
                    if os.path.isfile(mp3_path):
                        with open(mp3_path, "rb") as f:
                            _JARVIS_ACK_AUDIO_CACHE = f.read()
                        logger.info(f"[VAD] Wake ack loaded from local file: {mp3_path}")
                        return
                except Exception as e:
                    logger.debug(f"[VAD] Could not load wake_ack.mp3: {e}")

                # 2. Fallback: synthesize with EdgeTTS
                try:
                    from koko.providers.tts_provider import EdgeTTSProvider
                    tts = EdgeTTSProvider(voice="es-ES-AlvaroNeural")
                    _JARVIS_ACK_AUDIO_CACHE = tts.synthesize("Dime, señor")
                except Exception:
                    pass
        threading.Thread(target=_warm, daemon=True, name="JarvisWarmup").start()

    def _speak_jarvis_ack(self, text: str = "Dime, señor"):
        """Plays the wake acknowledgement: uses cached MP3 bytes for zero-latency playback."""
        global _JARVIS_ACK_AUDIO_CACHE
        try:
            if _JARVIS_ACK_AUDIO_CACHE:
                AudioPlayer.play_audio_bytes(_JARVIS_ACK_AUDIO_CACHE)
                return

            # Cache miss — try local file directly
            mp3_path = self._WAKE_ACK_MP3
            if os.path.isfile(mp3_path):
                with open(mp3_path, "rb") as f:
                    data = f.read()
                _JARVIS_ACK_AUDIO_CACHE = data
                AudioPlayer.play_audio_bytes(data)
                return

            # Last resort: synthesize on-the-fly
            from koko.providers.tts_provider import EdgeTTSProvider
            tts = EdgeTTSProvider(voice="es-ES-AlvaroNeural")
            audio_bytes = tts.synthesize(text)
            if audio_bytes:
                _JARVIS_ACK_AUDIO_CACHE = audio_bytes
                AudioPlayer.play_audio_bytes(audio_bytes)
        except Exception as e:
            logger.debug(f"[VAD] Jarvis voice ack error: {e}")

    def _speak_response(self, text: str):
        """Synthesizes text using active TTS provider and plays it via AudioPlayer."""
        if not text or not text.strip():
            return
        if getattr(self.orchestrator, "mute_tts", False):
            logger.info("[TTS] Speech muted by user preference.")
            return
        try:
            tts = getattr(self.orchestrator, "active_tts_provider", None)
            if tts and hasattr(tts, "synthesize"):
                audio_bytes = tts.synthesize(text)
                if audio_bytes:
                    AudioPlayer.play_audio_bytes(audio_bytes)
        except Exception as e:
            logger.warning(f"[TTS] Error speaking voice response: {e}")

    def calibrate_noise_floor(self, duration_seconds: float = 1.5) -> float:
        """
        Samples microphone ambient noise floor and dynamically calculates optimal energy threshold.
        """
        try:
            import numpy as np
            import sounddevice as sd

            chunk_frames = 1600 # 100ms at 16kHz
            num_chunks = int(duration_seconds / 0.1)
            rms_values = []
            logger.info(f"[VAD] Calibrating microphone noise floor over {duration_seconds}s (sounddevice)...")
            with sd.RawInputStream(samplerate=16000, blocksize=chunk_frames, dtype='int16', channels=1) as stream:
                for _ in range(num_chunks):
                    data, _ = stream.read(chunk_frames)
                    rms = self._calculate_rms(bytes(data))
                    rms_values.append(rms)

            if rms_values:
                avg_rms = float(np.mean(rms_values))
                # Set threshold comfortably above ambient noise without losing soft speech
                new_threshold = max(8.0, avg_rms * 1.5)
                self.energy_threshold = round(new_threshold, 1)
                self.wakeword_listener.energy_threshold = self.energy_threshold
                logger.info(f"[VAD] Calibration complete: Ambient RMS={avg_rms:.1f} -> New Energy Threshold={self.energy_threshold:.1f}")
                return self.energy_threshold
        except Exception as sd_err:
            logger.warning(f"[VAD] sounddevice calibration fallback: {sd_err}")
            try:
                import numpy as np
                import pyaudio
                p = pyaudio.PyAudio()
                dev_idx, native_sr = find_pyaudio_microphone_device(p)
                chunk_frames = int(native_sr * 0.1)
                stream = p.open(format=pyaudio.paInt16, channels=1, rate=native_sr, input=True, input_device_index=dev_idx, frames_per_buffer=chunk_frames)
                rms_values = []
                for _ in range(int(duration_seconds / 0.1)):
                    data = stream.read(chunk_frames, exception_on_overflow=False)
                    rms_values.append(self._calculate_rms(data))
                stream.stop_stream()
                stream.close()
                p.terminate()
                if rms_values:
                    avg_rms = float(np.mean(rms_values))
                    new_threshold = max(20.0, avg_rms * 2.8)
                    self.energy_threshold = round(new_threshold, 1)
                    self.wakeword_listener.energy_threshold = self.energy_threshold
                    return self.energy_threshold
            except Exception as e:
                logger.warning(f"[VAD] Fallback calibration failed: {e}")
        return self.energy_threshold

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
        self._thread = threading.Thread(target=self._stream_loop, daemon=True, name="ContinuousVoiceThread")
        self._thread.start()
        logger.info("Continuous Voice Pipeline started in background.")

    def stop(self):
        """
        Stops the continuous background streaming thread.
        """
        self.is_running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        logger.info("Continuous Voice Pipeline stopped.")

    def _calculate_rms(self, pcm_bytes: bytes) -> float:
        try:
            import numpy as np
            samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)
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
        # 1. Primary audio stream: sounddevice (zero dependencies, robust on Windows)
        try:
            import sounddevice as sd
            native_sr = 16000
            chunk_frames = int(native_sr * 0.1) # 100ms chunks = 1600 samples
            speech_frames = []
            is_speaking = False
            silence_start_time = None
            barge_in_counter = 0

            import collections
            pre_roll_chunks = collections.deque(maxlen=4)
            speech_start_time = None
            ambient_rms = 200.0

            # Wakeword/gaming mode state — refreshed every 50 chunks (~5s) to avoid per-frame overhead
            is_wakeword_mode = False
            _wakeword_mode_counter = 0
            _WAKEWORD_MODE_REFRESH_INTERVAL = 50

            self.live_telemetry = {
                "live_rms": 0.0,
                "ambient_rms": ambient_rms,
                "threshold": 260.0,
                "is_speaking": False,
            }

            logger.info("Continuous Voice Stream active via sounddevice (16000Hz). Start speaking naturally!")

            with sd.RawInputStream(samplerate=native_sr, blocksize=chunk_frames, dtype='int16', channels=1) as stream:
                # Prime noise floor with 3 chunks
                try:
                    p_rms = []
                    for _ in range(3):
                        data, _ = stream.read(chunk_frames)
                        p_rms.append(self._calculate_rms(bytes(data)))
                    if p_rms:
                        ambient_rms = float(np.median(p_rms))
                except Exception:
                    pass

                while self.is_running:
                    try:
                        if self.is_muted:
                            time.sleep(0.1)
                            continue

                        data, _ = stream.read(chunk_frames)
                        raw_bytes = bytes(data)
                        rms = self._calculate_rms(raw_bytes)

                        # Check if wakeword listening mode is explicitly activated by user
                        is_wakeword_mode = bool(getattr(self.orchestrator, "wakeword_mode", False))

                        # If wakeword mode is not active and not in follow-up, remain in complete standby:
                        # No VAD, no audio accumulation, no Groq STT calls, zero CPU and zero tokens.
                        if not is_wakeword_mode and not self.awaiting_followup:
                            if is_speaking:
                                is_speaking = False
                                speech_frames = []
                                silence_start_time = None
                                speech_start_time = None
                            pre_roll_chunks.clear()
                            self.live_telemetry = {
                                "live_rms": 0.0,
                                "ambient_rms": 0.0,
                                "threshold": 0.0,
                                "is_speaking": False,
                                "is_active": False,
                            }
                            time.sleep(0.1)
                            continue


                        # Check if wakeword listening mode is explicitly activated by user
                        is_wakeword_mode = bool(getattr(self.orchestrator, "wakeword_mode", False))
                        if not is_wakeword_mode and not self.awaiting_followup:
                            if is_speaking:
                                is_speaking = False
                                speech_frames = []
                                silence_start_time = None
                            time.sleep(0.08)
                            continue

                        # Asymmetric background noise floor tracking:
                        # Follows drops quickly (silence), but rises very slowly (speech/spikes ignored)
                        if not is_speaking:
                            if rms < ambient_rms:
                                ambient_rms = ambient_rms * 0.75 + rms * 0.25
                            else:
                                ambient_rms = ambient_rms * 0.992 + rms * 0.008

                        # Super sensitive threshold: +35% or +55 RMS above true silence floor
                        dynamic_threshold = max(20.0, ambient_rms + max(55.0, ambient_rms * 0.35))

                        self.live_telemetry = {
                            "live_rms": round(rms, 1),
                            "ambient_rms": round(ambient_rms, 1),
                            "threshold": round(dynamic_threshold, 1),
                            "is_speaking": is_speaking,
                        }

                        # BARGE-IN: If assistant is playing, require higher threshold (2.0x)
                        if AudioPlayer.is_playing():
                            barge_in_threshold = max(800.0, dynamic_threshold * 2.0)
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
                        if rms > dynamic_threshold:
                            if not is_speaking:
                                logger.info(f"[VAD] User started speaking (RMS={rms:.1f} > threshold {dynamic_threshold:.1f}, ambient={ambient_rms:.1f})...")
                                is_speaking = True
                                speech_start_time = time.time()
                                speech_frames = list(pre_roll_chunks)
                                pre_roll_chunks.clear()

                            silence_start_time = None
                            speech_frames.append(raw_bytes)

                            # Safety Guard: If speaking continuously for > 15s, force processing
                            if speech_start_time and (time.time() - speech_start_time >= 15.0):
                                logger.info("[VAD] Max speech duration reached (15.0s). Processing segment...")
                                is_speaking = False
                                silence_start_time = None
                                speech_start_time = None

                                pcm_16k = b"".join(speech_frames)
                                speech_frames = []
                                if len(pcm_16k) > native_sr * 0.35 * 2:
                                    threading.Thread(
                                        target=self._process_speech_segment,
                                        args=(pcm_16k,),
                                        daemon=True,
                                        name="ProcessSpeechSegment"
                                    ).start()

                        elif is_speaking:
                            speech_frames.append(raw_bytes)
                            effective_silence = 1.2 if self.awaiting_followup else self.silence_duration
                            if silence_start_time is None:
                                silence_start_time = time.time()
                            elif time.time() - silence_start_time >= effective_silence:
                                logger.info(f"[VAD] Speech ended (silence pause >= {effective_silence:.1f}s). Processing voice segment...")
                                is_speaking = False
                                silence_start_time = None
                                speech_start_time = None

                                pcm_16k = b"".join(speech_frames)
                                speech_frames = []

                                if len(pcm_16k) > native_sr * 0.35 * 2: # At least 0.35s audio
                                    threading.Thread(
                                        target=self._process_speech_segment,
                                        args=(pcm_16k,),
                                        daemon=True,
                                        name="ProcessSpeechSegment"
                                    ).start()
                        else:
                            pre_roll_chunks.append(raw_bytes)

                    except Exception as stream_e:
                        logger.warning(f"Audio chunk read warning: {stream_e}")
                        time.sleep(0.05)
            return

        except Exception as sd_err:
            logger.warning(f"sounddevice stream not available ({sd_err}), trying PyAudio fallback...")

        # 2. PyAudio Fallback
        try:
            import pyaudio
            p = pyaudio.PyAudio()
            dev_idx, native_sr = find_pyaudio_microphone_device(p)
            chunk_frames = int(native_sr * 0.1)
            speech_frames = []
            is_speaking = False
            silence_start_time = None
            barge_in_counter = 0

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

                    # Check if wakeword listening mode is explicitly activated by user
                    is_wakeword_mode = bool(getattr(self.orchestrator, "wakeword_mode", False))
                    if not is_wakeword_mode and not self.awaiting_followup:
                        if is_speaking:
                            is_speaking = False
                            speech_frames = []
                            silence_start_time = None
                        time.sleep(0.1)
                        continue

                    if AudioPlayer.is_playing():
                        barge_in_threshold = max(800.0, self.energy_threshold * 2.5)
                        if rms > barge_in_threshold:
                            barge_in_counter += 1
                            if barge_in_counter >= 2:
                                AudioPlayer.stop()
                                barge_in_counter = 0
                        else:
                            barge_in_counter = 0
                        continue
                    else:
                        barge_in_counter = 0

                    if rms > self.energy_threshold:
                        if not is_speaking:
                            is_speaking = True
                            speech_frames = []
                        silence_start_time = None
                        speech_frames.append(data)
                    elif is_speaking:
                        speech_frames.append(data)
                        if silence_start_time is None:
                            silence_start_time = time.time()
                        elif time.time() - silence_start_time >= self.silence_duration:
                            is_speaking = False
                            silence_start_time = None
                            pcm_raw = b"".join(speech_frames)
                            speech_frames = []
                            if len(pcm_raw) > native_sr * 0.5 * 2:
                                pcm_16k = self._resample_pcm(pcm_raw, native_sr, 16000)
                                threading.Thread(
                                    target=self._process_speech_segment,
                                    args=(pcm_16k,),
                                    daemon=True,
                                    name="ProcessSpeechSegmentPyAudio"
                                ).start()

                except Exception as stream_e:
                    logger.warning(f"PyAudio read warning: {stream_e}")
                    time.sleep(0.05)

            stream.stop_stream()
            stream.close()
            p.terminate()

        except Exception as e:
            logger.error(f"Continuous Voice Stream fallback error: {e}")
        finally:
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

            # Determine if wakeword gating is active (only if explicitly enabled by user)
            is_wakeword_gated = bool(getattr(self.orchestrator, "wakeword_mode", False))

            # STRICT SHUTOFF: If wakeword mode is OFF and we are not in an active followup window,
            # DROP the audio immediately. NEVER send to Groq STT nor LLM without explicit user activation.
            if not is_wakeword_gated and not self.awaiting_followup:
                logger.debug("[STT] Audio segment dropped — wakeword mode is inactive.")
                return

            # Build Whisper initial_prompt and language kwargs:
            stt_kwargs: dict = {}
            stt_lang = getattr(getattr(self.orchestrator, "config", None), "assistant", None)
            if stt_lang and hasattr(stt_lang, "language") and stt_lang.language:
                stt_kwargs["language"] = stt_lang.language

            if is_wakeword_gated and not self.awaiting_followup:
                ww_prompt = self.wakeword_listener.get_wakeword_prompt()
                if ww_prompt:
                    stt_kwargs["initial_prompt"] = ww_prompt

            # Transcribe audio using active STT (Groq Whisper BYOK / Local STT)
            stt = self.orchestrator.active_stt_provider
            sig_params = inspect.signature(stt.transcribe).parameters
            call_kwargs = {k: v for k, v in stt_kwargs.items() if k in sig_params}
            transcription = stt.transcribe(wav_bytes, **call_kwargs)

            if transcription:
                clean_text = transcription.strip()
                clean_lower = clean_text.lower()

                # Filter only explicit subtitle hallucinations on pure silence (e.g. YouTube/Whisper artifacts)
                _subtitle_hallucinations = {
                    "subtítulos por la comunidad", "subtitulado por", "amara.org",
                    "subtítulos realizados", "suscríbete al canal", "suscribete",
                    "...", ". . .", "…", ".", ",",
                }
                if clean_lower in _subtitle_hallucinations or not clean_text:
                    logger.debug(f"[STT] Filtered subtitle artifact: '{transcription}'")
                    return

                # M-1 Fix: "pausa" solo muta si es la única palabra o no hay contexto de reproducción
                _playback_words = ["spotify", "música", "musica", "canción", "cancion", "reproduccion", "reproducción"]
                _is_mute_cmd = (
                    any(w in clean_lower for w in ["silencio", "mute", "mutear", "silenciar"])
                    or ("pausa" in clean_lower and not any(pw in clean_lower for pw in _playback_words) and len(clean_lower.split()) <= 2)
                )
                if _is_mute_cmd:
                    self.is_muted = True
                    AudioPlayer.stop()
                    print("\n[MUTED] Micrófono silenciado. Di 'desmutea' o presiona 'M' para reactivar.")
                    return

                if any(w in clean_lower for w in ["desmutea", "unmute", "escucha", "reactivar", "reanudar"]):
                    self.is_muted = False
                    print("\n[MIC ACTIVE] Micrófono reactivado.")
                    return

                # Check wakeword match
                match = self.wakeword_listener.matches_text(clean_text)
                if match:
                    ww, command = match
                    logger.info(f"[WAKEWORD] Detected '{ww}' in speech: '{clean_text}'")
                    if self.on_event:
                        self.on_event({"type": "wakeword_detected", "phrase": ww, "prompt": "Dime, señor"})

                    if command.strip():
                        # Case A: Full query in one sentence ("Asistente abre youtube")
                        logger.info(f"[WAKEWORD] Direct inline command: '{command}'")
                        if self.on_event:
                            self.on_event({"type": "query_thinking", "query": command})

                        res = self.orchestrator.process_user_input(command)
                        result_text = getattr(res, "result_text", str(res))
                        res_data = getattr(res, "data", {}) or {}

                        if self.on_event:
                            self.on_event({
                                "type": "query_processed",
                                "query": command,
                                "result_text": result_text,
                                "success": getattr(res, "success", True),
                                "data": res_data,
                                "youtube_embed": res_data.get("youtube_embed"),
                                "popup": res_data.get("popup"),
                                "transfer": res_data.get("transfer"),
                            })
                        # Speak the answer back to the user via TTS
                        threading.Thread(
                            target=self._speak_response,
                            args=(result_text,),
                            daemon=True,
                            name="VoiceResponseTTS"
                        ).start()
                    else:
                        # Case B: Only wakeword spoken ("Asistente") -> Speak "Dime, señor" and wait
                        self.awaiting_followup = True
                        self.followup_timeout = time.time() + 9.0
                        logger.info(f"[WAKEWORD] Wakeword '{ww}' acknowledged. Awaiting command (9s window)...")
                        threading.Thread(
                            target=self._speak_jarvis_ack,
                            args=("Dime, señor",),
                            daemon=True,
                            name="WakeAck"
                        ).start()
                    return

                # If user already activated the wakeword and is now providing the command/word:
                if self.awaiting_followup and time.time() <= self.followup_timeout:
                    self.awaiting_followup = False
                    logger.info(f"[FOLLOW-UP] Processing follow-up command: '{clean_text}'")
                    if self.on_event:
                        self.on_event({"type": "query_thinking", "query": clean_text})

                    res = self.orchestrator.process_user_input(clean_text)
                    result_text = getattr(res, "result_text", str(res))
                    res_data = getattr(res, "data", {}) or {}

                    if self.on_event:
                        self.on_event({
                            "type": "query_processed",
                            "query": clean_text,
                            "result_text": result_text,
                            "success": getattr(res, "success", True),
                            "data": res_data,
                            "youtube_embed": res_data.get("youtube_embed"),
                            "popup": res_data.get("popup"),
                            "transfer": res_data.get("transfer"),
                        })
                    # Speak the answer back to the user via TTS
                    threading.Thread(
                        target=self._speak_response,
                        args=(result_text,),
                        daemon=True,
                        name="VoiceResponseTTS"
                    ).start()
                    return

                # If text does not contain a wakeword and we are not in a follow-up window,
                # IGNORE background speech (do not trigger or execute anything).
                logger.debug(f"[STANDBY] Background speech ignored (no wakeword detected): '{clean_text}'")
                return
            else:
                logger.info("No text transcribed from speech segment.")
        except Exception as e:
            import traceback
            logger.error(f"Error processing speech segment: {e}\n{traceback.format_exc()}")
