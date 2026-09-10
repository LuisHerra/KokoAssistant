import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from koko.extensions.base import BaseExtension, ExtensionMetadata, ExtensionConfigField

logger = logging.getLogger(__name__)


class MediaDownloaderExtension(BaseExtension):
    """
    Koko Assistant extension for downloading YouTube videos and extracting audio tracks locally.
    Uses yt-dlp to download media directly to the user's Downloads or Music directory.
    Zero external API keys required. Runs 100% locally.
    """

    metadata = ExtensionMetadata(
        id="media_downloader",
        name="Media Downloader (YouTube/Audio)",
        description="Descarga vídeos y extrae pistas de audio (MP3/M4A/MP4) directamente desde YouTube y otras plataformas a tu equipo con yt-dlp.",
        icon="DownloadCloud",
        category="media",
        version="1.0.0",
        author="Koko Assistant",
        config_fields=[
            ExtensionConfigField(
                name="download_dir",
                label="Directorio de Descargas",
                type="string",
                description="Carpeta destino para los vídeos descargados (por defecto: Descargas).",
                default=str(Path.home() / "Downloads"),
                required=False
            ),
            ExtensionConfigField(
                name="music_dir",
                label="Directorio de Música / Audio",
                type="string",
                description="Carpeta destino para los archivos de audio extraídos (por defecto: Música).",
                default=str(Path.home() / "Music"),
                required=False
            ),
            ExtensionConfigField(
                name="preferred_audio_format",
                label="Formato de Audio Preferido",
                type="select",
                description="Formato de salida al extraer pistas de audio.",
                default="mp3",
                options=["mp3", "m4a", "wav", "best"],
                required=False
            ),
            ExtensionConfigField(
                name="preferred_video_quality",
                label="Calidad de Vídeo",
                type="select",
                description="Resolución o calidad preferida para las descargas de vídeo.",
                default="best",
                options=["best", "1080p", "720p", "480p"],
                required=False
            ),
        ],
        # Specific triggers — avoiding locking generic bare words like "descarga" alone
        voice_triggers=[
            "descarga este video",
            "descarga este vídeo",
            "descargar este video",
            "descargar este vídeo",
            "descarga el video",
            "descarga el vídeo",
            "descargar el video",
            "descargar el vídeo",
            "descarga el audio de este video",
            "descarga el audio de este vídeo",
            "descargar el audio de este video",
            "descargar el audio de este vídeo",
            "descarga el audio de",
            "descargar el audio de",
            "descarga el audio",
            "descargar el audio",
            "descarga el video de",
            "descarga el vídeo de",
            "descargar el video de",
            "descargar el vídeo de",
            "descarga audio de youtube",
            "descargar audio de youtube",
            "descarga video de youtube",
            "descarga vídeo de youtube",
            "descargar video de youtube",
            "descargar vídeo de youtube",
            "descarga la música de",
            "descarga la musica de",
            "descargar la música de",
            "descargar la musica de",
            "descarga la canción de",
            "descarga la cancion de",
            "descargar la canción de",
            "descargar la cancion de",
            "yt-dlp",
            "yt-downloader",
            "youtube downloader"
        ]
    )

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        default_cfg = {
            "download_dir": str(Path.home() / "Downloads"),
            "music_dir": str(Path.home() / "Music"),
            "preferred_audio_format": "mp3",
            "preferred_video_quality": "best",
        }
        if config:
            default_cfg.update(config)
        super().__init__(default_cfg)
        self.enabled = True

    def is_configured(self) -> bool:
        # Zero external API keys required — works locally with yt-dlp
        return True

    @staticmethod
    def extract_url_from_text(text: str) -> Optional[str]:
        """
        Extracts HTTP/HTTPS/YouTube URLs from the input text.
        """
        # Match standard URLs
        url_match = re.search(r'(https?://[^\s<>"\']+)', text)
        if url_match:
            clean_url = url_match.group(1).rstrip('.,;!?)')
            return clean_url

        # Match youtu.be or youtube.com without scheme
        yt_match = re.search(r'\b((?:youtube\.com/watch\?v=|youtu\.be/)[a-zA-Z0-9_-]{11}(?:[^\s<>"\']*)?)', text)
        if yt_match:
            return f"https://{yt_match.group(1).rstrip('.,;!?)')}"

        return None

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        """
        Downloads a video or extracts its audio track based on parameters.
        """
        text = parameters.get("text") or parameters.get("query") or ""
        url = parameters.get("url") or self.extract_url_from_text(text)

        if not url:
            # If no URL is provided, bypass so we don't block general AI routing or other tools
            return {
                "success": False,
                "bypass": True,
                "message": "No se detectó un enlace o URL multimedia para descargar."
            }

        lower_text = text.lower()
        # Determine if user asked for audio extraction
        is_audio = parameters.get("is_audio")
        if is_audio is None:
            is_audio = any(w in lower_text for w in (
                "audio", "mp3", "m4a", "wav", "música", "musica", "canción", "cancion", "sonido", "pista"
            ))

        target_dir = Path(self.config.get("music_dir") if is_audio else self.config.get("download_dir", str(Path.home() / "Downloads")))
        target_dir.mkdir(parents=True, exist_ok=True)

        try:
            import yt_dlp
        except ImportError:
            return {
                "success": False,
                "message": "yt-dlp no está disponible en el entorno local. Por favor instala yt-dlp para habilitar descargas multimedia."
            }

        try:
            ydl_opts: Dict[str, Any] = {
                "outtmpl": str(target_dir / "%(title)s.%(ext)s"),
                "quiet": True,
                "no_warnings": True,
                "nocheckcertificate": True,
            }

            if is_audio:
                audio_fmt = self.config.get("preferred_audio_format", "mp3")
                ydl_opts["format"] = "bestaudio/best"
                # Postprocessing for audio conversion (gracefully works even if ffmpeg is missing)
                ydl_opts["postprocessors"] = [{
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": audio_fmt if audio_fmt != "best" else "mp3",
                    "preferredquality": "192",
                }]
            else:
                quality = self.config.get("preferred_video_quality", "best")
                if quality == "1080p":
                    ydl_opts["format"] = "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best"
                elif quality == "720p":
                    ydl_opts["format"] = "bestvideo[height<=720]+bestaudio/best[height<=720]/best"
                elif quality == "480p":
                    ydl_opts["format"] = "bestvideo[height<=480]+bestaudio/best[height<=480]/best"
                else:
                    ydl_opts["format"] = "bestvideo+bestaudio/best"

            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                title = info.get("title", "Archivo multimedia")
                uploader = info.get("uploader") or info.get("channel", "YouTube")
                duration = info.get("duration")

                # Determine saved filename
                filename = ydl.prepare_filename(info)
                if is_audio:
                    base, _ = os.path.splitext(filename)
                    # If ffmpeg converted to preferredcodec, check resulting file
                    audio_ext = self.config.get("preferred_audio_format", "mp3")
                    potential_audio = f"{base}.{audio_ext}"
                    if os.path.exists(potential_audio):
                        filename = potential_audio

            clean_filename = Path(filename).name
            media_type_label = "el audio" if is_audio else "el vídeo"
            folder_label = "Música" if is_audio else "Descargas"

            msg = f"He descargado {media_type_label} de «{title}» con éxito en tu carpeta de {folder_label} ({clean_filename})."

            return {
                "success": True,
                "message": msg,
                "media_type": "audio" if is_audio else "video",
                "title": title,
                "url": url,
                "uploader": uploader,
                "duration": duration,
                "file_path": str(filename),
                "filename": clean_filename,
                "directory": str(target_dir),
                "data": {
                    "media_type": "audio" if is_audio else "video",
                    "title": title,
                    "url": url,
                    "uploader": uploader,
                    "duration": duration,
                    "file_path": str(filename),
                    "filename": clean_filename,
                    "directory": str(target_dir),
                }
            }

        except Exception as e:
            logger.error(f"[MediaDownloader] Failed to download {url}: {e}")
            return {
                "success": False,
                "message": f"No se pudo completar la descarga del contenido multimedia: {str(e)[:150]}"
            }

    def test_connection(self) -> Dict[str, Any]:
        try:
            import yt_dlp
            version = getattr(yt_dlp, "__version__", getattr(getattr(yt_dlp, "version", None), "__version__", "listo"))
            return {
                "success": True,
                "message": f"Motor de descargas multimedia yt-dlp listo (versión: {version}). 100% local."
            }
        except ImportError:
            return {
                "success": False,
                "message": "yt-dlp no está instalado en el entorno."
            }

    def get_nlu_prompt_snippet(self) -> str:
        return (
            "- 'media_downloader': Descargar vídeos completos o extraer pistas de audio (MP3/M4A) desde enlaces de YouTube.\n"
            "  * Descargar vídeo: {\"action\": \"download_video\", \"url\": \"https://...\", \"is_audio\": false}\n"
            "  * Descargar audio: {\"action\": \"download_audio\", \"url\": \"https://...\", \"is_audio\": true}"
        )
