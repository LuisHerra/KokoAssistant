import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from koko.extensions.base import BaseExtension
from koko.extensions.calendar_extension import CalendarExtension
from koko.extensions.claude_code_extension import ClaudeCodeExtension
from koko.extensions.maps_extension import MapsExtension
from koko.extensions.elevenlabs_extension import ElevenLabsExtension
from koko.extensions.email_extension import EmailExtension, GmailExtension
from koko.extensions.external_ai_extension import ExternalAIExtension
from koko.extensions.finance_extension import FinanceCryptoExtension
from koko.extensions.google_maps_extension import GoogleMapsExtension
from koko.extensions.homeassistant_extension import HomeAssistantExtension
from koko.extensions.koko_environment import (
    AirMeExtension,
    IDoExtension,
    KokoMusicExtension,
    KokomoExtension,
    PapersExtension,
    WallcraftExtension,
)
from koko.extensions.media_downloader import MediaDownloaderExtension
from koko.extensions.notion_extension import NotionExtension
from koko.extensions.spotify_extension import SpotifyExtension
from koko.extensions.translate_extension import GoogleTranslateExtension
from koko.extensions.webhook_extension import WebhookExtension
from koko.extensions.youtube_extension import YouTubeExtension

logger = logging.getLogger(__name__)

EXTENSIONS_CONFIG_PATH = Path.home() / ".koko" / "extensions.json"


class ExtensionManager:
    """
    Central manager for discovery, configuration, lifecycle, and execution of Koko Extensions.
    """

    def __init__(self):
        self._extensions: Dict[str, BaseExtension] = {}
        self._load_builtins()
        self._load_saved_states()

    def _load_builtins(self):
        """Instantiates all built-in starter extensions."""
        builtins = [
            ExternalAIExtension(),
            GmailExtension(),
            EmailExtension(),
            YouTubeExtension(),
            MediaDownloaderExtension(),
            GoogleMapsExtension(),
            SpotifyExtension(),
            FinanceCryptoExtension(),
            GoogleTranslateExtension(),
            CalendarExtension(),
            NotionExtension(),
            HomeAssistantExtension(),
            ElevenLabsExtension(),
            ClaudeCodeExtension(),
            MapsExtension(),
            WebhookExtension(),
            # ── KokoEnvironment Suite ─────────────────────────────
            KokoMusicExtension(),
            AirMeExtension(),
            PapersExtension(),
            IDoExtension(),
            WallcraftExtension(),
            KokomoExtension(),
        ]
        for ext in builtins:
            self._extensions[ext.id] = ext

    def _load_saved_states(self):
        """Loads saved enabled states and configurations from ~/.koko/extensions.json."""
        try:
            if EXTENSIONS_CONFIG_PATH.exists():
                with open(EXTENSIONS_CONFIG_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for ext_id, ext_data in data.items():
                        if ext_id in self._extensions:
                            ext = self._extensions[ext_id]
                            ext.config = ext_data.get("config", {})
                            if ext_data.get("enabled", True):
                                ext.on_enable()
                            else:
                                ext.enabled = False
        except Exception as e:
            logger.warning(f"[ExtensionManager] Could not load saved extensions: {e}")

    def save_states(self):
        """Persists current extensions config and states."""
        try:
            EXTENSIONS_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            data = {}
            for ext_id, ext in self._extensions.items():
                data[ext_id] = {
                    "enabled": ext.enabled,
                    "config": ext.config,
                }
            with open(EXTENSIONS_CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            logger.info("[ExtensionManager] Extension states saved.")
        except Exception as e:
            logger.error(f"[ExtensionManager] Failed to save extensions: {e}")

    def list_extensions(self) -> List[Dict[str, Any]]:
        """Returns serialized list of all extensions for the UI."""
        return [ext.to_dict() for ext in self._extensions.values()]

    def get_extension(self, ext_id: str) -> Optional[BaseExtension]:
        if ext_id in self._extensions:
            return self._extensions[ext_id]
        if ext_id == "email_manager":
            return self._extensions.get("gmail_manager") or self._extensions.get("email_custom")
        return None

    def toggle_extension(self, ext_id: str, enabled: Optional[bool] = None) -> bool:
        ext = self.get_extension(ext_id)
        if not ext:
            raise ValueError(f"Extension '{ext_id}' not found")

        target = (not ext.enabled) if enabled is None else enabled
        if target:
            ext.on_enable()
        else:
            ext.on_disable()

        self.save_states()
        return ext.enabled

    def configure_extension(self, ext_id: str, config: Dict[str, Any]) -> Dict[str, Any]:
        ext = self.get_extension(ext_id)
        if not ext:
            raise ValueError(f"Extension '{ext_id}' not found")

        # Update fields without overwriting with empty masked values
        for k, v in config.items():
            if v != "••••••••":
                ext.config[k] = v

        self.save_states()
        return ext.to_dict()

    def test_extension(self, ext_id: str) -> Dict[str, Any]:
        ext = self.get_extension(ext_id)
        if not ext:
            return {"success": False, "message": f"Extension '{ext_id}' not found"}
        return ext.test_connection()

    def find_extension_for_trigger(self, text: str) -> Optional[tuple[BaseExtension, str]]:
        """
        Checks if a voice query matches any active extension's voice triggers.
        Uses whole-word regex boundaries and prioritizes longer/more specific phrases first.
        """
        import re
        text_lower = text.lower().strip()

        # Gather all enabled extension triggers
        candidates: List[tuple[BaseExtension, str]] = []
        for ext in self._extensions.values():
            if not ext.enabled:
                continue
            for trigger in ext.metadata.voice_triggers:
                candidates.append((ext, trigger))

        # Sort by trigger length descending so multi-word triggers match before generic single words
        candidates.sort(key=lambda x: len(x[1]), reverse=True)

        for ext, trigger in candidates:
            # Word boundary matching
            if re.search(rf"\b{re.escape(trigger)}\b", text_lower):
                # If query contains in-depth analysis request for financial assets, do not hijack with quick extension
                if ext.id == "finance_crypto" and any(w in text_lower for w in ("análisis", "analisis", "analiza", "opinión", "opinion", "noticias", "perspectiva", "estrategia")):
                    return None
                # If media downloader matched, ensure there is a URL or explicit video link to download
                if ext.id == "media_downloader" and not re.search(r'https?://|youtu\.?be|youtube\.com', text_lower):
                    continue
                return ext, trigger

        return None

    def get_active_extensions_prompt(self) -> str:
        """
        Builds a dynamic context block containing ONLY currently enabled extensions.
        Saves significant prompt tokens in Ultra Mode by omitting disabled extensions.
        """
        active = [ext for ext in self._extensions.values() if ext.enabled]
        if not active:
            return ""

        lines = ["EXTENSIONES Y SERVICIOS ACTIVADOS POR EL USUARIO (HERRAMIENTAS HABILITADAS):"]
        seen_ids = set()
        for ext in active:
            if ext.id in seen_ids:
                continue
            seen_ids.add(ext.id)
            lines.append(ext.get_nlu_prompt_snippet())

        return "\n".join(lines)
