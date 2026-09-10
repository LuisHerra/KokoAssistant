import os
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"

import warnings
warnings.filterwarnings("ignore", category=UserWarning, module="pygame")
warnings.filterwarnings("ignore", message=".*pkg_resources is deprecated.*")

import io
import logging
import subprocess
import sys
import tempfile
import time
from typing import Optional

logger = logging.getLogger(__name__)

class AudioPlayer:
    """
    Native audio player for Jarvis/Koko TTS audio using pygame.mixer with barge-in support.
    """

    _pygame_initialized = False
    _is_playing = False

    @classmethod
    def _init_pygame(cls):
        if not cls._pygame_initialized:
            try:
                import pygame
                pygame.mixer.init()
                cls._pygame_initialized = True
            except Exception as e:
                logger.warning(f"Could not initialize pygame mixer: {e}")

    @classmethod
    def stop(cls):
        """
        Stops active audio playback immediately (Barge-in / Interrupt).
        """
        try:
            if cls._pygame_initialized:
                import pygame
                if pygame.mixer.music.get_busy():
                    pygame.mixer.music.stop()
                    logger.info("[AudioPlayer] Playback stopped by barge-in/interrupt.")
            cls._is_playing = False
        except Exception as e:
            logger.warning(f"Error stopping AudioPlayer: {e}")

    @classmethod
    def is_playing(cls) -> bool:
        try:
            if cls._pygame_initialized:
                import pygame
                return pygame.mixer.music.get_busy()
        except Exception:
            pass
        return cls._is_playing

    @classmethod
    def play_wake_chime(cls):
        """
        Plays a crisp, high-tech two-tone activation chime (D5 -> A5)
        to signal that the assistant heard the wakeword and is listening.
        """
        import threading
        def _chime_thread():
            try:
                if sys.platform == "win32":
                    import winsound
                    # 587Hz (D5) 75ms -> 880Hz (A5) 110ms pleasant ascending tone
                    winsound.Beep(587, 75)
                    time.sleep(0.015)
                    winsound.Beep(880, 110)
                else:
                    logger.info("[AudioPlayer] Wake chime triggered.")
            except Exception as e:
                logger.debug(f"[AudioPlayer] Chime error: {e}")

        threading.Thread(target=_chime_thread, daemon=True, name="WakeChimeThread").start()

    @classmethod
    def play_audio_stream(cls, audio_generator):
        """
        Streams audio chunks from a generator for near-instant TTS playback.
        Sentence 1 starts playing immediately while sentence 2 synthesizes in the background.
        Uses a producer-consumer queue so synthesis and playback are pipelined.
        """
        import queue
        import threading

        q: queue.Queue = queue.Queue(maxsize=4)
        SENTINEL = None

        def _producer():
            try:
                for chunk in audio_generator:
                    q.put(chunk)
            finally:
                q.put(SENTINEL)

        producer_thread = threading.Thread(target=_producer, daemon=True)
        producer_thread.start()

        while True:
            chunk = q.get()
            if chunk is SENTINEL:
                break
            if chunk:
                cls.play_audio_bytes(chunk)

        producer_thread.join(timeout=2.0)

    @classmethod
    def play_audio_bytes(cls, audio_bytes: bytes):
        if not audio_bytes:
            return

        cls._is_playing = True
        suffix = ".wav" if audio_bytes.startswith(b"RIFF") else ".mp3"

        # 1. Try PyGame Mixer (Instant direct Python playback with interrupt support)
        try:
            import pygame
            cls._init_pygame()
            if cls._pygame_initialized:
                with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                    tmp.write(audio_bytes)
                    tmp_path = tmp.name

                pygame.mixer.music.load(tmp_path)
                pygame.mixer.music.play()
                
                while pygame.mixer.music.get_busy() and cls._is_playing:
                    time.sleep(0.04)

                if not cls._is_playing:
                    pygame.mixer.music.stop()

                pygame.mixer.music.unload()
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
                cls._is_playing = False
                return
        except Exception as e:
            logger.debug(f"PyGame playback fallback: {e}")

        # 2. PowerShell Fallback
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(audio_bytes)
            tmp_path = tmp.name

        clean_path = tmp_path.replace("\\", "/")

        try:
            if sys.platform == "win32":
                ps_script = f"""
                Add-Type -AssemblyName PresentationCore
                $`p = New-Object System.Windows.Media.MediaPlayer
                $`p.Open((Get-Item '{clean_path}').FullName)
                $`p.Play()
                Start-Sleep -Milliseconds 300
                while ($`p.NaturalDuration.HasTimeSpan -and $`p.Position -lt $`p.NaturalDuration.TimeSpan) {{
                    Start-Sleep -Milliseconds 100
                }}
                $`p.Close()
                """
                subprocess.run(["powershell", "-Command", ps_script], capture_output=True, timeout=15)
            else:
                subprocess.run(["ffplay", "-nodisp", "-autoexit", tmp_path], capture_output=True, timeout=15)
        except Exception as e:
            logger.error(f"Audio playback error: {e}")
        finally:
            cls._is_playing = False
            try:
                os.remove(tmp_path)
            except Exception:
                pass
