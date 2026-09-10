import unittest
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

from koko.core.macro_manager import Macro, MacroManager
from koko.nlu.syntactic_analyzer import SyntacticAnalyzer, SyntacticAnalysisResult
from koko.nlu.intent_parser import IntentParser
from koko.nlu.schemas import IntentType, ParsedIntent


class TestStrictMacroMatchingAndAutoUltra(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.storage_file = Path(self.temp_dir.name) / "test_macros.json"
        self.mgr = MacroManager(storage_path=str(self.storage_file))
        self.mgr.add_macro(
            name="club de las cuatro",
            triggers=["club de las cuatro", "el club de las 4"],
            commands=["abre discord", "pon el volumen al 50%"],
            description="Macro de ejemplo"
        )
        self.analyzer = SyntacticAnalyzer()

    def tearDown(self):
        self.temp_dir.cleanup()

    # ── 1. Strict Macro Matching Tests ────────────────────────────────────────

    def test_strict_macro_matching_rejects_partial_overlaps(self):
        """User input 'mp cuatro' or 'video en mp4' must NEVER trigger 'club de las cuatro'."""
        m_partial1 = self.mgr.match_trigger("mp cuatro")
        self.assertIsNone(m_partial1, "'mp cuatro' should not trigger macro 'club de las cuatro'")

        m_partial2 = self.mgr.match_trigger("video en mp4")
        self.assertIsNone(m_partial2, "'video en mp4' should not trigger macro 'club de las cuatro'")

        m_partial3 = self.mgr.match_trigger("son las cuatro")
        self.assertIsNone(m_partial3, "'son las cuatro' should not trigger macro 'club de las cuatro'")

        macro_obj = self.mgr.get_macro("club de las cuatro")
        self.assertIsNotNone(macro_obj)
        self.assertFalse(self.mgr.matches_query(macro_obj, "mp cuatro"))
        self.assertFalse(self.mgr.matches_query(macro_obj, "video en mp4"))

    def test_strict_macro_matching_accepts_exact_matches(self):
        """Exact triggers and natural execution phrasing must trigger the macro."""
        m_exact1 = self.mgr.match_trigger("club de las cuatro")
        self.assertIsNotNone(m_exact1)
        self.assertEqual(m_exact1.name, "club de las cuatro")

        m_exact2 = self.mgr.match_trigger("ejecuta club de las cuatro por favor")
        self.assertIsNotNone(m_exact2)
        self.assertEqual(m_exact2.name, "club de las cuatro")

        m_exact3 = self.mgr.match_trigger("inicia el macro club de las cuatro")
        self.assertIsNotNone(m_exact3)
        self.assertEqual(m_exact3.name, "club de las cuatro")

        macro_obj = self.mgr.get_macro("club de las cuatro")
        self.assertTrue(self.mgr.matches_query(macro_obj, "club de las cuatro"))
        self.assertTrue(self.mgr.matches_query(macro_obj, "activa club de las cuatro"))

    def test_intent_parser_rejects_llm_hallucinated_macro(self):
        """If the LLM falsely outputs macro_control for 'mp cuatro', IntentParser must reject it."""
        parser = IntentParser(macro_manager=self.mgr)
        # Mock LLM to return hallucinated macro_control
        parser._llm_classify_intent = MagicMock(return_value=ParsedIntent(
            intent=IntentType.MACRO_CONTROL,
            parameters={"action": "run", "name": "club de las cuatro"},
            confidence=0.95
        ))
        parser._llm_conversational_response = MagicMock(return_value="No entiendo la consulta.")

        result = parser.parse("mp cuatro", ultra_mode=False)
        self.assertNotEqual(result.intent, IntentType.MACRO_CONTROL, "Parser must discard false positive macro")
        self.assertEqual(result.intent, IntentType.GENERAL_CHAT)

    # ── 2. Syntactic Analyzer Tests ───────────────────────────────────────────

    def test_syntactic_analyzer_simple_commands(self):
        """Direct imperative commands should not be flagged as complex."""
        res1 = self.analyzer.analyze("abre Chrome")
        self.assertFalse(res1.should_auto_ultra)

        res2 = self.analyzer.analyze("sube el volumen al 50%")
        self.assertFalse(res2.should_auto_ultra)

        res3 = self.analyzer.analyze("pon música de Daft Punk")
        self.assertFalse(res3.should_auto_ultra)

    def test_syntactic_analyzer_subordinate_conditional(self):
        """Conditional sentences must trigger Auto-Ultra."""
        res = self.analyzer.analyze("si mañana llueve avísame a las 8 y abre la predicción del tiempo")
        self.assertTrue(res.should_auto_ultra)
        self.assertTrue(res.has_subordinate_clauses)
        self.assertIn("conditional", res.subordinate_markers)

    def test_syntactic_analyzer_subordinate_temporal(self):
        """Temporal subordinate structures must trigger Auto-Ultra."""
        res = self.analyzer.analyze("cuando termine la reunión abre el bloc de notas y guarda el resumen")
        self.assertTrue(res.should_auto_ultra)
        self.assertTrue(res.has_subordinate_clauses)
        self.assertIn("temporal", res.subordinate_markers)

    def test_syntactic_analyzer_informational_action_question(self):
        """Questions like '¿Por qué abre Chrome al iniciar?' must trigger Auto-Ultra."""
        res = self.analyzer.analyze("¿Por qué abre Chrome cada vez que enciendo el ordenador?")
        self.assertTrue(res.should_auto_ultra)
        self.assertTrue(res.has_ambiguous_action_verbs)

    def test_syntactic_analyzer_relative_clause_with_dependent_modifier(self):
        """Complex relative targets like 'abre el archivo que me mandó Juan por correo' must trigger Auto-Ultra."""
        res = self.analyzer.analyze("abre el archivo que me mandó Juan la semana pasada por correo")
        self.assertTrue(res.should_auto_ultra)
        self.assertTrue(res.has_ambiguous_action_verbs)

    def test_syntactic_analyzer_long_query(self):
        """Queries exceeding word and char thresholds must trigger Auto-Ultra."""
        long_q = "me gustaría que revisaras todos los archivos que tenemos en el directorio principal y me digas cuáles fueron modificados recientemente"
        res = self.analyzer.analyze(long_q)
        self.assertTrue(res.should_auto_ultra)

    # ── 3. IntentParser Auto-Ultra Integration Tests ─────────────────────────

    def test_intent_parser_auto_ultra_activation(self):
        """When auto_ultra is enabled, complex queries transparently invoke LLM classification."""
        parser = IntentParser(auto_ultra=True, macro_manager=self.mgr)
        parser._llm_classify_multi_intent = MagicMock(return_value=[
            ParsedIntent(intent=IntentType.SYSTEM_ACTION, parameters={"action": "open", "target": "Chrome"}, confidence=0.98),
            ParsedIntent(intent=IntentType.VOLUME_CONTROL, parameters={"action": "set", "level": 30}, confidence=0.98)
        ])

        complex_q = "cuando termine de compilar el proyecto, si no hay errores, abre Chrome y baja el volumen al 30%"
        results = parser.parse_intent_list(complex_q, ultra_mode=False)

        # Ensure _llm_classify_multi_intent was called due to Auto-Ultra
        parser._llm_classify_multi_intent.assert_called_once()
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0].intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(results[1].intent, IntentType.VOLUME_CONTROL)

    # ── 4. Dynamic Extension Prompt Injection Tests (Token Optimization) ────

    def test_dynamic_extension_prompt_empty_when_no_active_extensions(self):
        """When all extensions are disabled, active extensions prompt is empty and saves prompt tokens."""
        from koko.extensions.manager import ExtensionManager
        ext_mgr = ExtensionManager()
        for ext in ext_mgr._extensions.values():
            ext.enabled = False

        self.assertEqual(ext_mgr.get_active_extensions_prompt(), "")

        parser = IntentParser(extension_manager=ext_mgr, macro_manager=self.mgr)
        sys_prompt = parser._build_nlu_system_prompt()
        self.assertNotIn("EXTENSIONES Y SERVICIOS ACTIVADOS POR EL USUARIO", sys_prompt)
        self.assertNotIn("gmail_manager", sys_prompt)
        self.assertNotIn("notion_notes", sys_prompt)

    def test_dynamic_extension_prompt_injects_only_active_extensions(self):
        """Only enabled extensions are dynamically appended to the Ultra Mode system prompt."""
        from koko.extensions.manager import ExtensionManager
        ext_mgr = ExtensionManager()
        # Disable all first
        for ext in ext_mgr._extensions.values():
            ext.enabled = False

        # Enable only Gmail and Notion
        ext_mgr.toggle_extension("gmail_manager", True)
        ext_mgr.toggle_extension("notion_notes", True)

        active_prompt = ext_mgr.get_active_extensions_prompt()
        self.assertIn("EXTENSIONES Y SERVICIOS ACTIVADOS", active_prompt)
        self.assertIn("'email': Consultar, clasificar", active_prompt)
        self.assertIn("'notion_notes': Crear notas", active_prompt)
        self.assertNotIn("home_assistant", active_prompt)
        self.assertNotIn("custom_webhooks", active_prompt)

        parser = IntentParser(extension_manager=ext_mgr, macro_manager=self.mgr)
        sys_prompt = parser._build_nlu_system_prompt()
        self.assertIn("EXTENSIONES Y SERVICIOS ACTIVADOS", sys_prompt)
        self.assertIn("'email': Consultar, clasificar", sys_prompt)
        self.assertIn("'notion_notes': Crear notas", sys_prompt)
        self.assertNotIn("'home_assistant'", sys_prompt)
        self.assertNotIn("'custom_webhooks'", sys_prompt)

    def test_dynamic_extension_prompt_updates_on_toggle(self):
        """Toggling an extension on/off immediately reflects in the prompt."""
        from koko.extensions.manager import ExtensionManager
        ext_mgr = ExtensionManager()
        for ext in ext_mgr._extensions.values():
            ext.enabled = False

        parser = IntentParser(extension_manager=ext_mgr, macro_manager=self.mgr)

        # Initially no calendar in prompt
        self.assertNotIn("'calendar_agenda'", parser._build_nlu_system_prompt())

        # Enable calendar
        ext_mgr.toggle_extension("calendar_agenda", True)
        self.assertIn("'calendar_agenda': Consultar agenda", parser._build_nlu_system_prompt())

        # Disable calendar
        ext_mgr.toggle_extension("calendar_agenda", False)
        self.assertNotIn("'calendar_agenda'", parser._build_nlu_system_prompt())

    # ── 4. Contextual References & Session Auto-Ultra Tests ───────────────────

    def test_syntactic_analyzer_anaphoric_and_contextual_references(self):
        """Possessive anaphora and conversational continuations should trigger Auto-Ultra."""
        # Possessive anaphora
        res1 = self.analyzer.analyze("dime sus estadísticas de la última temporada")
        self.assertTrue(res1.should_auto_ultra, "'sus estadísticas...' must trigger Auto-Ultra")
        self.assertTrue(any("possessive_anaphora" in r for r in res1.reasons))

        # Conversational continuation
        res2 = self.analyzer.analyze("y dale una puntuación del 1 al 10")
        self.assertTrue(res2.should_auto_ultra, "'y dale una...' must trigger Auto-Ultra")
        self.assertTrue(any("elliptical_continuation" in r for r in res2.reasons))

        # Explicit session reference
        res3 = self.analyzer.analyze("como dijiste antes, explica cómo funciona")
        self.assertTrue(res3.should_auto_ultra, "'como dijiste antes...' must trigger Auto-Ultra")
        self.assertTrue(any("explicit_session_reference" in r for r in res3.reasons))

        # Pronoun reference
        res4 = self.analyzer.analyze("cuéntame más sobre él")
        self.assertTrue(res4.should_auto_ultra, "'sobre él' must trigger Auto-Ultra")
        self.assertTrue(any("pronoun_reference" in r for r in res4.reasons))

    def test_telemetry_intent_and_isolation_from_general_stats(self):
        """Explicit telemetry requests must map to SYSTEM_TELEMETRY, but external stats queries must not."""
        parser = IntentParser()
        
        # Explicit telemetry queries
        res_telemetry1 = parser._fast_pattern_match("dame la telemetría")
        self.assertIsNotNone(res_telemetry1)
        self.assertEqual(res_telemetry1.intent, IntentType.SYSTEM_TELEMETRY)

        res_telemetry2 = parser._fast_pattern_match("resumen de telemetría")
        self.assertIsNotNone(res_telemetry2)
        self.assertEqual(res_telemetry2.intent, IntentType.SYSTEM_TELEMETRY)

        # External stats queries must NOT be intercepted by fast pattern telemetry
        res_general = parser._fast_pattern_match("dime sus estadísticas de la última temporada y dale una puntuación")
        if res_general is not None:
            self.assertNotEqual(res_general.intent, IntentType.SYSTEM_TELEMETRY)


if __name__ == "__main__":
    unittest.main()

