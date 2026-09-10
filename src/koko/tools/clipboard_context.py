"""
koko.tools.clipboard_context
==============================
Background service that captures selected text and makes it available as context
for KokoAssistant queries. Three activation modes:

  1. Hotkey (default Ctrl+Alt+K):
       - Saves current clipboard.
       - Sends Ctrl+C to copy the current selection.
       - Reads the selected text from clipboard.
       - Restores previous clipboard.
       - Stores the text as pending context for the next Koko query.

  2. Explicit text/voice reference ("el texto seleccionado", "esto que tengo", ...):
       - The orchestrator calls get_selected_context() when it detects deictic refs.
       - This also does a fresh Ctrl+C capture at query time.

  3. Automatic clipboard read:
       - get_clipboard_text() simply reads whatever is currently on the clipboard.

Usage:
    watcher = ClipboardContextWatcher(hotkey="ctrl+alt+k")
    watcher.start()                          # background daemon thread
    ...
    ctx = watcher.consume_context()          # returns & clears pending context
    watcher.stop()
"""

import logging
import threading
import time
from typing import Optional

logger = logging.getLogger(__name__)

import ctypes
import re
from typing import Optional

# Phrases that imply the user is referring to currently selected/highlighted text or clipboard
SELECTED_TEXT_TRIGGERS = [
    "esto que tengo", "el texto seleccionado", "lo que tengo seleccionado",
    "lo subrayado", "el texto subrayado", "lo que está subrayado", "lo que subrayé", "lo que subraye",
    "lo que hay seleccionado", "este texto", "este fragmento", "este párrafo", "este parrafo", "esta frase",
    "lo que acabo de seleccionar", "el texto que tengo", "lo que he seleccionado", "lo seleccionado",
    "lo marcado", "el texto marcado", "lo resaltado", "el texto resaltado",
    "lo que copié", "lo que copie", "lo copiado", "el texto copiado",
    "el portapapeles", "lo del portapapeles", "lo que tengo en el portapapeles", "mi portapapeles",
    "del portapapeles", "en el portapapeles", "pega el portapapeles", "pega el texto",
    "what i have selected", "the selected text", "this text", "what's highlighted",
    "from clipboard", "the clipboard", "my clipboard", "what is copied",
]

# Regex patterns for direct actions on selected/clipboard text (e.g., "resúmelo super breve", "tradúcelo al inglés")
_SELECTION_ACTION_REGEXES = [
    re.compile(r"\b(?:res[uú]mel[oa]s?|trad[uú]cel[oa]s?|expl[ií]cal[oa]s?|corr[ií]gel[oa]s?|anal[ií]zal[oa]s?|p[aá]sal[oa]s?|l[eé]el[oa]s?|reescr[ií]bel[oa]s?|simplif[ií]cal[oa]s?|detallal[oa]s?|eval[uú]al[oa]s?|c[oó]pial[oa]s?)\b", re.I),
    re.compile(r"\b(?:resume|traduce|explica|corrige|analiza|lee|pasa)\s+(?:esto|este|esta|lo|el|la)\b", re.I),
    re.compile(r"\b(?:haz\s+(?:un\s+)?resumen\s+de|qu[eé]\s+significa|qu[eé]\s+dice|de\s+qu[eé]\s+trata)\s+(?:esto|este\s+texto|lo\s+seleccionado|lo\s+subrayado|el\s+portapapeles)\b", re.I),
    re.compile(r"\b(?:summarize|translate|explain|correct|analyze|read)\s+(?:this|it|the\s+selected\s+text|the\s+clipboard)\b", re.I),
]


def _get_windows_clipboard() -> str:
    """Reads Unicode text directly from the Windows clipboard using native Win32 API."""
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        user32.OpenClipboard.argtypes = [ctypes.c_void_p]
        user32.OpenClipboard.restype = ctypes.c_bool
        user32.GetClipboardData.argtypes = [ctypes.c_uint]
        user32.GetClipboardData.restype = ctypes.c_void_p
        user32.CloseClipboard.argtypes = []
        user32.CloseClipboard.restype = ctypes.c_bool

        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.restype = ctypes.c_bool

        if not user32.OpenClipboard(None):
            return ""
        try:
            CF_UNICODETEXT = 13
            h_data = user32.GetClipboardData(CF_UNICODETEXT)
            if not h_data:
                return ""
            p_data = kernel32.GlobalLock(h_data)
            if not p_data:
                return ""
            try:
                text = ctypes.c_wchar_p(p_data).value or ""
                return text
            finally:
                kernel32.GlobalUnlock(h_data)
        finally:
            user32.CloseClipboard()
    except Exception as e:
        logger.debug(f"[ClipboardContext] Win32 clipboard read error: {e}")
        return ""


def get_clipboard_text() -> str:
    """Returns the current clipboard text content, using native Win32 API with pyperclip fallback."""
    # 1. Try native Win32 API first
    native_text = _get_windows_clipboard()
    if native_text:
        return native_text.strip()

    # 2. Try pyperclip fallback
    try:
        import pyperclip
        paste_text = pyperclip.paste() or ""
        if paste_text:
            return paste_text.strip()
    except Exception:
        pass

    return ""


def _simulate_ctrl_c():
    """Simulates Ctrl+C using native Windows keybd_event with pyautogui fallback."""
    try:
        VK_CONTROL = 0x11
        VK_C = 0x43
        KEYEVENTF_KEYUP = 0x0002
        user32 = ctypes.windll.user32

        # Press Ctrl + C
        user32.keybd_event(VK_CONTROL, 0, 0, 0)
        user32.keybd_event(VK_C, 0, 0, 0)
        time.sleep(0.05)
        # Release C + Ctrl
        user32.keybd_event(VK_C, 0, KEYEVENTF_KEYUP, 0)
        user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
    except Exception:
        try:
            import pyautogui
            pyautogui.hotkey("ctrl", "c")
        except Exception:
            pass


def capture_selection() -> str:
    """
    Captures the currently selected/highlighted text by sending Ctrl+C.
    Returns the selected text, or falls back to reading the existing clipboard text.
    """
    try:
        previous = get_clipboard_text()

        # Send simulated Ctrl+C
        _simulate_ctrl_c()
        time.sleep(0.20)  # Wait for target application to handle Ctrl+C

        # Read new clipboard content
        current = get_clipboard_text()
        if current:
            logger.info(f"[ClipboardContext] Captured selection/clipboard: '{current[:80]}'")
            return current.strip()

        # Fallback to previous if current is empty
        if previous:
            return previous.strip()

        return ""
    except Exception as e:
        logger.warning(f"[ClipboardContext] capture_selection error: {e}")
        return get_clipboard_text()


def contains_selection_trigger(text: str) -> bool:
    """Returns True if the text contains a deictic, enclitic, or explicit reference to selected/highlighted content."""
    if not text:
        return False
    tl = text.lower().strip()
    # 1. Exact phrase triggers
    if any(trigger in tl for trigger in SELECTED_TEXT_TRIGGERS):
        return True
    # 2. Regex action triggers (e.g. "resúmelo super breve", "tradúcelo", "explícalo")
    for rx in _SELECTION_ACTION_REGEXES:
        if rx.search(tl):
            return True
    return False



class ClipboardContextWatcher:
    """
    Daemon service that:
    - Listens for the configured hotkey (default: ctrl+alt+k)
    - On hotkey: captures selected text and stores it as pending context
    - Provides consume_context() to retrieve & clear the pending context
    """

    def __init__(self, hotkey: str = "ctrl+alt+k", on_context_ready=None):
        self.hotkey = hotkey
        self.on_context_ready = on_context_ready   # Optional callback(text)
        self._context: Optional[str] = None
        self._lock = threading.Lock()
        self._running = False
        self._thread: Optional[threading.Thread] = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self):
        """Starts the hotkey listener in a background daemon thread."""
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._listen_loop, daemon=True, name="ClipboardContextWatcher")
        self._thread.start()
        logger.info(f"[ClipboardContext] Watcher started. Hotkey: {self.hotkey}")

    def stop(self):
        """Stops the watcher."""
        self._running = False
        try:
            import keyboard
            keyboard.unhook_all()
        except Exception:
            pass
        logger.info("[ClipboardContext] Watcher stopped.")

    # ------------------------------------------------------------------
    # Context access
    # ------------------------------------------------------------------

    def store_context(self, text: str):
        """Stores captured text as pending context."""
        with self._lock:
            self._context = text.strip() if text else None
        logger.info(f"[ClipboardContext] Context stored: '{(text or '')[:80]}'")
        if self.on_context_ready and text:
            self.on_context_ready(text)

    def consume_context(self) -> Optional[str]:
        """Returns and clears the pending context (call once per query)."""
        with self._lock:
            ctx = self._context
            self._context = None
        return ctx

    def peek_context(self) -> Optional[str]:
        """Returns the pending context without clearing it."""
        with self._lock:
            return self._context

    # ------------------------------------------------------------------
    # Hotkey listener (background thread)
    # ------------------------------------------------------------------

    def _listen_loop(self):
        try:
            import keyboard
        except ImportError:
            logger.error("[ClipboardContext] 'keyboard' library not found. Hotkey disabled.")
            return

        def _on_hotkey():
            logger.info(f"[ClipboardContext] Hotkey {self.hotkey} triggered.")
            selected = capture_selection()
            if selected:
                self.store_context(selected)
                logger.info(f"[ClipboardContext] Hotkey captured: '{selected[:60]}'")
            else:
                # Fallback: just read current clipboard
                clip = get_clipboard_text()
                if clip:
                    self.store_context(clip)
                    logger.info(f"[ClipboardContext] Hotkey fallback (clipboard): '{clip[:60]}'")

        try:
            keyboard.add_hotkey(self.hotkey, _on_hotkey, suppress=False)
            logger.info(f"[ClipboardContext] Hotkey registered: {self.hotkey}")
            while self._running:
                time.sleep(0.5)
        except Exception as e:
            logger.error(f"[ClipboardContext] Hotkey listener error: {e}")
