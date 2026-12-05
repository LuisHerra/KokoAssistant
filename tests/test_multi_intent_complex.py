import unittest
from unittest.mock import MagicMock, patch

from koko.nlu.intent_parser import IntentParser
from koko.nlu.schemas import IntentType, ParsedIntent
from koko.pipeline.orchestrator import KokoOrchestrator
from koko.tools.base import ToolResult


class TestComplexMultiIntent(unittest.TestCase):
    """
    Test suite verifying detection and execution of complex multi-intent,
    multi-clause, shared-verb and subordinate requests in both Base Mode and Ultra Mode.
    """

    def setUp(self):
        self.parser = IntentParser(ultra_mode=False)

    # ── 1. Base Mode: Sequential Markers (Primero, Luego, Después, Por último) ─
    def test_base_mode_4_clauses_temporal_sequencers(self):
        query = "Primero pon el volumen al 60%, luego abre Visual Studio Code, después crea una alarma a las 8 de la mañana y dime qué tiempo hace en Barcelona"
        intents = self.parser.parse_intent_list(query)

        self.assertEqual(len(intents), 4)
        
        # Clause 0: Volume control
        self.assertEqual(intents[0].intent, IntentType.VOLUME_CONTROL)
        self.assertEqual(intents[0].parameters.get("action"), "set")
        self.assertEqual(intents[0].parameters.get("level"), 60)
        self.assertEqual(intents[0].id, 0)

        # Clause 1: System action (open app)
        self.assertEqual(intents[1].intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(intents[1].parameters.get("action"), "open")
        self.assertIn("visual studio code", intents[1].parameters.get("target", "").lower())
        self.assertEqual(intents[1].id, 1)

        # Clause 2: Timer / Alarm
        self.assertEqual(intents[2].intent, IntentType.TIMER_ALARM)
        self.assertEqual(intents[2].parameters.get("type"), "alarm")
        self.assertEqual(intents[2].id, 2)

        # Clause 3: Weather
        self.assertEqual(intents[3].intent, IntentType.GET_WEATHER)
        self.assertEqual(intents[3].parameters.get("type"), "weather")
        self.assertEqual(intents[3].parameters.get("location"), "Barcelona")
        self.assertEqual(intents[3].id, 3)

    # ── 2. Base Mode: Shared-Verb Unfolding (Elisión de verbos compartidos) ──
    def test_base_mode_shared_verb_open_multiple_apps(self):
        query = "Abre Chrome, Discord y la carpeta de descargas"
        intents = self.parser.parse_intent_list(query)

        self.assertEqual(len(intents), 3)
        self.assertEqual(intents[0].intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(intents[0].parameters.get("action"), "open")
        self.assertEqual(intents[0].parameters.get("target").lower(), "chrome")

        self.assertEqual(intents[1].intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(intents[1].parameters.get("action"), "open")
        self.assertEqual(intents[1].parameters.get("target").lower(), "discord")

        self.assertEqual(intents[2].intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(intents[2].parameters.get("action"), "open")
        self.assertIn("descargas", intents[2].parameters.get("target", "").lower())


    def test_base_mode_shared_verb_delete_multiple_files(self):
        query = "Elimina temp1.txt, temp2.txt y cache.log"
        intents = self.parser.parse_intent_list(query)

        self.assertEqual(len(intents), 3)
        self.assertEqual(intents[0].intent, IntentType.FILE_OPS)
        self.assertEqual(intents[0].parameters.get("action"), "delete")
        self.assertEqual(intents[0].parameters.get("target"), "temp1.txt")

        self.assertEqual(intents[1].intent, IntentType.FILE_OPS)
        self.assertEqual(intents[1].parameters.get("action"), "delete")
        self.assertEqual(intents[1].parameters.get("target"), "temp2.txt")

        self.assertEqual(intents[2].intent, IntentType.FILE_OPS)
        self.assertEqual(intents[2].parameters.get("action"), "delete")
        self.assertEqual(intents[2].parameters.get("target"), "cache.log")

    # ── 3. Base Mode: Conversational Preambles + Mixed Tool Control (4/5 Clauses) ─
    def test_base_mode_5_clauses_mixed_conversation_tools(self):
        query = "Hola Koko, silencia el audio, activa el modo gaming, abre Spotify y ponlo en pausa"
        intents = self.parser.parse_intent_list(query)

        self.assertEqual(len(intents), 4)
        self.assertEqual(intents[0].intent, IntentType.VOLUME_CONTROL)
        self.assertEqual(intents[0].parameters.get("action"), "mute")

        self.assertEqual(intents[1].intent, IntentType.GAMING_MODE_TOGGLE)
        self.assertTrue(intents[1].parameters.get("enabled"))

        self.assertEqual(intents[2].intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(intents[2].parameters.get("action"), "open")
        self.assertEqual(intents[2].parameters.get("target").lower(), "spotify")


        self.assertEqual(intents[3].intent, IntentType.SPOTIFY_CONTROL)
        self.assertEqual(intents[3].parameters.get("action"), "pause")

    # ── 4. Base Mode: Subordinate Data Piping (File Read -> WhatsApp) ─────────
    def test_base_mode_subordinate_file_read_whatsapp_piping(self):
        query = "Lee el archivo notas.txt y mándalo por WhatsApp a Carlos diciendo su contenido"
        intents = self.parser.parse_intent_list(query)

        self.assertEqual(len(intents), 2)
        self.assertEqual(intents[0].intent, IntentType.FILE_OPS)
        self.assertEqual(intents[0].parameters.get("action"), "read")
        self.assertEqual(intents[0].parameters.get("target"), "notas.txt")

        self.assertEqual(intents[1].intent, IntentType.WHATSAPP)
        self.assertEqual(intents[1].parameters.get("contact"), "Carlos")
        self.assertEqual(intents[1].depends_on, 0)
        self.assertIsNotNone(intents[1].input_binding)
        self.assertEqual(intents[1].input_binding.get("message"), "$output")

    # ── 5. Base Mode: Subordinate Questions (Cooperative) ─────────────────────
    def test_base_mode_cooperative_questions(self):
        query = "Quién fue Alan Turing y en qué año nació?"
        intents = self.parser.parse_intent_list(query)

        self.assertEqual(len(intents), 2)
        self.assertEqual(intents[1].depends_on, 0)
        self.assertTrue(intents[1].cooperative)

    # ── 6. Ultra Mode: Multi-Intent Parsing with Dependencies ────────────────
    def test_ultra_mode_multi_intent_parsing_array_format(self):
        ultra_parser = IntentParser(ultra_mode=True)
        sample_llm_json = """
        [
          {"id": 0, "intent": "volume_control", "parameters": {"action": "set", "level": 70}, "confidence": 0.99},
          {"id": 1, "intent": "system_action", "parameters": {"action": "open", "target": "Discord"}, "confidence": 0.98},
          {"id": 2, "intent": "file_ops", "parameters": {"action": "read", "target": "report.pdf"}, "confidence": 0.97},
          {"id": 3, "intent": "whatsapp", "parameters": {"contact": "Laura", "message": "$output"}, "confidence": 0.95, "depends_on": 2, "input_binding": {"message": "$output"}}
        ]
        """
        with patch.object(ultra_parser, "_llm_classify_intent") as mock_classify:
            mock_classify.return_value = ultra_parser._parse_llm_json_response(sample_llm_json)
            results = ultra_parser.parse_intent_list("dummy query", ultra_mode=True)

            self.assertEqual(len(results), 4)
            self.assertEqual(results[0].intent, IntentType.VOLUME_CONTROL)
            self.assertEqual(results[1].intent, IntentType.SYSTEM_ACTION)
            self.assertEqual(results[2].intent, IntentType.FILE_OPS)
            self.assertEqual(results[3].intent, IntentType.WHATSAPP)
            self.assertEqual(results[3].depends_on, 2)
            self.assertEqual(results[3].input_binding, {"message": "$output"})

    def test_ultra_mode_wrapped_object_resilience(self):
        ultra_parser = IntentParser(ultra_mode=True)
        wrapped_json = """
        ```json
        {
          "intents": [
            {"id": 0, "intent": "system_action", "parameters": {"action": "open", "target": "Chrome"}},
            {"id": 1, "intent": "get_weather", "parameters": {"type": "weather", "location": "Madrid"}}
          ]
        }
        ```
        """
        parsed = ultra_parser._parse_llm_json_response(wrapped_json)
        self.assertIsInstance(parsed, list)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0].intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(parsed[1].intent, IntentType.GET_WEATHER)

    # ── 7. Orchestrator: Dependency-Aware Pipeline Execution ─────────────────
    def test_orchestrator_dependency_data_binding_execution(self):
        orchestrator = KokoOrchestrator(play_audio=False, on_confirm_action=lambda info: True)  # Phase 0: user approves

        def mock_dispatch(parsed_intent):
            if parsed_intent.intent == IntentType.FILE_OPS:
                return ToolResult(success=True, result_text="Contenido secreto del archivo notas.txt", data={"path": "notas.txt"})
            elif parsed_intent.intent == IntentType.WHATSAPP:
                contact = parsed_intent.parameters.get("contact")
                msg = parsed_intent.parameters.get("message")
                return ToolResult(success=True, result_text=f"WhatsApp enviado a {contact} con texto: '{msg}'")
            return ToolResult(success=True, result_text="OK")

        orchestrator.tool_registry.dispatch = MagicMock(side_effect=mock_dispatch)

        i1 = ParsedIntent(id=0, intent=IntentType.FILE_OPS, parameters={"action": "read", "target": "notas.txt"})
        i2 = ParsedIntent(id=1, intent=IntentType.WHATSAPP, parameters={"contact": "Ana"}, depends_on=0, input_binding={"message": "$output"})

        orchestrator.active_nlu_provider.parse_intent_list = MagicMock(return_value=[i1, i2])

        result = orchestrator.process_user_input("Lee notas.txt y mándalo a Ana por WhatsApp")
        self.assertTrue(result.success)
        self.assertIn("Contenido secreto del archivo notas.txt", result.result_text)
        self.assertIn("WhatsApp enviado a Ana", result.result_text)


    # ── 8. Base Mode: Enumerations (1. ... 2. ... 3. ...) ───────────────────
    def test_base_mode_enumerations(self):
        query = "1. Abre Chrome 2. Pon el volumen al 80 3. Dime qué hora es"
        intents = self.parser.parse_intent_list(query)

        self.assertEqual(len(intents), 3)
        self.assertEqual(intents[0].intent, IntentType.SYSTEM_ACTION)
        self.assertEqual(intents[1].intent, IntentType.VOLUME_CONTROL)
        self.assertEqual(intents[1].parameters.get("level"), 80)
        self.assertEqual(intents[2].intent, IntentType.GET_WEATHER)
        self.assertEqual(intents[2].parameters.get("type"), "time")

    # ── 9. Base Mode: Git + File Ops + WhatsApp ──────────────────────────────
    def test_base_mode_git_file_ops_whatsapp(self):
        query = "Revisa el estado de git, haz copia de notas.txt a backup.txt y mándale un WhatsApp a Carlos diciendo: ya está listo el repo"
        intents = self.parser.parse_intent_list(query)

        self.assertEqual(len(intents), 3)
        self.assertEqual(intents[0].intent, IntentType.GIT_CONTROL)
        self.assertEqual(intents[0].parameters.get("command"), "status")

        self.assertEqual(intents[1].intent, IntentType.FILE_OPS)
        self.assertEqual(intents[1].parameters.get("action"), "copy")
        self.assertEqual(intents[1].parameters.get("source"), "notas.txt")
        self.assertEqual(intents[1].parameters.get("destination"), "backup.txt")

        self.assertEqual(intents[2].intent, IntentType.WHATSAPP)
        self.assertEqual(intents[2].parameters.get("contact"), "Carlos")
        self.assertIn("ya está listo el repo", intents[2].parameters.get("message", ""))

    # ── 11. Base Mode: Summarize + Save in New Text Document ────────────────
    def test_base_mode_summarize_and_save_new_document(self):
        query = "Resume esto y quiero que me lo añadas y lo pongas en un nuevo documento de texto y lo guardes: Este es un texto largo sobre arquitectura."
        intents = self.parser.parse_intent_list(query)

        self.assertEqual(len(intents), 2)
        self.assertEqual(intents[0].intent, IntentType.GENERAL_CHAT)
        self.assertIn("este es un texto largo", intents[0].parameters.get("query", "").lower())

        self.assertEqual(intents[1].intent, IntentType.FILE_OPS)
        self.assertIn(intents[1].parameters.get("action"), ("write", "create", "save"))
        self.assertEqual(intents[1].depends_on, 0)
        self.assertEqual(intents[1].parameters.get("content"), "$output")

    # ── 12. FileOpsTool: Direct Write and Creation Execution ─────────────────
    def test_file_ops_tool_write_and_create_file(self):
        import tempfile
        import os
        from koko.tools.file_ops_tool import FileOpsTool

        with tempfile.TemporaryDirectory() as tmpdir:
            tool = FileOpsTool()
            res = tool.execute({
                "action": "write",
                "target": "resumen_test.txt",
                "content": "Resumen generado con éxito por Koko Assistant.",
                "folder_hint": tmpdir
            })

            self.assertTrue(res.success)
            created_path = res.data.get("path")
            self.assertTrue(os.path.exists(created_path))
            with open(created_path, "r", encoding="utf-8") as f:
                saved_text = f.read()
            self.assertEqual(saved_text, "Resumen generado con éxito por Koko Assistant.")

    # ── 13. Orchestrator End-to-End: Summary to File Data Piping ─────────────
    def test_orchestrator_summary_to_file_piping(self):
        import tempfile
        import os
        from koko.pipeline.orchestrator import KokoOrchestrator

        with tempfile.TemporaryDirectory() as tmpdir:
            orch = KokoOrchestrator(play_audio=False)
            
            # Mock LLM generation for stage 0
            with patch("koko.providers.ai_router.call_base_layer", return_value="Este es el resumen sintetizado del documento."):
                with patch("koko.providers.ai_router.call_complex_layer", return_value="Este es el resumen sintetizado del documento."):
                    with patch("koko.pipeline.orchestrator.call_base_layer", return_value="Este es el resumen sintetizado del documento."):
                        with patch("koko.pipeline.orchestrator.call_complex_layer", return_value="Este es el resumen sintetizado del documento."):
                            query = f"Resume esto y guárdalo en un archivo de texto llamado resumen.txt en {tmpdir}: Texto original de prueba."
                            res = orch.process_user_input(query)

                            self.assertTrue(res.success)
                            expected_file = os.path.join(tmpdir, "resumen.txt")
                            self.assertTrue(os.path.exists(expected_file))
                            with open(expected_file, "r", encoding="utf-8") as f:
                                content = f.read()
                            self.assertEqual(content, "Este es el resumen sintetizado del documento.")





if __name__ == "__main__":
    unittest.main()


