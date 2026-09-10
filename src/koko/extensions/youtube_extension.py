import logging
import re
from typing import Any, Dict, List, Optional
from koko.extensions.base import BaseExtension, ExtensionMetadata, ExtensionConfigField

logger = logging.getLogger(__name__)


class YouTubeExtension(BaseExtension):
    """
    Koko Assistant extension for embedded YouTube video playback.
    Allows playing official videos, trailers, and channels inside an embedded popup window.
    Zero external API keys required.
    """

    metadata = ExtensionMetadata(
        id="youtube",
        name="YouTube Embed Player",
        description="Reproductor flotante e interactivo de YouTube: reproduce tráilers, vídeos oficiales y canales directamente en una ventana emergente embebida sin salir al navegador.",
        icon="Youtube",
        category="media",
        version="1.0.0",
        author="Koko Assistant",
        config_fields=[
            ExtensionConfigField(
                name="auto_play",
                label="Reproducción Automática",
                type="boolean",
                description="Inicia la reproducción del vídeo automáticamente al abrir la ventana emergente.",
                default=True,
                required=False
            ),
            ExtensionConfigField(
                name="embedded_popup",
                label="Abrir en Ventana Emergente",
                type="boolean",
                description="Muestra el reproductor flotante embebido en vez de abrir Google Chrome.",
                default=True,
                required=False
            ),
        ],
        voice_triggers=[
            "youtube", "video", "videos", "trailer", "trailers", "tráiler", "tráilers",
            "reproduce", "reproducir", "ver en youtube", "canal de youtube"
        ]
    )

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        default_cfg = {"auto_play": True, "embedded_popup": True}
        if config:
            default_cfg.update(config)
        super().__init__(default_cfg)
        # Enabled by default out-of-the-box
        self.enabled = True

    def is_configured(self) -> bool:
        # Zero API keys required
        return True

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        """
        Executes YouTube search and returns embed payload for the UI.
        """
        from koko.tools.youtube_tool import YouTubeTool
        tool = YouTubeTool()
        result = tool.execute(parameters)

        video_url = (result.data or {}).get("url", "")
        title = (result.data or {}).get("title", parameters.get("query", "Vídeo de YouTube"))
        channel = (result.data or {}).get("channel") or (result.data or {}).get("creator", "")

        vid_match = re.search(r'(?:v=|\/embed\/|\/watch\?v=|youtu\.be\/|\/v\/)([a-zA-Z0-9_-]{11})', video_url)
        video_id = vid_match.group(1) if vid_match else None
        embed_url = f"https://www.youtube-nocookie.com/embed/{video_id}?autoplay=1" if video_id else None
        embed_payload = {
            "videoId": video_id,
            "embedUrl": embed_url,
            "title": title,
            "channel": channel,
            "url": video_url
        } if video_id else None

        return {
            "success": result.success,
            "message": result.result_text,
            "url": video_url,
            "embed_url": embed_url,
            "video_id": video_id,
            "title": title,
            "channel": channel,
            "popup": "youtube",
            "youtube_embed": embed_payload,
            "data": {
                "url": video_url,
                "embed_url": embed_url,
                "video_id": video_id,
                "title": title,
                "channel": channel,
                "popup": "youtube",
                "youtube_embed": embed_payload,
            }
        }

    def test_connection(self) -> Dict[str, Any]:
        return {
            "success": True,
            "message": "Reproductor embebido de YouTube listo para usar (100% libre sin API keys)."
        }

    def get_nlu_prompt_snippet(self) -> str:
        return (
            "- 'youtube_control': Buscar videos, abrir canales o reproducir tráilers en ventana emergente de YouTube.\n"
            "  * Reproducir: {\"action\": \"open_channel|play_video|search\", \"channel\": \"...\", \"query\": \"...\", \"latest\": true|false}"
        )
