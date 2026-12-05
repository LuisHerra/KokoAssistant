"""
koko.tools.whatsapp_tool
=========================
Sends WhatsApp messages via WhatsApp Web using the pre-fill URL approach:

    https://web.whatsapp.com/send?phone=+34XXXXXXXXX&text=URL_ENCODED_MSG

Strategy:
  1. Open the pre-fill URL in the existing Chrome session (already logged in).
  2. Poll for the Chrome/WhatsApp window to appear, then FORCE IT TO FOREGROUND
     using win32gui (bypasses Windows focus-stealing prevention).
  3. Click the send button area + press Enter once Chrome is focused.
  4. Close the tab.

PyAutoGUI REQUIRES the target window to have focus. This tool ensures that by
calling win32gui.SetForegroundWindow before any keyboard/mouse interaction.
"""

import logging
import os
import subprocess
import time
import urllib.parse
from typing import Any, Dict, List, Optional

try:
    import pyautogui
    pyautogui.FAILSAFE = False
except ImportError:
    pyautogui = None

from koko.tools.base import BaseTool, ToolResult

logger = logging.getLogger(__name__)

CHROME_PATHS: List[str] = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
]


def _find_chrome() -> Optional[str]:
    for p in CHROME_PATHS:
        if os.path.exists(p):
            return p
    return None


def _normalize_phone(phone: str) -> str:
    phone = phone.strip().replace(" ", "").replace("-", "")
    if not phone.startswith("+"):
        phone = "+" + phone
    return phone


def _open_whatsapp_url(phone: str, message: str) -> bool:
    """Opens the WhatsApp pre-fill URL in the existing Chrome session."""
    encoded_msg = urllib.parse.quote(message)
    url = f"https://web.whatsapp.com/send?phone={phone}&text={encoded_msg}"
    logger.info(f"[WhatsApp] Opening: {url[:120]}")
    chrome = _find_chrome()
    if chrome:
        try:
            subprocess.Popen([chrome, "--new-tab", url])
            return True
        except Exception as e:
            logger.warning(f"[WhatsApp] Chrome Popen failed: {e}")
    import webbrowser
    webbrowser.open(url)
    return True


def _send_enter_via_sendinput() -> None:
    """
    Sends Enter using Windows SendInput — more reliable than pyautogui.press
    because it bypasses focus edge cases at the pyautogui layer.
    """
    import ctypes

    INPUT_KEYBOARD  = 1
    VK_RETURN       = 0x0D
    KEYEVENTF_KEYUP = 0x0002

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort),
                    ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                    ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]

    class INPUT_UNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("padding", ctypes.c_ubyte * 24)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", ctypes.c_ulong), ("u", INPUT_UNION)]

    def _make(vk, flags):
        inp = INPUT(); inp.type = INPUT_KEYBOARD
        inp.u.ki.wVk = vk; inp.u.ki.dwFlags = flags
        return inp

    arr = (INPUT * 2)(_make(VK_RETURN, 0), _make(VK_RETURN, KEYEVENTF_KEYUP))
    ctypes.windll.user32.SendInput(2, arr, ctypes.sizeof(INPUT))


def _verify_foreground(hwnd: int, retries: int = 10, interval: float = 0.3) -> bool:
    """
    Retries SetForegroundWindow until GetForegroundWindow() == hwnd.
    Confirms focus was actually acquired before we start clicking.
    """
    import ctypes, win32gui, win32con
    try:
        ctypes.windll.user32.AllowSetForegroundWindow(0xFFFFFFFF)
    except Exception:
        pass
    for attempt in range(retries):
        try:
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            pass
        time.sleep(interval)
        if win32gui.GetForegroundWindow() == hwnd:
            logger.info(f"[WhatsApp] Focus confirmed on attempt {attempt + 1}")
            return True
    logger.warning(f"[WhatsApp] Could not confirm focus after {retries} tries")
    return False


def _find_whatsapp_chrome_hwnd(timeout: float = 25.0, interval: float = 1.5) -> Optional[int]:
    """Polls until a Chrome window with 'WhatsApp' in the title appears."""
    try:
        import win32gui

        def _cb(h, r):
            if "WhatsApp" in win32gui.GetWindowText(h) and win32gui.IsWindowVisible(h):
                r.append(h)

        elapsed = 0.0
        while elapsed < timeout:
            found = []
            win32gui.EnumWindows(_cb, found)
            if found:
                logger.info(f"[WhatsApp] Found WA window after {elapsed:.1f}s")
                return found[0]
            time.sleep(interval)
            elapsed += interval

        logger.warning(f"[WhatsApp] No WhatsApp window after {timeout}s")
        return None
    except ImportError:
        logger.warning("[WhatsApp] win32gui unavailable")
        return None


def _send_with_focus(max_wait: float = 35.0) -> bool:
    """
    1. Poll for the WhatsApp Chrome window.
    2. Verify foreground focus (retry loop until GetForegroundWindow confirms).
    3. Click input using coordinates relative to the Chrome window rect.
    4. Send Enter via low-level SendInput.
    """
    if pyautogui is None:
        logger.warning("[WhatsApp] pyautogui no está instalado.")
        return False

    time.sleep(3.5)
    hwnd = _find_whatsapp_chrome_hwnd(timeout=max_wait - 3.5)

    if hwnd is not None:
        import win32gui

        # 1. Verify Chrome actually has focus (retry loop)
        focused = _verify_foreground(hwnd)
        if not focused:
            logger.warning("[WhatsApp] Proceeding despite uncertain focus")

        # 2. Wait for WhatsApp Web JS to finish rendering
        time.sleep(1.5)

        # 3. Compute click target relative to the Chrome window rect
        #    (reliable even when Chrome is not maximized)
        try:
            rect = win32gui.GetWindowRect(hwnd)  # (left, top, right, bottom)
            win_x, win_y, win_r, win_b = rect
            win_w = win_r - win_x
            win_h = win_b - win_y
            # Chrome toolbar ≈ 100 px; WhatsApp input ≈ 93 % of client area height
            input_x = win_x + win_w // 2
            input_y = win_y + int(win_h * 0.93)
            logger.info(f"[WhatsApp] Window rect={rect} -> click at ({input_x},{input_y})")
        except Exception as e:
            logger.warning(f"[WhatsApp] GetWindowRect failed ({e}), using screen centre")
            sw, sh = pyautogui.size()
            input_x, input_y = sw // 2, int(sh * 0.93)

        # 4. Click the input box to ensure it has cursor focus
        pyautogui.click(input_x, input_y)
        time.sleep(0.5)

        # 5. Send Enter via low-level SendInput (bypasses pyautogui focus edge cases)
        _send_enter_via_sendinput()
        time.sleep(0.8)
        logger.info("[WhatsApp] Enter sent via SendInput.")
        return True

    else:
        # Fallback (no win32gui): blind timed approach
        logger.warning("[WhatsApp] Falling back to timed send without window detection.")
        time.sleep(max_wait - 3.5)
        sw, sh = pyautogui.size()
        pyautogui.click(sw // 2, int(sh * 0.93))
        time.sleep(0.5)
        _send_enter_via_sendinput()
        return True


def _close_whatsapp_tab(hwnd: Optional[int] = None) -> None:
    """Focuses the WhatsApp tab and closes it with Ctrl+W."""
    time.sleep(2.0)
    try:
        if hwnd is not None:
            _verify_foreground(hwnd, retries=5, interval=0.2)
            time.sleep(0.3)
        pyautogui.hotkey("ctrl", "w")
    except Exception as e:
        logger.warning(f"[WhatsApp] Could not close tab: {e}")



class WhatsAppTool(BaseTool):
    """
    KokoAssistant tool for sending WhatsApp messages via WhatsApp Web.
    Intent: whatsapp
    Params:
        contact (str): Contact name or phone number.
        message (str): Message text to send.
        max_wait (float): Max seconds to wait for WA Web to load (default 30).
    """

    name        = "whatsapp"
    description = "Sends a WhatsApp message to a contact via WhatsApp Web."

    def __init__(self, contacts: Optional[Dict[str, str]] = None):
        self.contacts: Dict[str, str] = {
            k.lower().strip(): _normalize_phone(v)
            for k, v in (contacts or {}).items()
        }

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        contact_raw: str = params.get("contact", "").strip()
        message: str     = params.get("message", "").strip()
        max_wait: float  = float(params.get("max_wait", 30.0))

        if not contact_raw:
            return ToolResult(success=False, result_text="Necesito saber a quien enviar el WhatsApp.", error="missing_contact")
        if not message:
            return ToolResult(success=False, result_text="Necesito saber que mensaje enviar.", error="missing_message")

        phone = self._resolve_contact(contact_raw)
        if not phone:
            return ToolResult(
                success=False,
                result_text=(
                    f"No tengo guardado el numero de '{contact_raw}'. "
                    f"Puedes anadirlo en config.yaml dentro de automations.whatsapp_contacts."
                ),
                error=f"unknown_contact:{contact_raw}"
            )

        logger.info(f"[WhatsApp] Sending to {contact_raw} ({phone}): '{message[:60]}'")

        try:
            _open_whatsapp_url(phone, message)

            # Track HWND before opening so we can close the tab after
            hwnd = None
            try:
                import win32gui
                time.sleep(2.0)

                found = []
                def _cb(h, r):
                    if "WhatsApp" in win32gui.GetWindowText(h) and win32gui.IsWindowVisible(h):
                        r.append(h)
                win32gui.EnumWindows(_cb, found)
                hwnd = found[0] if found else None
            except Exception:
                pass

            sent = _send_with_focus(max_wait=max_wait)

            _close_whatsapp_tab(hwnd)

            if sent:
                return ToolResult(
                    success=True,
                    result_text=f"Mensaje enviado a {contact_raw} por WhatsApp.",
                    data={"phone": phone, "contact": contact_raw, "message": message}
                )
            return ToolResult(success=False, result_text="No pude confirmar el envio del mensaje.", error="send_uncertain")

        except Exception as e:
            logger.error(f"[WhatsApp] Error: {e}")
            return ToolResult(success=False, result_text=f"No pude enviar el WhatsApp: {e}", error=str(e))

    def _resolve_contact(self, contact_raw: str) -> Optional[str]:
        stripped = contact_raw.lstrip("+").replace(" ", "").replace("-", "")
        if contact_raw.startswith("+") or stripped.isdigit():
            return _normalize_phone(contact_raw)
        key = contact_raw.lower().strip()
        if key in self.contacts:
            return self.contacts[key]
        for name, phone in self.contacts.items():
            if key in name or name in key:
                return phone
        return None
