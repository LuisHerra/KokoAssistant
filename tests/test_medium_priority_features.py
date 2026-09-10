import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from koko.core.game_detector import AssistantMode, GameDetector
from koko.core.macro_manager import MacroManager
from koko.core.wakeword import WakeWordListener
from koko.nlu.intent_parser import IntentParser
from koko.nlu.schemas import IntentType
from koko.pipeline.orchestrator import KokoOrchestrator
from koko.utils.notifications import show_toast


class TestMediumPriorityFeatures(unittest.TestCase):

    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.wakeword_file = Path(self.test_dir) / "wakeword.json"
        self.macros_file = Path(self.test_dir) / "macros.json"

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    # ── 1. Wakeword Listener & Custom User Wakewords ────────────────────────
    def test_wakeword_text_matching_and_custom_phrases(self):
        listener = WakeWordListener(custom_wakewords=["koko", "oye koko", "asistente"])

        # Match exact
        m1 = listener.matches_text("oye koko abre spotify")
        self.assertIsNotNone(m1)
        wakeword, command = m1
        self.assertEqual(wakeword, "oye koko")
        self.assertEqual(command, "abre spotify")

        # Match single word
        m2 = listener.matches_text("koko pon el volumen al 50%")
        self.assertIsNotNone(m2)
        wakeword2, command2 = m2
        self.assertEqual(wakeword2, "koko")
        self.assertEqual(command2, "pon el volumen al 50%")

        # Non match
        m3 = listener.matches_text("hola buenos dias como estas")
        self.assertIsNone(m3)

    def test_wakeword_energy_pre_gating(self):
        listener = WakeWordListener(energy_threshold=50.0)
        # Empty/silent bytes (zeros) should immediately return None without loading model
        silent_pcm = b"\x00" * 2560
        res = listener.process_audio_chunk(silent_pcm)
        self.assertIsNone(res)

    # ── 2. Parameterized Macros & Dynamic Substitution ───────────────────────
    def test_parameterized_macros(self):
        mm = MacroManager(storage_path=str(self.macros_file))
        macro = mm.add_macro(
            name="modo_estudio",
            triggers=["modo estudio en {tema}", "estudiar {tema}"],
            commands=["abre notion", "busca en google apuntes de {tema}"],
            description="Macro parametrizado de estudio"
        )

        # Trigger match
        matched = mm.match_trigger("modo estudio en historia")
        self.assertIsNotNone(matched)
        self.assertEqual(matched.name, "modo_estudio")

        # Resolve commands with parameter substitution
        resolved = mm.resolve_commands(matched, "modo estudio en historia")
        self.assertEqual(len(resolved), 2)
        self.assertEqual(resolved[0], "abre notion")
        self.assertEqual(resolved[1], "busca en google apuntes de historia")

    # ── 3. NLU Intent Parsing for Verbosity & Calibration ────────────────────
    def test_nlu_verbosity_and_calibration_intents(self):
        parser = IntentParser()

        # Verbosity concise
        p1 = parser.parse_intent_list("modo conciso")
        self.assertEqual(p1[0].intent, IntentType.VERBOSITY_CONTROL)
        self.assertEqual(p1[0].parameters.get("level"), "concise")

        # Verbosity detailed
        p2 = parser.parse_intent_list("sé más detallado")
        self.assertEqual(p2[0].intent, IntentType.VERBOSITY_CONTROL)
        self.assertEqual(p2[0].parameters.get("level"), "detailed")

        # Mic calibration
        p3 = parser.parse_intent_list("calibra el micrófono")
        self.assertEqual(p3[0].intent, IntentType.MIC_CALIBRATE)

        # Sensitivity adjustment
        p4 = parser.parse_intent_list("ajusta la sensibilidad")
        self.assertEqual(p4[0].intent, IntentType.MIC_CALIBRATE)

        # ── Gaming Mode & Wakeword Mode Intents ──────────────────────────────
        p5 = parser.parse_intent_list("activa el modo gaming")
        self.assertEqual(p5[0].intent, IntentType.GAMING_MODE_TOGGLE)
        self.assertTrue(p5[0].parameters.get("enabled"))

        p6 = parser.parse_intent_list("desactiva el modo gaming")
        self.assertEqual(p6[0].intent, IntentType.GAMING_MODE_TOGGLE)
        self.assertFalse(p6[0].parameters.get("enabled"))

        p7 = parser.parse_intent_list("activa el modo wakeword")
        self.assertEqual(p7[0].intent, IntentType.WAKEWORD_MODE_TOGGLE)
        self.assertTrue(p7[0].parameters.get("enabled"))

        p8 = parser.parse_intent_list("desactiva el modo wakeword")
        self.assertEqual(p8[0].intent, IntentType.WAKEWORD_MODE_TOGGLE)
        self.assertFalse(p8[0].parameters.get("enabled"))

    # ── 4. Toast Notifications ───────────────────────────────────────────────
    def test_toast_notification_execution(self):
        # Toast should run in background without throwing exception
        res = show_toast(title="Test Koko", message="Testing notification")
        self.assertTrue(res)

    # ── 5. Orchestrator Integration: Verbosity, Calibration & Mode Toggles ───
    def test_orchestrator_verbosity_and_calibration_actions(self):
        orchestrator = KokoOrchestrator(play_audio=False)

        # 1. Change verbosity to concise
        res1 = orchestrator.process_user_input("modo conciso")
        self.assertTrue(res1.success)
        self.assertIn("conciso", res1.result_text.lower())
        self.assertEqual(orchestrator.config.assistant.verbosity, "concise")

        # 2. Calibrate mic
        res2 = orchestrator.process_user_input("calibra el micrófono")
        self.assertTrue(res2.success)
        self.assertIn("calibrado", res2.result_text.lower())

        # 3. Toggle Gaming Mode via voice
        res3 = orchestrator.process_user_input("activa el modo gaming")
        self.assertTrue(res3.success)
        self.assertIn("gaming", res3.result_text.lower())
        self.assertEqual(orchestrator.game_detector.check_mode(), AssistantMode.GAMING)

        res4 = orchestrator.process_user_input("desactiva el modo gaming")
        self.assertTrue(res4.success)
        self.assertIn("desactivado", res4.result_text.lower())
        self.assertEqual(orchestrator.game_detector.check_mode(), AssistantMode.QUALITY)

        # 4. Toggle Wakeword Mode via voice
        res5 = orchestrator.process_user_input("activa el modo wakeword")
        self.assertTrue(res5.success)
        self.assertIn("wakeword", res5.result_text.lower())
        self.assertTrue(orchestrator.wakeword_mode)

        res6 = orchestrator.process_user_input("desactiva el modo wakeword")
        self.assertTrue(res6.success)
        self.assertIn("desactivado", res6.result_text.lower())
        self.assertFalse(orchestrator.wakeword_mode)


if __name__ == "__main__":
    unittest.main()
