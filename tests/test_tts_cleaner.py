import unittest
from koko.pipeline.orchestrator import clean_text_for_tts
from koko.providers.tts_provider import clean_tts_text


class TestTTSCleaner(unittest.TestCase):

    def test_clean_markdown_formatting(self):
        sample = (
            "**Resumen:** Tienes 58 correos.\n"
            "• Transavia: *Vuelo a París*\n"
            "- Google: [Ver detalles](https://google.com)\n"
            "Visita www.edreams.com para más info.\n"
            "```python\nprint('hello')\n```\n"
            "Usa el comando `git status`."
        )

        cleaned = clean_text_for_tts(sample)

        # Ensure markdown symbols are gone
        self.assertNotIn("*", cleaned)
        self.assertNotIn("•", cleaned)
        self.assertNotIn("```", cleaned)
        self.assertNotIn("`", cleaned)
        self.assertNotIn("https://", cleaned)
        self.assertNotIn("www.", cleaned)
        self.assertNotIn("[", cleaned)
        self.assertNotIn("]", cleaned)

        # Ensure legible text is preserved
        self.assertIn("Resumen:", cleaned)
        self.assertIn("Tienes 58 correos", cleaned)
        self.assertIn("Transavia: Vuelo a París", cleaned)
        self.assertIn("Ver detalles", cleaned)
        self.assertIn("git status", cleaned)

    def test_clean_tts_text_provider_matches(self):
        sample = "### Encabezado\n**Negrita** y *cursiva*, junto con ~~tachado~~ y <email_1>cuerpo</email_1>."
        cleaned = clean_tts_text(sample)

        self.assertNotIn("#", cleaned)
        self.assertNotIn("*", cleaned)
        self.assertNotIn("~", cleaned)
        self.assertNotIn("<email_1>", cleaned)
        self.assertNotIn("</email_1>", cleaned)
        self.assertIn("Encabezado", cleaned)
        self.assertIn("Negrita y cursiva", cleaned)
        self.assertIn("cuerpo", cleaned)


if __name__ == "__main__":
    unittest.main()
