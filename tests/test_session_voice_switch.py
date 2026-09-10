import unittest
from unittest.mock import MagicMock, patch
from koko.pipeline.orchestrator import KokoOrchestrator
from koko.core.session_manager import SessionManager


class TestSessionVoiceSwitch(unittest.TestCase):
    def setUp(self):
        self.orchestrator = KokoOrchestrator(play_audio=False)

    def test_session_switch_regex_triggers(self):
        # Should match session intents
        self.assertIsNotNone(self.orchestrator._SESSION_SWITCH_INTENTS.search("cambia a la sesión más reciente"))
        self.assertIsNotNone(self.orchestrator._SESSION_SWITCH_INTENTS.search("cambia a la sesión del día 25 de agosto"))
        self.assertIsNotNone(self.orchestrator._SESSION_SWITCH_INTENTS.search("cambia a la sesión llamada Proyecto Koko"))
        self.assertIsNotNone(self.orchestrator._SESSION_SWITCH_INTENTS.search("abre la última sesión"))
        self.assertIsNotNone(self.orchestrator._SESSION_SWITCH_INTENTS.search("restaura la sesión de ayer"))
        self.assertIsNotNone(self.orchestrator._SESSION_SWITCH_INTENTS.search("retoma la sesión del lunes"))

        # Should NOT match general profile changes
        self.assertIsNone(self.orchestrator._SESSION_SWITCH_INTENTS.search("ponme con jarvis"))
        self.assertIsNone(self.orchestrator._SESSION_SWITCH_INTENTS.search("cambia al perfil jarvis"))
        self.assertIsNone(self.orchestrator._SESSION_SWITCH_INTENTS.search("habla con koko"))

    def test_session_switch_most_recent(self):
        with patch.object(self.orchestrator.session_manager, "list_sessions") as mock_list, \
             patch.object(self.orchestrator.session_manager, "restore_session") as mock_restore:
            
            mock_list.return_value = [
                {"id": "session_123", "title": "2026-08-31 — Desarrollo Koko", "updated_at": 1000}
            ]
            dummy_session = MagicMock()
            dummy_session.id = "session_123"
            dummy_session.title = "2026-08-31 — Desarrollo Koko"
            mock_restore.return_value = dummy_session

            res = self.orchestrator._handle_session_voice_switch("cambia a la sesión más reciente")
            self.assertIsNotNone(res)
            self.assertTrue(res.get("success"))
            self.assertEqual(res.get("session_id"), "session_123")
            self.assertIn("Desarrollo Koko", res.get("message"))

    def test_profile_switch_disambiguation(self):
        # Profile switch must NOT capture session requests
        res = self.orchestrator._handle_profile_voice_action("cambia a la sesión más reciente")
        self.assertIsNone(res)

        # Profile switch MUST capture valid profile connects
        res_prof = self.orchestrator._handle_profile_voice_action("ponme con jarvis")
        self.assertIsNotNone(res_prof)
        self.assertIn(res_prof.get("action"), ("profile_switch", "connect"))


if __name__ == "__main__":
    unittest.main()
