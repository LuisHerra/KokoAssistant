import unittest
from unittest.mock import MagicMock, patch

from koko.nlu.intent_parser import IntentParser
from koko.nlu.schemas import IntentType, ParsedIntent
from koko.pipeline.orchestrator import KokoOrchestrator
from koko.tools.calculator_tool import CalculatorTool, safe_eval_math, calculate_percentage, convert_units, calculate_dates
from koko.tools.notes_tool import NotesTool
from koko.tools.media_control_tool import MediaControlTool
from koko.tools.registry import ToolRegistry
from koko.utils.context_budget import build_enriched_text, ContextSegment, _estimate_tokens, _truncate_to_tokens


class TestUltraPseudoAgentAndNewTools(unittest.TestCase):

    def setUp(self):
        self.parser = IntentParser(ultra_mode=False)

    # ── 1. Calculator Tool Tests ──────────────────────────────────────────────
    def test_calculator_math_evaluation(self):
        calc = CalculatorTool()
        res = calc.execute({"expression": "347 * 89", "type": "math"})
        self.assertTrue(res.success)
        self.assertEqual(res.data.get("result"), 30883)
        self.assertIn("30883", res.result_text)

        # Division and power
        self.assertEqual(safe_eval_math("100 / 4"), 25.0)
        self.assertEqual(safe_eval_math("2 ^ 8"), 256)

        # Spoken math
        self.assertEqual(safe_eval_math("15 mas 25"), 40)
        self.assertEqual(safe_eval_math("50 menos 15"), 35)

    def test_calculator_percentage(self):
        calc = CalculatorTool()
        res = calc.execute({"expression": "cuánto es el 15% de 340", "type": "percentage"})
        self.assertTrue(res.success)
        self.assertIn("51", res.result_text)

    def test_calculator_unit_conversion(self):
        calc = CalculatorTool()
        res = calc.execute({"expression": "convierte 5 millas a km", "type": "unit_conversion"})
        self.assertTrue(res.success)
        self.assertIn("kilómetros", res.result_text)

        res_temp = calc.execute({"expression": "100 celsius a fahrenheit", "type": "unit_conversion"})
        self.assertTrue(res_temp.success)
        self.assertIn("212.0°F", res_temp.result_text)

    def test_calculator_date_calculation(self):
        calc = CalculatorTool()
        res = calc.execute({"expression": "cuántos días hasta navidad", "type": "date"})
        self.assertTrue(res.success)
        self.assertIn("Navidad", res.result_text)

    # ── 2. Quick Notes Tool Tests ─────────────────────────────────────────────
    def test_notes_tool_crud(self):
        notes = NotesTool()
        # Clean existing
        notes.execute({"action": "delete", "text": "all"})

        # Add
        res_add = notes.execute({"action": "add", "text": "Revisar arquitectura ultra", "tag": "trabajo"})
        self.assertTrue(res_add.success)
        self.assertIn("Revisar arquitectura ultra", res_add.result_text)

        # List
        res_list = notes.execute({"action": "list"})
        self.assertTrue(res_list.success)
        self.assertIn("Revisar arquitectura ultra", res_list.result_text)

        # Search
        res_search = notes.execute({"action": "search", "query": "ultra"})
        self.assertTrue(res_search.success)
        self.assertIn("Revisar arquitectura ultra", res_search.result_text)

        # Clean up
        notes.execute({"action": "delete", "text": "all"})

    # ── 3. Media Control Tool Tests ───────────────────────────────────────────
    def test_media_control_tool_execution(self):
        media = MediaControlTool()
        res_pause = media.execute({"action": "pause"})
        self.assertTrue(res_pause.success)

        res_play = media.execute({"action": "play"})
        self.assertTrue(res_play.success)

    # ── 4. NLU Pattern Matching for New Intents ───────────────────────────────
    def test_nlu_calculator_heuristics(self):
        # Calculator math query
        res = self.parser.parse("cuánto es 347 por 89")
        self.assertEqual(res.intent, IntentType.CALCULATOR)
        self.assertEqual(res.parameters.get("type"), "math")

        # Calculator percentage
        res_pct = self.parser.parse("cuánto es el 15% de 340")
        self.assertEqual(res_pct.intent, IntentType.CALCULATOR)
        self.assertEqual(res_pct.parameters.get("type"), "percentage")

        # Calculator dates
        res_date = self.parser.parse("cuántos días faltan para navidad")
        self.assertEqual(res_date.intent, IntentType.CALCULATOR)
        self.assertEqual(res_date.parameters.get("type"), "date")

    def test_nlu_quick_notes_heuristics(self):
        res = self.parser.parse("toma nota: comprar leche y pan")
        self.assertEqual(res.intent, IntentType.NOTE_CONTROL)
        self.assertEqual(res.parameters.get("action"), "add")
        self.assertIn("comprar leche", res.parameters.get("text", ""))

        res_list = self.parser.parse("muestra mis notas")
        self.assertEqual(res_list.intent, IntentType.NOTE_CONTROL)
        self.assertEqual(res_list.parameters.get("action"), "list")

    # ── 5. Context Budget Manager Tests ───────────────────────────────────────
    def test_context_budget_assembly_and_truncation(self):
        q = ContextSegment(name="query", content="¿Cómo configuro la red?", required=True)
        clip = ContextSegment(name="clipboard", content="A" * 12000, label="[CLIPBOARD]") # 3000 tokens > 2000 limit
        sys_ctx = ContextSegment(name="system", content="Contexto sistema", label="[SYSTEM]")

        enriched = build_enriched_text([q, clip, sys_ctx], token_budget=1000)
        self.assertIn("¿Cómo configuro la red?", enriched)
        self.assertIn("[SYSTEM]", enriched)
        # Verify total estimated tokens within budget or bounded
        tokens = _estimate_tokens(enriched)
        self.assertLessEqual(tokens, 1200)

    # ── 6. Pseudo-Agent Clarification & Context Fusion Tests ──────────────────
    def test_orchestrator_pseudo_agent_clarification_popup(self):
        popup_mock = MagicMock()
        orchestrator = KokoOrchestrator(
            on_clarification_popup=popup_mock,
            play_audio=False
        )

        # Simulate NLU returning CLARIFICATION_NEEDED with a harmless inquiry
        clarif_intent = ParsedIntent(
            intent=IntentType.CLARIFICATION_NEEDED,
            parameters={
                "question": "¿De qué ciudad deseas conocer el pronóstico del tiempo?",
                "reason": "missing_location"
            },
            confidence=0.99
        )
        with patch.object(orchestrator.active_nlu_provider, "parse_intent_list", return_value=[clarif_intent]):
            res = orchestrator.process_user_input("qué tiempo hace")
            self.assertTrue(res.success)
            self.assertIn("¿De qué ciudad", res.result_text)
            self.assertTrue(res.data.get("clarification_pending"))
            popup_mock.assert_called_once_with("¿De qué ciudad deseas conocer el pronóstico del tiempo?")
            self.assertEqual(orchestrator._pending_clarification, "¿De qué ciudad deseas conocer el pronóstico del tiempo?")

        # Next turn: context fusion with safe weather query
        safe_weather_intent = ParsedIntent(
            intent=IntentType.GET_WEATHER,
            parameters={"type": "weather", "location": "Madrid"}
        )
        with patch.object(orchestrator.active_nlu_provider, "parse_intent_list", return_value=[safe_weather_intent]) as mock_nlu:
            orchestrator.process_user_input("en Madrid")
            # Verify the fused text passed to NLU
            fused_input = mock_nlu.call_args[0][0]
            self.assertIn("Pregunta anterior de Koko", fused_input)
            self.assertIn("en Madrid", fused_input)
            # Pending state reset
            self.assertIsNone(orchestrator._pending_clarification)


if __name__ == "__main__":
    unittest.main()
