"""
koko.tools.screen_vision_tool
==============================
Multimodal Screen Vision & Context Understanding tool for Koko Assistant.
Captures screen in memory (excluding Koko's window), analyzes errors, code, UI,
and combines visual entity recognition with live Web Research on Serper.
"""

import base64
import io
import logging
import os
import re
import sys
import time
import requests
from typing import Any, Dict, List, Optional
from PIL import Image

from koko.tools.base import BaseTool, ToolResult
from koko.providers.models import models

logger = logging.getLogger(__name__)

# Ultra-fast low-latency vision models on Google AI
# (configurable in config.yaml → models.gemini_vision)
GEMINI_VISION_MODELS = list(models().gemini_vision)

_session = requests.Session()


def capture_screen_as_text(gemini_api_key: Optional[str] = None) -> Optional[str]:
    """
    Fast screen capture + OCR/summary for auto context injection in Ultra and Auto-Ultra modes.
    Returns a concise text summary of what is visible on screen, or None on failure.
    """
    key = gemini_api_key or os.getenv("GEMINI_API_KEY")
    img = capture_screen_image()
    if not img:
        return None

    img_b64 = optimize_image_for_vision(img, max_dim=800, quality=60)
    prompt = (
        "Describe de forma muy concisa los elementos principales visibles en pantalla: "
        "ventanas activas, texto clave, código o mensajes de error visibles si los hay. "
        "Sé directo, factual y breve (máximo 100 palabras). Sin introducciones."
    )

    if not key:
        return None

    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {
                        "inline_data": {
                            "mime_type": "image/jpeg",
                            "data": img_b64
                        }
                    }
                ]
            }
        ],
        "generationConfig": {
            "maxOutputTokens": 200,
            "temperature": 0.1
        }
    }

    headers = {"Content-Type": "application/json"}
    for model in GEMINI_VISION_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
        try:
            resp = _session.post(url, headers=headers, json=payload, timeout=5)
            if resp.status_code == 200:
                data = resp.json()
                candidates = data.get("candidates", [])
                if candidates and "content" in candidates[0]:
                    parts = candidates[0]["content"].get("parts", [])
                    if parts and "text" in parts[0]:
                        return parts[0]["text"].strip()
        except Exception as e:
            logger.debug(f"[capture_screen_as_text] Error querying {model}: {e}")

    return None


def _hide_koko_windows() -> List[int]:
    """
    Temporarily hides Koko Tauri windows so they do not appear in the screenshot.
    """
    hidden_hwnds: List[int] = []
    if sys.platform != "win32":
        return hidden_hwnds

    try:
        import win32gui
        import win32con
        import win32process

        cur_pid = os.getpid()

        def enum_win(hwnd, _):
            if win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd).lower()
                cls = win32gui.GetClassName(hwnd).lower()
                try:
                    _, win_pid = win32process.GetWindowThreadProcessId(hwnd)
                except Exception:
                    win_pid = 0

                # Match Koko Assistant, Tauri windows, or processes in current tree
                if "koko" in title or "tauri" in cls or (cur_pid and win_pid == cur_pid):
                    try:
                        win32gui.ShowWindow(hwnd, win32con.SW_HIDE)
                        hidden_hwnds.append(hwnd)
                    except Exception:
                        pass

        win32gui.EnumWindows(enum_win, None)
    except Exception as e:
        logger.debug(f"[ScreenVisionTool] Window hide error: {e}")

    return hidden_hwnds


def _restore_koko_windows(hwnds: List[int]) -> None:
    """
    Restores hidden Koko windows after the screenshot has been taken.
    """
    if sys.platform != "win32" or not hwnds:
        return

    try:
        import win32gui
        import win32con

        for hwnd in hwnds:
            try:
                win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
            except Exception:
                pass
    except Exception as e:
        logger.debug(f"[ScreenVisionTool] Window restore error: {e}")


def capture_screen_image() -> Optional[Image.Image]:
    """
    Captures primary screen excluding Koko's dock window with automatic multi-method fallback:
    1. PIL.ImageGrab (all_screens=True)
    2. mss (ultra-fast cross-platform capture)
    3. Win32 GDI direct capture
    """
    hidden_hwnds = _hide_koko_windows()
    if hidden_hwnds:
        time.sleep(0.08)  # Allow DWM desktop compositor 80ms to repaint background

    try:
        # 1. Try PIL ImageGrab
        try:
            from PIL import ImageGrab
            img = ImageGrab.grab(all_screens=True)
            if img:
                return img
        except Exception as e:
            logger.debug(f"[ScreenVisionTool] PIL ImageGrab fallback: {e}")

        # 2. Try MSS
        try:
            import mss
            with mss.MSS() as sct:
                mon = sct.monitors[0] if len(sct.monitors) > 0 else sct.monitors[1]
                sct_img = sct.grab(mon)
                img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
                if img:
                    return img
        except Exception as e:
            logger.debug(f"[ScreenVisionTool] MSS fallback: {e}")

        # 3. Try Win32 GDI direct
        try:
            import win32gui
            import win32ui
            import win32con
            import win32api

            hdesktop = win32gui.GetDesktopWindow()
            w = win32api.GetSystemMetrics(win32con.SM_CXSCREEN)
            h = win32api.GetSystemMetrics(win32con.SM_CYSCREEN)
            desktop_dc = win32gui.GetWindowDC(hdesktop)
            img_dc = win32ui.CreateDCFromHandle(desktop_dc)
            mem_dc = img_dc.CreateCompatibleDC()
            bmp = win32ui.CreateBitmap()
            bmp.CreateCompatibleBitmap(img_dc, w, h)
            mem_dc.SelectObject(bmp)
            mem_dc.BitBlt((0, 0), (w, h), img_dc, (0, 0), win32con.SRCCOPY)
            bmpinfo = bmp.GetInfo()
            bmpstr = bmp.GetBitmapBits(True)
            img = Image.frombuffer("RGB", (bmpinfo["bmWidth"], bmpinfo["bmHeight"]), bmpstr, "raw", "BGRX", 0, 1)
            win32gui.DeleteObject(bmp.GetHandle())
            mem_dc.DeleteDC()
            img_dc.DeleteDC()
            win32gui.ReleaseDC(hdesktop, desktop_dc)
            if img:
                return img
        except Exception as e:
            logger.debug(f"[ScreenVisionTool] Win32 fallback: {e}")

        return None
    finally:
        _restore_koko_windows(hidden_hwnds)


def optimize_image_for_vision(img: Image.Image, max_dim: int = 900, quality: int = 65) -> str:
    """
    Downscales image preserving aspect ratio and encodes to ultra-light base64 JPEG (< 25KB).
    """
    w, h = img.size
    if max(w, h) > max_dim:
        scale = max_dim / float(max(w, h))
        new_w, new_h = int(w * scale), int(h * scale)
        img = img.resize((new_w, new_h), Image.Resampling.BILINEAR)

    if img.mode != "RGB":
        img = img.convert("RGB")

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=False)
    return base64.b64encode(buf.getvalue()).decode("utf-8")


class ScreenVisionTool(BaseTool):
    """
    High-performance multimodal Screen Vision tool for Koko Assistant.
    Intent: 'screen_vision'
    """

    name = "screen_vision"
    description = "Captures the user's active screen (excluding Koko) and analyzes errors, code, UI text, or people/entities."

    def __init__(self, gemini_api_key: Optional[str] = None, serper_api_key: Optional[str] = None):
        self.gemini_api_key = gemini_api_key or os.getenv("GEMINI_API_KEY")
        self.serper_api_key = serper_api_key or os.getenv("SERPER_API_KEY")

    def _query_gemini_vision(self, prompt: str, img_b64: str, max_tokens: int = 180) -> Optional[str]:
        key = self.gemini_api_key or os.getenv("GEMINI_API_KEY")
        if not key:
            return None

        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt},
                        {
                            "inline_data": {
                                "mime_type": "image/jpeg",
                                "data": img_b64
                            }
                        }
                    ]
                }
            ],
            "generationConfig": {
                "maxOutputTokens": max_tokens,
                "temperature": 0.1
            }
        }

        headers = {"Content-Type": "application/json"}
        for model in GEMINI_VISION_MODELS:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            try:
                resp = _session.post(url, headers=headers, json=payload, timeout=7)
                if resp.status_code == 200:
                    data = resp.json()
                    candidates = data.get("candidates", [])
                    if candidates and "content" in candidates[0]:
                        parts = candidates[0]["content"].get("parts", [])
                        if parts and "text" in parts[0]:
                            return parts[0]["text"].strip()
            except Exception as e:
                logger.debug(f"[ScreenVisionTool] Error querying {model}: {e}")

        return None

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        query = params.get("query", "").strip() or "Describe lo que ves en mi pantalla de forma concisa y útil."
        lang = params.get("lang", "es")

        # 1. Capture screen without Koko in view
        img = capture_screen_image()
        if not img:
            msg = (
                "No pude capturar la pantalla en este momento. Asegúrate de tener la ventana visible."
                if lang != "en" else
                "Could not capture the screen at this moment. Ensure the active window is visible."
            )
            return ToolResult(success=False, result_text=msg, error="Capture failed")

        img_b64 = optimize_image_for_vision(img)

        # 2. Check for Local Ollama Vision first (if configured)
        ollama_host = os.getenv("OLLAMA_HOST", "http://localhost:11434")
        ollama_model = os.getenv("OLLAMA_VISION_MODEL")
        if ollama_model:
            try:
                ollama_resp = _session.post(
                    f"{ollama_host}/api/generate",
                    json={
                        "model": ollama_model,
                        "prompt": query,
                        "images": [img_b64],
                        "stream": False
                    },
                    timeout=5
                )
                if ollama_resp.status_code == 200:
                    text_resp = ollama_resp.json().get("response", "").strip()
                    if text_resp:
                        return ToolResult(
                            success=True,
                            result_text=text_resp,
                            data={"provider": "ollama", "model": ollama_model}
                        )
            except Exception:
                pass

        # 3. Check for OpenRouter Free Tier (if configured)
        openrouter_key = os.getenv("OPENROUTER_API_KEY")
        if openrouter_key:
            try:
                or_resp = _session.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers={"Authorization": f"Bearer {openrouter_key}", "Content-Type": "application/json"},
                    json={
                        "model": "google/gemini-2.0-flash-exp:free",
                        "messages": [
                            {
                                "role": "user",
                                "content": [
                                    {"type": "text", "text": query},
                                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img_b64}"}}
                                ]
                            }
                        ],
                        "max_tokens": 150
                    },
                    timeout=6
                )
                if or_resp.status_code == 200:
                    res_data = or_resp.json()
                    text_resp = res_data["choices"][0]["message"]["content"].strip()
                    if text_resp:
                        return ToolResult(
                            success=True,
                            result_text=text_resp,
                            data={"provider": "openrouter", "model": "gemini-2.0-flash-free"}
                        )
            except Exception:
                pass

        # 4. Check Gemini API Key
        key = self.gemini_api_key or os.getenv("GEMINI_API_KEY")
        if not key:
            msg = (
                "Para usar la visión de pantalla, añade tu clave gratuita GEMINI_API_KEY en el archivo .env."
                if lang != "en" else
                "To use screen vision, please provide your free GEMINI_API_KEY in the .env file."
            )
            return ToolResult(success=False, result_text=msg, error="Missing GEMINI_API_KEY")

        # 5. Check if the user query asks to search on internet about an on-screen entity/person/product
        web_search_signals = [
            "busca informacion en internet", "busca información en internet", "busca en internet",
            "busca en google", "investiga en internet", "investiga", "quien es este señor",
            "quién es este señor", "quien es esta persona", "quién es esta persona",
            "search the web", "search online", "who is this person"
        ]
        needs_web_enrichment = any(sig in query.lower() for sig in web_search_signals)

        serper_key = self.serper_api_key or os.getenv("SERPER_API_KEY")

        if needs_web_enrichment and serper_key:
            # Step A: Identify entity name on screen with Gemini Vision
            extract_prompt = (
                "Identifica el nombre exacto de la persona, empresa, producto o tema principal visible en la pantalla. "
                "Responde únicamente con el nombre o entidad clave (ej: 'José Javier Martínez Herráiz Universidad de Alcalá'). "
                "No agregues explicaciones."
            )
            entity_name = self._query_gemini_vision(extract_prompt, img_b64, max_tokens=50)

            if entity_name:
                clean_entity = re.sub(r'["\']', '', entity_name).strip()
                logger.info(f"[ScreenVisionTool] Extracted entity for web search: '{clean_entity}'")

                # Step B: Perform Serper search for that exact visual entity
                from koko.tools.web_research import search, format_as_context
                search_res = search(clean_entity, search_type="search", serper_api_key=serper_key)

                if search_res.get("success"):
                    search_context = format_as_context(search_res)
                    combined_prompt = (
                        f"Eres el asistente Koko. El usuario está viendo en su pantalla: '{clean_entity}'.\n"
                        f"Consulta del usuario: {query}\n\n"
                        f"Información real encontrada en internet sobre esta persona/entidad:\n{search_context}\n\n"
                        "Responde al usuario confirmando a quién está viendo y resumiendo quién es y su cargo/relevancia en 1 a 3 frases concisas y habladas. "
                        "No menciones inventos o personas no relacionadas (como Tim Berners-Lee). No uses emojis."
                    )
                    final_text = self._query_gemini_vision(combined_prompt, img_b64, max_tokens=220)
                    if final_text:
                        return ToolResult(
                            success=True,
                            result_text=final_text,
                            data={"entity": clean_entity, "search_enriched": True}
                        )

        # 6. Direct visual analysis prompt
        system_instruction = (
            "Eres el módulo de Visión de Pantalla de Koko. "
            "Observas una captura en tiempo real de la pantalla del usuario. "
            "Responde a la consulta de forma directa, concisa y hablada en 1 o 2 frases breves. "
            "Si el usuario pregunta quién es o qué perfil está viendo, lee su nombre y cargo exactamente como aparecen en pantalla. "
            "Si hay un error de código o consola, indica la causa exacta y la solución concreta. "
            "No uses emojis ni explicaciones largas."
            if lang != "en" else
            "You are Koko's Screen Vision module. "
            "Answer the query directly and concisely in 1 or 2 spoken sentences. "
            "If there is a person or profile on screen, state their exact name and title shown. "
            "No emojis."
        )

        full_prompt = f"{system_instruction}\n\nInstrucción: {query}"
        text_resp = self._query_gemini_vision(full_prompt, img_b64, max_tokens=180)

        if text_resp:
            return ToolResult(
                success=True,
                result_text=text_resp,
                data={
                    "query": query,
                    "dimensions": f"{img.size[0]}x{img.size[1]}"
                }
            )

        # Fallback error
        msg = (
            "No se pudo completar el análisis visual de la pantalla. Verifica tu conexión a internet."
            if lang != "en" else
            "Screen visual analysis could not be completed. Check your internet connection."
        )
        return ToolResult(success=False, result_text=msg, error="Vision inference failed")
