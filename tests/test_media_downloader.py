import unittest
from unittest.mock import patch, MagicMock
from pathlib import Path
import sys

if "yt_dlp" not in sys.modules:
    sys.modules["yt_dlp"] = MagicMock()

from koko.extensions.media_downloader import MediaDownloaderExtension
from koko.extensions.manager import ExtensionManager


class TestMediaDownloaderExtension(unittest.TestCase):
    def setUp(self):
        self.ext = MediaDownloaderExtension()

    def test_extension_metadata(self):
        self.assertEqual(self.ext.id, "media_downloader")
        self.assertTrue(self.ext.enabled)
        self.assertTrue(self.ext.is_configured())
        # Check that generic "descarga" alone is NOT a voice trigger
        self.assertNotIn("descarga", self.ext.metadata.voice_triggers)
        self.assertNotIn("descargar", self.ext.metadata.voice_triggers)
        # Check specific triggers are present
        self.assertIn("descarga este video", self.ext.metadata.voice_triggers)
        self.assertIn("descarga el audio de este video", self.ext.metadata.voice_triggers)

    def test_url_extraction(self):
        url1 = self.ext.extract_url_from_text("descarga este video https://www.youtube.com/watch?v=5RQiMbJMtnc")
        self.assertEqual(url1, "https://www.youtube.com/watch?v=5RQiMbJMtnc")

        url2 = self.ext.extract_url_from_text("descarga el audio de este video https://youtu.be/5RQiMbJMtnc")
        self.assertEqual(url2, "https://youtu.be/5RQiMbJMtnc")

        url3 = self.ext.extract_url_from_text("descarga la canción https://www.youtube.com/watch?v=dQw4w9WgXcQ.")
        self.assertEqual(url3, "https://www.youtube.com/watch?v=dQw4w9WgXcQ")

        url_none = self.ext.extract_url_from_text("descarga una receta de cocina")
        self.assertIsNone(url_none)

    def test_bypass_when_no_url(self):
        res = self.ext.execute_action("descarga este video", {"text": "descarga este video sin enlace"})
        self.assertFalse(res.get("success"))
        self.assertTrue(res.get("bypass"))

    @patch("yt_dlp.YoutubeDL")
    def test_download_video_mocked(self, mock_ydl_class):
        mock_ydl = MagicMock()
        mock_ydl_class.return_value.__enter__.return_value = mock_ydl
        mock_ydl.extract_info.return_value = {
            "title": "Koko Tech Demo",
            "uploader": "Koko Team",
            "duration": 180,
            "ext": "mp4",
        }
        mock_ydl.prepare_filename.return_value = "D:\\Downloads\\Koko Tech Demo.mp4"

        res = self.ext.execute_action(
            "descarga este video",
            {"text": "descarga este video https://www.youtube.com/watch?v=5RQiMbJMtnc"}
        )
        self.assertTrue(res.get("success"))
        self.assertEqual(res.get("media_type"), "video")
        self.assertEqual(res.get("title"), "Koko Tech Demo")
        self.assertIn("Descargas", res.get("message"))

    @patch("yt_dlp.YoutubeDL")
    def test_download_audio_mocked(self, mock_ydl_class):
        mock_ydl = MagicMock()
        mock_ydl_class.return_value.__enter__.return_value = mock_ydl
        mock_ydl.extract_info.return_value = {
            "title": "Relaxing Lo-Fi Beat",
            "uploader": "Chill Hop",
            "duration": 240,
            "ext": "webm",
        }
        mock_ydl.prepare_filename.return_value = "D:\\Music\\Relaxing Lo-Fi Beat.webm"

        res = self.ext.execute_action(
            "descarga el audio de este video",
            {"text": "descarga el audio de este video https://www.youtube.com/watch?v=5RQiMbJMtnc"}
        )
        self.assertTrue(res.get("success"))
        self.assertEqual(res.get("media_type"), "audio")
        self.assertEqual(res.get("title"), "Relaxing Lo-Fi Beat")
        self.assertIn("Música", res.get("message"))

    def test_extension_manager_trigger_disambiguation(self):
        em = ExtensionManager()
        em.toggle_extension("media_downloader", True)

        # Should match when URL is present
        match1 = em.find_extension_for_trigger("descarga este video https://www.youtube.com/watch?v=5RQiMbJMtnc")
        self.assertIsNotNone(match1)
        self.assertEqual(match1[0].id, "media_downloader")

        match2 = em.find_extension_for_trigger("descarga el audio de este video https://youtu.be/5RQiMbJMtnc")
        self.assertIsNotNone(match2)
        self.assertEqual(match2[0].id, "media_downloader")

        # Should NOT match when it's a general request with no URL
        match_general = em.find_extension_for_trigger("descarga la última actualización de windows")
        self.assertIsNone(match_general)


if __name__ == "__main__":
    unittest.main()
