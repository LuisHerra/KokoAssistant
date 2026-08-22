import unittest
from koko.core.persona import JARVIS_PROFILE, KOKO_PROFILE
from koko.providers.hf_offload import HFOffloadClient
from koko.providers.tts_provider import EdgeTTSProvider

class TestPersonaVoices(unittest.TestCase):
    def test_persona_profiles(self):
        self.assertEqual(JARVIS_PROFILE.name, "Jarvis")
        self.assertEqual(KOKO_PROFILE.name, "Koko")
        self.assertTrue(JARVIS_PROFILE.silence_timeout_seconds < KOKO_PROFILE.silence_timeout_seconds)

    def test_hf_offload_job_submission(self):
        client = HFOffloadClient()
        job_id = client.submit_background_job({"text": "Test audio transcript"})
        self.assertTrue(job_id.startswith("hf-"))

if __name__ == "__main__":
    unittest.main()
