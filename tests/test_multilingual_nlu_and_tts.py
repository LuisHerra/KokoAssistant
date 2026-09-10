import unittest

from koko.utils.lang_detect import detect_language
from koko.providers.ai_router import get_system_prompt
from koko.providers.tts_provider import adapt_voice_to_language


class TestMultilingualNluAndTts(unittest.TestCase):
    def test_french_stock_query_detection(self):
        """French stock query reported by user must be identified as French ('fr')."""
        query = "Ça va bien que tu peux me dire les valeurs de l'action des nvidia ?"
        lang = detect_language(query)
        self.assertEqual(lang, "fr", f"Expected 'fr', got '{lang}' for French query")

    def test_multilingual_detection_various_languages(self):
        """German, Italian, Portuguese, Catalan, English, and Spanish should be correctly identified."""
        self.assertEqual(detect_language("Kannst du mir bitte den Preis der Nvidia Aktie sagen?"), "de")
        self.assertEqual(detect_language("Puoi dirmi il valore delle azioni di Nvidia per favore?"), "it")
        self.assertEqual(detect_language("Você pode me dizer o preço das ações da Nvidia?"), "pt")
        self.assertEqual(detect_language("Pots dir-me el valor de les accions de Nvidia si us plau?"), "ca")
        self.assertEqual(detect_language("Can you tell me the current price of Nvidia stock?"), "en")
        self.assertEqual(detect_language("¿Me puedes decir el precio de la acción de Nvidia?"), "es")

    def test_french_system_prompt_generation(self):
        """System prompt for French must contain French instructions."""
        prompt_concise = get_system_prompt(verbosity="concise", mode="base", lang="fr")
        self.assertIn("français", prompt_concise.lower())
        self.assertIn("émoticônes", prompt_concise.lower())

        prompt_complex = get_system_prompt(verbosity="detailed", mode="complex", lang="fr")
        self.assertIn("français", prompt_complex.lower())

    def test_tts_voice_adaptation_for_french_text(self):
        """TTS voice should adapt to high-quality French voice when text is in French."""
        french_text = "Voici les valeurs actuelles de l'action NVIDIA (NVDA) : prix actuel 217.55 USD."

        # Spanish male voice -> French male voice
        adapted_male = adapt_voice_to_language("es-ES-AlvaroNeural", french_text)
        self.assertEqual(adapted_male, "fr-FR-HenriNeural")

        # Spanish female voice -> French female voice
        adapted_female = adapt_voice_to_language("es-ES-ElviraNeural", french_text)
        self.assertEqual(adapted_female, "fr-FR-DeniseNeural")

        # True Multilingual voice -> Preserved
        adapted_multi = adapt_voice_to_language("en-US-BrianMultilingualNeural", french_text)
        self.assertEqual(adapted_multi, "en-US-BrianMultilingualNeural")


if __name__ == "__main__":
    unittest.main()
