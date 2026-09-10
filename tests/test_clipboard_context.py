import unittest
from unittest.mock import MagicMock, patch

from koko.tools.clipboard_context import (
    contains_selection_trigger,
    get_clipboard_text,
    capture_selection,
    SELECTED_TEXT_TRIGGERS,
)
from koko.pipeline.orchestrator import KokoOrchestrator
from koko.nlu.schemas import IntentType, ParsedIntent
from koko.tools.base import ToolResult


class TestClipboardContext(unittest.TestCase):
    """
    Test suite verifying highlighted text selection capture and clipboard deictic references.
    """

    # ── 1. Selection & Enclitic Trigger Detection ────────────────────────────
    def test_contains_selection_trigger_enclitic_verbs(self):
        # User says "resúmelo super breve" or "resumelo super breve"
        self.assertTrue(contains_selection_trigger("resumelo super breve"))
        self.assertTrue(contains_selection_trigger("resúmelo en una sola frase"))
        self.assertTrue(contains_selection_trigger("tradúcelo al inglés"))
        self.assertTrue(contains_selection_trigger("traducelo"))
        self.assertTrue(contains_selection_trigger("explícalo detalladamente"))
        self.assertTrue(contains_selection_trigger("corrígelo por favor"))
        self.assertTrue(contains_selection_trigger("analízalo"))
        self.assertTrue(contains_selection_trigger("léelo en voz alta"))
        self.assertTrue(contains_selection_trigger("reescríbelo mejor"))

    def test_contains_selection_trigger_phrases(self):
        self.assertTrue(contains_selection_trigger("resume este texto"))
        self.assertTrue(contains_selection_trigger("haz un resumen de lo seleccionado"))
        self.assertTrue(contains_selection_trigger("qué significa esto"))
        self.assertTrue(contains_selection_trigger("explica lo que está subrayado"))
        self.assertTrue(contains_selection_trigger("qué tengo en el portapapeles"))
        self.assertTrue(contains_selection_trigger("lee lo del portapapeles"))
        self.assertTrue(contains_selection_trigger("summarize this text"))
        self.assertTrue(contains_selection_trigger("translate the selected text"))

    def test_non_clipboard_queries_do_not_trigger(self):
        self.assertFalse(contains_selection_trigger("pon el volumen al 50%"))
        self.assertFalse(contains_selection_trigger("abre visual studio code"))
        self.assertFalse(contains_selection_trigger("qué hora es"))
        self.assertFalse(contains_selection_trigger("crea una alarma a las 8"))

    # ── 2. Clipboard Text Capture ────────────────────────────────────────────
    def test_capture_selection_fallback_to_clipboard(self):
        sample_text = "Python 3.13 introduce soporte para compilación JIT y eliminación del GIL experimental."
        with patch("koko.tools.clipboard_context.get_clipboard_text", return_value=sample_text):
            captured = capture_selection()
            self.assertEqual(captured, sample_text)

    # ── 3. Orchestrator Integration with Selection Context ────────────────────
    @patch("koko.pipeline.orchestrator.call_complex_layer")
    @patch("koko.pipeline.orchestrator.call_base_layer")
    @patch("koko.providers.ai_router.call_base_layer")
    @patch("koko.pipeline.orchestrator.capture_selection")
    def test_orchestrator_resumelo_with_selection_context(self, mock_capture, mock_prov_base, mock_orch_base, mock_orch_complex):
        sample_selected_text = "El telescopio James Webb ha detectado las galaxias más antiguas jamás observadas en el universo temprano."
        mock_capture.return_value = sample_selected_text
        mock_prov_base.return_value = "El James Webb descubrió las galaxias más antiguas del universo."
        mock_orch_base.return_value = "El James Webb descubrió las galaxias más antiguas del universo."
        mock_orch_complex.return_value = "El James Webb descubrió las galaxias más antiguas del universo."

        orchestrator = KokoOrchestrator(play_audio=False)
        result = orchestrator.process_user_input("resumelo super breve")

        self.assertTrue(result.success)
        # Verify AI layer (either base or complex) was called with enriched text containing the selected content
        self.assertTrue(mock_orch_base.called or mock_orch_complex.called or mock_prov_base.called)
        all_calls = [str(call) for call in mock_orch_base.call_args_list + mock_orch_complex.call_args_list + mock_prov_base.call_args_list]
        enriched_call_found = any(sample_selected_text in c and "[Texto seleccionado / en el portapapeles]:" in c for c in all_calls)
        self.assertTrue(enriched_call_found, f"Expected selection context in AI calls, got: {all_calls}")





if __name__ == "__main__":
    unittest.main()
