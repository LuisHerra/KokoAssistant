import enum
import logging
import sys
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
        self._win32_available = False

        if sys.platform == "win32":
            try:
                import win32gui
                import win32process
                import psutil
                self._win32_available = True
            except ImportError:
                logger.warning("pywin32 or psutil not available. Game detection will fallback.")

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
