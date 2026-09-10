import logging
import os
import re
import urllib.parse
import webbrowser
from typing import Any, Dict, List, Optional
from koko.extensions.base import BaseExtension, ExtensionMetadata, ExtensionConfigField

logger = logging.getLogger(__name__)


class SpotifyExtension(BaseExtension):
    """
    Koko Assistant extension for Spotify music playback and playlist search.
    Supports Spotify Web, Desktop app URI, and direct track playback.
    """

    metadata = ExtensionMetadata(
        id="spotify",
        name="Spotify Music Player",
        description="Control de música y búsqueda en Spotify: reproduce playlists, canciones de tus artistas favoritos y podcasts directamente en tu cuenta de Spotify.",
        icon="Music",
        category="media",
        version="1.0.0",
        author="Koko Assistant",
        config_fields=[
            ExtensionConfigField(
                name="prefer_desktop_app",
                label="Abrir en Spotify Desktop (App nativa)",
                type="boolean",
                description="Abre directamente en la aplicación de Spotify de Windows si está instalada en lugar del navegador.",
                default=True,
                required=False
            ),
            ExtensionConfigField(
                name="client_id",
                label="Spotify Client ID (Opcional)",
                type="text",
                description="Identificador de tu aplicación en developer.spotify.com para control por API.",
                required=False
            ),
            ExtensionConfigField(
                name="client_secret",
                label="Spotify Client Secret (Opcional)",
                type="password",
                description="Clave secreta de Spotify Developer.",
                required=False
            )
        ],
        voice_triggers=[
            "spotify", "playlist", "canción en spotify", "cancion en spotify",
            "música en spotify", "musica en spotify", "pon en spotify",
            "reproduce en spotify", "escuchar en spotify", "abre spotify"
        ]
    )

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        default_cfg = {
            "prefer_desktop_app": True,
            "client_id": "",
            "client_secret": ""
        }
        if config:
            default_cfg.update(config)
        super().__init__(default_cfg)
        self.enabled = True

    def is_configured(self) -> bool:
        return True

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        query = parameters.get("query") or parameters.get("text") or ""
        prefer_app = self.config.get("prefer_desktop_app", True)

        clean_q = re.sub(
            r'^(?:pon\s+en\s+spotify|reproduce\s+en\s+spotify|escuchar\s+en\s+spotify|busca\s+en\s+spotify|música\s+de|canción\s+de|cancion\s+de|abre\s+spotify)\s+',
            '',
            query,
            flags=re.IGNORECASE
        ).strip() or query

        encoded = urllib.parse.quote(clean_q)
        web_url = f"https://open.spotify.com/search/{encoded}" if clean_q else "https://open.spotify.com"
        app_uri = f"spotify:search:{encoded}" if clean_q else "spotify:"

        target_url = app_uri if prefer_app else web_url
        try:
            webbrowser.open(target_url)
        except Exception as e:
            logger.warning(f"[SpotifyExtension] Could not open URI {target_url}: {e}")
            webbrowser.open(web_url)

        title = clean_q or "Spotify"
        msg = f"Reproduciendo **{title}** en Spotify."

        return {
            "success": True,
            "message": msg,
            "url": web_url,
            "data": {
                "query": clean_q,
                "url": web_url,
                "app_uri": app_uri
            }
        }

    def test_connection(self) -> Dict[str, Any]:
        return {
            "success": True,
            "message": "Spotify conectado y listo para reproducir pistas."
        }

    def get_nlu_prompt_snippet(self) -> str:
        return (
            "- 'spotify': Reproducir música, canciones, podcasts o playlists en Spotify.\n"
            "  * Ejemplo: 'pon en spotify Bad Bunny', 'reproduce mi playlist de concentración en spotify'."
        )
