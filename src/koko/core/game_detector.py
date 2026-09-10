import enum
import logging
import sys
import threading
import time
from typing import Callable, Optional, Set

logger = logging.getLogger(__name__)

class AssistantMode(str, enum.Enum):
    GAMING = "gaming"    # Low consumption mode (Cloud STT/TTS BYOK)
    QUALITY = "quality"  # Quality mode (Local GPU STT/TTS)


DEFAULT_GAME_EXECUTABLES = {
    "FortniteClient-Win64-Shipping.exe",
    "Valorant-Win64-Shipping.exe",
    "League of Legends.exe",
    "CS2.exe",
    "cs2.exe",
    "Overwatch.exe",
    "GTA5.exe",
    "Cyberpunk2077.exe",
}


class GameDetector:
    """
    Ultra-lightweight process monitor that detects foreground gaming processes
    on Windows to switch Assistant modes dynamically.
    """

    def __init__(
        self,
        game_executables: Optional[Set[str]] = None,
        on_mode_change: Optional[Callable[[AssistantMode], None]] = None
    ):
        self.game_executables = set(
            exe.lower() for exe in (game_executables or DEFAULT_GAME_EXECUTABLES)
        )
        self.on_mode_change = on_mode_change
        self.current_mode: AssistantMode = AssistantMode.QUALITY
        self.manual_override: Optional[AssistantMode] = None
        self._win32_available = False
        self._auto_detect_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

        if sys.platform == "win32":
            try:
                import win32gui
                import win32process
                import psutil
                self._win32_available = True
            except ImportError:
                logger.warning("pywin32 or psutil not available. Game detection will fallback.")

    def start_auto_detect(self, interval: float = 2.0) -> None:
        """
        Starts a background daemon thread that calls check_mode() every `interval`
        seconds, firing on_mode_change callbacks automatically when a game is detected.
        Safe to call multiple times — won't start a second thread if one is running.
        """
        if self._auto_detect_thread and self._auto_detect_thread.is_alive():
            return
        if not self._win32_available:
            logger.warning("[GameDetector] Auto-detect skipped: pywin32/psutil not available.")
            return

        self._stop_event.clear()

        def _poll_loop():
            logger.info(f"[GameDetector] Auto-detect started (interval={interval}s).")
            while not self._stop_event.wait(timeout=interval):
                try:
                    self.check_mode()
                except Exception as e:
                    logger.debug(f"[GameDetector] Poll error: {e}")
            logger.info("[GameDetector] Auto-detect stopped.")

        self._auto_detect_thread = threading.Thread(
            target=_poll_loop, name="GameDetector-AutoDetect", daemon=True
        )
        self._auto_detect_thread.start()

    def stop_auto_detect(self) -> None:
        """Signals the auto-detect thread to stop."""
        self._stop_event.set()

    def set_manual_mode(self, mode: Optional[AssistantMode]):
        """Sets a manual override for the mode, or None to resume auto-detection."""
        self.manual_override = mode
        if mode is not None and mode != self.current_mode:
            logger.info(f"Manual mode override set: {mode}")
            self.current_mode = mode
            if self.on_mode_change:
                self.on_mode_change(mode)

    def get_foreground_process_name(self) -> Optional[str]:
        """
        Returns the process executable name of the current foreground window on Windows.
        """
        if not self._win32_available:
            return None

        try:
            import win32gui
            import win32process
            import psutil

            hwnd = win32gui.GetForegroundWindow()
            if not hwnd:
                return None

            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid <= 0:
                return None

            process = psutil.Process(pid)
            return process.name()
        except Exception as e:
            logger.debug(f"Error reading foreground process: {e}")
            return None

    def check_mode(self) -> AssistantMode:
        """
        Evaluates current system state and returns the appropriate mode.
        """
        if self.manual_override is not None:
            return self.manual_override

        fg_process = self.get_foreground_process_name()
        if fg_process and fg_process.lower() in self.game_executables:
            new_mode = AssistantMode.GAMING
        else:
            new_mode = AssistantMode.QUALITY

        if new_mode != self.current_mode:
            logger.info(f"Mode changed: {self.current_mode} -> {new_mode} (Foreground: {fg_process})")
            self.current_mode = new_mode
            if self.on_mode_change:
                self.on_mode_change(new_mode)

        return self.current_mode
