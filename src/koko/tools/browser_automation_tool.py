"""
koko.tools.browser_automation_tool
====================================
Automates browser-based AI assistants (Claude, ChatGPT) by:
1. Opening a new tab in the user's existing Chrome session (with active login).
2. Pasting the user prompt via clipboard (handles Unicode/accents correctly).
3. Sending with Enter.

No focus stealing — Chrome naturally foregrounds when a new tab opens.
Strategy: subprocess chrome.exe --new-tab (reuses existing logged-in session)
         + pyperclip paste + pyautogui Enter (fires only after page is ready).
"""

import logging
import os
import subprocess
import time
from typing import Any, Dict, Optional

try:
    import pyautogui
    pyautogui.FAILSAFE = False   # Disable corner-of-screen abort for unattended use
except ImportError:
    pyautogui = None

try:
    import pyperclip
except ImportError:
    pyperclip = None

from koko.tools.base import BaseTool, ToolResult

logger = logging.getLogger(__name__)

# ----- Target URL map --------------------------------------------------------
TARGET_URLS: Dict[str, str] = {
    "claude":     "https://claude.ai/new",
    "claude.ai":  "https://claude.ai/new",
    "chatgpt":    "https://chatgpt.com/",
    "gemini":     "https://gemini.google.com/app",
    "perplexity": "https://www.perplexity.ai/",
    "copilot":    "https://copilot.microsoft.com/",
}

CHROME_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
]


def _find_chrome() -> Optional[str]:
    for p in CHROME_PATHS:
        if os.path.exists(p):
            return p
    return None


def _open_url_in_chrome(url: str) -> bool:
    """Opens the URL in the existing Chrome instance (new tab) or falls back to webbrowser."""
    chrome = _find_chrome()
    if chrome:
        try:
            subprocess.Popen([chrome, "--new-tab", url])
            return True
        except Exception as e:
            logger.warning(f"[BrowserAutomation] Chrome Popen failed: {e}")
    # Fallback: system default browser
    import webbrowser
    webbrowser.open(url)
    return True


def _paste_and_send(text: str, wait_seconds: float = 4.5) -> bool:
    """
    Waits for the browser tab to load, then pastes text from clipboard and sends.
    Returns True on success.
    """
    if pyautogui is None or pyperclip is None:
        logger.warning("[BrowserAutomation] pyautogui o pyperclip no están disponibles.")
        return False

    # Save current clipboard to restore later if needed
    try:
        previous_clip = pyperclip.paste()
    except Exception:
        previous_clip = ""

    try:
        pyperclip.copy(text)
        time.sleep(wait_seconds)          # Wait for page to load & get focus

        # Click the center of the screen to ensure the browser has focus
        # (optional — Chrome generally focuses the new tab automatically)
        # pyautogui.click(960, 540)
        # time.sleep(0.3)

        pyautogui.hotkey("ctrl", "a")    # Select all (clears any placeholder)
        time.sleep(0.15)
        pyautogui.hotkey("ctrl", "v")    # Paste
        time.sleep(0.4)
        pyautogui.press("enter")         # Send
        time.sleep(0.2)

        # Restore previous clipboard
        try:
            pyperclip.copy(previous_clip)
        except Exception:
            pass

        return True
    except Exception as e:
        logger.error(f"[BrowserAutomation] paste_and_send failed: {e}")
        return False


class BrowserAutomationTool(BaseTool):
    """
    KokoAssistant tool for automating browser-based AI assistants.
    Intent: 'browser_automation'
    Params:
        target (str): 'claude' | 'chatgpt' | 'gemini' | 'perplexity' | 'copilot'
        prompt (str): The question or message to send.
        wait   (float, optional): seconds to wait for page load (default 4.5).
    """

    name        = "browser_automation"
    description = "Opens Claude, ChatGPT or other web AI in the browser and sends a message automatically."

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        target_raw: str = params.get("target", "claude").lower().strip()
        prompt: str     = params.get("prompt", "").strip()
        wait: float     = float(params.get("wait", 4.5))

        # Resolve target → URL
        url = TARGET_URLS.get(target_raw)
        if not url:
            for key, val in TARGET_URLS.items():
                if key in target_raw or target_raw in key:
                    url = val
                    target_raw = key
                    break
        if not url:
            url = TARGET_URLS["claude"]
            target_raw = "claude"

        target_label = target_raw.capitalize()
        logger.info(f"[BrowserAutomation] Opening {target_label} → {url} | prompt='{prompt[:60]}'")

        # Step 1: Open URL
        opened = _open_url_in_chrome(url)
        if not opened:
            return ToolResult(
                success=False,
                result_text=f"No pude abrir {target_label} en el navegador.",
                error="open_url_failed"
            )

        # Step 2: If no prompt, just open the page and return
        if not prompt:
            return ToolResult(
                success=True,
                result_text=f"Abrí {target_label} en el navegador.",
                data={"target": target_raw, "url": url}
            )

        # Step 3: Paste & send prompt
        sent = _paste_and_send(prompt, wait_seconds=wait)
        if sent:
            short_prompt = prompt[:80] + ("..." if len(prompt) > 80 else "")
            return ToolResult(
                success=True,
                result_text=f"Abrí {target_label} y envié tu mensaje: «{short_prompt}»",
                data={"target": target_raw, "url": url, "prompt": prompt}
            )
        else:
            return ToolResult(
                success=False,
                result_text=f"Abrí {target_label} pero no pude enviar el mensaje automáticamente. La página puede tardar más en cargar.",
                error="paste_send_failed"
            )

