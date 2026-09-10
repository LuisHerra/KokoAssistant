import unittest
from unittest.mock import patch, MagicMock
from pathlib import Path
import tempfile
import os
import json

from koko.core.profile_manager import ProfileManager, UserProfile, DEFAULT_PROFILES
from koko.core.persona import PersonaProfile, JARVIS_PROFILE, KOKO_PROFILE
from koko.pipeline.orchestrator import KokoOrchestrator


class TestProfileVoiceAndLanguageOptions(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.profiles_path = Path(self.tmp_dir.name) / "profiles.json"

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_default_profiles_have_empty_system_prompts(self):
        """Default profiles should have empty system prompts so language isn't forced to Spanish."""
        pm = ProfileManager(filepath=self.profiles_path)
        profiles = pm.list_profiles()
        self.assertGreaterEqual(len(profiles), 2)
        for p in profiles:
            self.assertEqual(p.system_prompt, "", f"Profile '{p.name}' should have empty default preprompt")

    def test_legacy_spanish_prompt_migration(self):
        """Existing profiles with hardcoded legacy Spanish default prompts should be migrated to empty string."""
        legacy_data = [
            {
                "id": "koko",
                "name": "Koko",
                "system_prompt": "Eres Koko, una asistente de inteligencia artificial personal, amable, proactiva y resolutiva. Responde de forma directa, útil y cercana.",
                "is_active": True
            },
            {
                "id": "jarvis",
                "name": "JARVIS",
                "system_prompt": "Eres JARVIS, un sistema de inteligencia artificial sofisticado, analítico, formal y de máxima precisión. Responde con elegancia técnica, brevedad y profesionalidad.",
                "is_active": False
            },
            {
                "id": "custom_user_profile",
                "name": "Traductor",
                "system_prompt": "Traduce todo al japonés y añade kana.",
                "is_active": False
            }
        ]
        with open(self.profiles_path, "w", encoding="utf-8") as f:
            json.dump(legacy_data, f)

        pm = ProfileManager(filepath=self.profiles_path)
        koko = pm.get_profile("koko")
        jarvis = pm.get_profile("jarvis")
        custom = pm.get_profile("custom_user_profile")

        self.assertIsNotNone(koko)
        self.assertEqual(koko.system_prompt, "")
        self.assertIsNotNone(jarvis)
        self.assertEqual(jarvis.system_prompt, "")
        # Custom user prompts MUST be preserved
        self.assertIsNotNone(custom)
        self.assertEqual(custom.system_prompt, "Traduce todo al japonés y añade kana.")

    def test_voice_command_switches_profile_and_updates_configuration(self):
        """'cambia a ivi' or 'cambia a jarvis' must actually activate the profile and update configuration options."""
        pm = ProfileManager(filepath=self.profiles_path)
        # Add profile 'ivi'
        pm.save_profile({
            "id": "ivi",
            "name": "Ivi",
            "voice_id": "es-ES-ElviraNeural",
            "voice_rate": 1.2,
            "verbosity": "detailed",
            "ultra_mode": True,
            "system_prompt": ""
        })

        orch = KokoOrchestrator(play_audio=False)
        orch.profile_manager = pm

        # 1. Switch to 'ivi' via "cambia a ivi"
        res = orch._handle_profile_voice_action("cambia a ivi")
        self.assertIsNotNone(res)
        self.assertEqual(res.get("action"), "profile_switch")
        self.assertEqual(res.get("active_profile", {}).get("name"), "Ivi")
        self.assertEqual(orch.persona.name, "Ivi")
        self.assertEqual(orch.persona.verbosity, "detailed")
        self.assertTrue(orch.persona.ultra_mode)
        self.assertTrue(orch.ultra_mode)

        # 2. Switch to 'jarvis' via "ponme con jarvis"
        res_jarvis = orch._handle_profile_voice_action("ponme con jarvis")
        self.assertIsNotNone(res_jarvis)
        self.assertEqual(res_jarvis.get("active_profile", {}).get("name"), "JARVIS")
        self.assertEqual(orch.persona.name, "JARVIS")

        # 3. Disconnect / Hangup via "cuelga" -> Returns to default profile (Koko)
        res_hangup = orch._handle_profile_voice_action("cuelga con el perfil")
        self.assertIsNotNone(res_hangup)
        self.assertEqual(res_hangup.get("action"), "hangup")
        self.assertEqual(orch.persona.name, "Koko")

    def test_session_change_not_intercepted_by_profile_switch(self):
        """'cambia a la sesión más reciente' should return None from profile action so session switch handles it."""
        orch = KokoOrchestrator(play_audio=False)
        orch.profile_manager = ProfileManager(filepath=self.profiles_path)

        res = orch._handle_profile_voice_action("cambia a la sesión más reciente")
        self.assertIsNone(res, "Session switch queries must not be intercepted by profile switch")


if __name__ == "__main__":
    unittest.main()
