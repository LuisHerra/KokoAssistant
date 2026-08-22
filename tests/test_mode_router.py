import unittest
from koko.config import AppConfig
from koko.core.game_detector import AssistantMode
from koko.providers.factory import ProviderFactory
from koko.providers.groq_provider import GroqNLUProvider
from koko.providers.local_provider import LocalNLUProvider

class TestModeRouter(unittest.TestCase):
    def test_provider_factory_quality_mode(self):
        config = AppConfig()
        factory = ProviderFactory(config)
        provider = factory.get_nlu_provider(AssistantMode.QUALITY)
        self.assertIsInstance(provider, LocalNLUProvider)

    def test_provider_factory_gaming_mode_with_groq_key(self):
        config = AppConfig(groq_api_key="gsk_test_mock_key")
        factory = ProviderFactory(config)
        provider = factory.get_nlu_provider(AssistantMode.GAMING)
        self.assertIsInstance(provider, GroqNLUProvider)

if __name__ == "__main__":
    unittest.main()
