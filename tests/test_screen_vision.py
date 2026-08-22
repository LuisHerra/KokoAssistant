import unittest
import os
import sys
from unittest.mock import patch, MagicMock
from PIL import Image

# Ensure src/ is on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from koko.tools.screen_vision_tool import ScreenVisionTool, optimize_image_for_vision
from koko.nlu.intent_parser import IntentParser
from koko.nlu.schemas import IntentType


class TestScreenVision(unittest.TestCase):

    def setUp(self):
        self.parser = IntentParser()
        self.tool = ScreenVisionTool(gemini_api_key="dummy_key_for_test")

    def test_screen_vision_intent_parsing(self):
        """Test that natural language phrases for screen vision parse to IntentType.SCREEN_VISION."""
        test_queries = [
            ("koko mira mi pantalla y dime qué ves", "mira mi pantalla y dime qué ves"),
            ("qué hay en mi pantalla", "qué hay en mi pantalla"),
            ("explica este error en pantalla", "explica este error en pantalla"),
            ("lee lo que hay en pantalla", "lee lo que hay en pantalla"),
            ("look at my screen and tell me what is there", "look at my screen and tell me what is there"),
            ("qué error tengo en pantalla", "qué error tengo en pantalla"),
        ]

        for query, expected_sub in test_queries:
            intents = self.parser.parse_intent_list(query)
            self.assertEqual(intents[0].intent, IntentType.SCREEN_VISION, f"Failed for query: {query}")
            self.assertIn("query", intents[0].parameters)

    def test_optimize_image_for_vision(self):
        """Test that images are converted to valid base64 JPEG format."""
        dummy_img = Image.new("RGB", (1920, 1080), color=(100, 150, 200))
        b64_str = optimize_image_for_vision(dummy_img, max_dim=1280)
        self.assertIsInstance(b64_str, str)
        self.assertTrue(len(b64_str) > 100)

    @patch("koko.tools.screen_vision_tool.capture_screen_image")
    @patch("koko.tools.screen_vision_tool._session.post")
    def test_screen_vision_execution_success(self, mock_post, mock_capture):
        """Test ScreenVisionTool execution with mocked capture and Gemini API response."""
        dummy_img = Image.new("RGB", (400, 300), color=(50, 50, 50))
        mock_capture.return_value = dummy_img

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": "En tu pantalla veo el editor VS Code con el archivo screen_vision_tool.py abierto."}
                        ]
                    }
                }
            ]
        }
        mock_post.return_value = mock_resp

        result = self.tool.execute({"query": "¿Qué hay en mi pantalla?", "lang": "es"})
        self.assertTrue(result.success)
        self.assertIn("VS Code", result.result_text)
        self.assertIn("dimensions", result.data)

    @patch("koko.tools.screen_vision_tool.capture_screen_image")
    @patch("koko.tools.web_research.search")
    @patch("koko.tools.screen_vision_tool.ScreenVisionTool._query_gemini_vision")
    def test_screen_vision_with_web_search(self, mock_gemini, mock_web_search, mock_capture):
        """Test that asking to search web about on-screen person extracts entity and searches Serper."""
        dummy_img = Image.new("RGB", (400, 300), color=(50, 50, 50))
        mock_capture.return_value = dummy_img
        self.tool.serper_api_key = "dummy_serper_key"

        # 1st call extracts entity, 2nd call generates final synthesized response
        mock_gemini.side_effect = [
            "José Javier Martínez Herráiz Universidad de Alcalá",
            "Estás viendo a José Javier Martínez Herráiz, Delegado del Rector para la Seguridad de la Información en la Universidad de Alcalá."
        ]
        mock_web_search.return_value = {
            "success": True,
            "organic": [{"title": "José Javier Martínez", "snippet": "Delegado del Rector Universidad de Alcalá", "link": "https://uah.es"}]
        }

        result = self.tool.execute({"query": "Mira mi pantalla y busca información en internet acerca de quién es este señor", "lang": "es"})
        self.assertTrue(result.success)
        self.assertIn("José Javier Martínez Herráiz", result.result_text)
        self.assertTrue(result.data.get("search_enriched"))
        mock_web_search.assert_called_once()


if __name__ == "__main__":
    unittest.main()
