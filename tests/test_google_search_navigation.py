import unittest
import os
import sys

# Ensure src/ is on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from koko.nlu.intent_parser import IntentParser
from koko.nlu.schemas import IntentType


class TestGoogleSearchNavigation(unittest.TestCase):

    def setUp(self):
        self.parser = IntentParser()

    def test_busca_en_google_claude(self):
        """'busca en google claude' must resolve to SYSTEM_ACTION opening google.com search URL."""
        res = self.parser.parse("busca en google claude")
        self.assertEqual(res.intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(res.parameters.get("action"), "open")
        self.assertIn("https://www.google.com/search?q=claude", res.parameters.get("target", ""))

    def test_busca_en_google_claude_sin_serper(self):
        """'busca en google claude sin serper' must clean modifier and open Google search."""
        res = self.parser.parse("busca en google claude sin serper")
        self.assertEqual(res.intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(res.parameters.get("action"), "open")
        self.assertIn("https://www.google.com/search?q=claude", res.parameters.get("target", ""))

    def test_googlea_python_tutorial(self):
        """'googlea python tutorial' must resolve to SYSTEM_ACTION opening Google search."""
        res = self.parser.parse("googlea python tutorial")
        self.assertEqual(res.intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(res.parameters.get("action"), "open")
        self.assertIn("https://www.google.com/search?q=python%20tutorial", res.parameters.get("target", ""))

    def test_investiga_novedades_claude(self):
        """'investiga sobre las novedades de claude' must resolve to WEB_RESEARCH for AI enrichment."""
        res = self.parser.parse("investiga sobre las novedades de claude")
        self.assertEqual(res.intent, IntentType.WEB_RESEARCH)


if __name__ == "__main__":
    unittest.main()
