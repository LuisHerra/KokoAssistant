import unittest
from unittest.mock import MagicMock, patch

from koko.nlu.intent_parser import IntentParser
from koko.nlu.schemas import IntentType, ParsedIntent
from koko.pipeline.orchestrator import KokoOrchestrator


class TestUltraMode(unittest.TestCase):
    def setUp(self):
        self.parser = IntentParser(ultra_mode=False)

    def test_ultra_mode_toggle_intent_detection(self):
        # Enable commands
        t1 = self.parser.parse("activa el modo ultra")
        self.assertEqual(t1.intent, IntentType.ULTRA_MODE_TOGGLE)
        self.assertTrue(t1.parameters.get("enabled"))

        t2 = self.parser.parse("pon modo ultra")
        self.assertEqual(t2.intent, IntentType.ULTRA_MODE_TOGGLE)
        self.assertTrue(t2.parameters.get("enabled"))

        t3 = self.parser.parse("cambia a modo ultra")
        self.assertEqual(t3.intent, IntentType.ULTRA_MODE_TOGGLE)
        self.assertTrue(t3.parameters.get("enabled"))

        # Disable commands
        t4 = self.parser.parse("desactiva el modo ultra")
        self.assertEqual(t4.intent, IntentType.ULTRA_MODE_TOGGLE)
        self.assertFalse(t4.parameters.get("enabled"))

        t5 = self.parser.parse("vuelve al modo normal")
        self.assertEqual(t5.intent, IntentType.ULTRA_MODE_TOGGLE)
        self.assertFalse(t5.parameters.get("enabled"))

    def test_ultra_mode_bypasses_fast_pattern_matching(self):
        # Normal mode uses fast pattern matching: "pon el volumen al 50%" returns VOLUME_CONTROL directly
        fast_parser = IntentParser(ultra_mode=False)
        res_normal = fast_parser.parse("pon el volumen al 50%")
        self.assertEqual(res_normal.intent, IntentType.VOLUME_CONTROL)

        # In Ultra Mode, _fast_pattern_match is bypassed and _llm_classify_intent is invoked
        ultra_parser = IntentParser(ultra_mode=True)
        with patch.object(ultra_parser, "_fast_pattern_match") as mock_fast, \
             patch.object(ultra_parser, "_llm_classify_intent") as mock_llm:
            mock_llm.return_value = ParsedIntent(
                intent=IntentType.VOLUME_CONTROL,
                parameters={"action": "set", "level": 50},
                confidence=0.99
            )

            res_ultra = ultra_parser.parse("pon el volumen al 50%")
            # Verify fast pattern match was NOT called
            mock_fast.assert_not_called()
            # Verify LLM classifier was called
            mock_llm.assert_called_once()
            self.assertEqual(res_ultra.intent, IntentType.VOLUME_CONTROL)

    def test_orchestrator_ultra_mode_toggle(self):
        orchestrator = KokoOrchestrator(play_audio=False)
        self.assertFalse(orchestrator.ultra_mode)

        # Toggle on
        new_state = orchestrator.toggle_ultra_mode(True)
        self.assertTrue(new_state)
        self.assertTrue(orchestrator.ultra_mode)

        # Process toggle off command
        res = orchestrator.process_user_input("desactiva el modo ultra")
        self.assertTrue(res.success)
        self.assertFalse(orchestrator.ultra_mode)
        self.assertIn("desactivado", res.result_text.lower())

    def test_ultra_mode_email_and_camera_subordination(self):
        ultra_parser = IntentParser(ultra_mode=True)
        llm_response = [
            ParsedIntent(id=0, intent=IntentType.CAMERA, parameters={"action": "photo"}, confidence=0.98),
            ParsedIntent(id=1, intent=IntentType.EMAIL, parameters={"action": "send", "to": "juan@gmail.com"}, confidence=0.98, depends_on=0, input_binding={"attachments": "$path"})
        ]

        with patch.object(ultra_parser, "_llm_classify_multi_intent", return_value=llm_response):
            intents = ultra_parser.parse_intent_list("Toma una foto y mándasela a juan@gmail.com", ultra_mode=True)
            self.assertEqual(len(intents), 2)
            self.assertEqual(intents[0].intent, IntentType.CAMERA)
            self.assertEqual(intents[1].intent, IntentType.EMAIL)
            self.assertEqual(intents[1].depends_on, 0)
            self.assertEqual(intents[1].input_binding, {"attachments": "$path"})


if __name__ == "__main__":
    unittest.main()

