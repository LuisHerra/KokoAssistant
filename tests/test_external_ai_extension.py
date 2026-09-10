"""
tests/test_external_ai_extension.py
====================================
Test suite for ExternalAIExtension and related EXTERNAL_AI intent handling.
All tests use safe intents only. No shutdown, power, or destructive commands.
"""

import sys
import os
import re
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))


# ─── 1. Metadata and registration tests ────────────────────────────────────────

class TestExternalAIExtensionMetadata(unittest.TestCase):
    def setUp(self):
        from koko.extensions.external_ai_extension import ExternalAIExtension
        self.ext = ExternalAIExtension()

    def test_extension_id(self):
        self.assertEqual(self.ext.id, "external_ai")

    def test_metadata_fields(self):
        meta = self.ext.metadata
        self.assertEqual(meta.id, "external_ai")
        self.assertIn("claude", meta.description.lower())
        self.assertIn("chatgpt", meta.description.lower())
        self.assertEqual(meta.category, "developer")

    def test_config_field_names(self):
        field_names = [f.name for f in self.ext.metadata.config_fields]
        for expected in ["openai_api_key", "anthropic_api_key", "gemini_api_key",
                         "perplexity_api_key", "deepseek_api_key",
                         "base_layer_model", "complex_layer_model", "web_research_model"]:
            self.assertIn(expected, field_names, f"Missing config field: {expected}")

    def test_voice_triggers_present(self):
        triggers = self.ext.metadata.voice_triggers
        trigger_str = " ".join(triggers)
        self.assertIn("claude", trigger_str)
        self.assertIn("chatgpt", trigger_str)
        self.assertIn("perplexity", trigger_str)
        self.assertIn("gemini", trigger_str)
        self.assertIn("deepseek", trigger_str)

    def test_is_not_required(self):
        """No config fields should be required — all keys are optional."""
        for field in self.ext.metadata.config_fields:
            self.assertFalse(field.required, f"Field {field.name} should not be required")

    def test_registered_in_manager(self):
        from koko.extensions.manager import ExtensionManager
        mgr = ExtensionManager()
        ext = mgr.get_extension("external_ai")
        self.assertIsNotNone(ext)
        self.assertEqual(ext.id, "external_ai")


# ─── 2. NLU pattern matching tests ────────────────────────────────────────────

class TestExternalAINLUPatterns(unittest.TestCase):
    def setUp(self):
        from koko.nlu.intent_parser import IntentParser
        self.parser = IntentParser()

    def _fast_match(self, text):
        return self.parser._fast_pattern_match(text)

    def test_preguntale_a_claude(self):
        result = self._fast_match("preguntale a claude que opina del lenguaje Rust")
        self.assertIsNotNone(result)
        from koko.nlu.schemas import IntentType
        self.assertEqual(result.intent, IntentType.EXTERNAL_AI)
        self.assertEqual(result.parameters["provider"], "claude")
        self.assertIn("rust", result.parameters["query"].lower())

    def test_pregunta_a_chatgpt(self):
        result = self._fast_match("pregunta a chatgpt cual es la capital de Francia")
        self.assertIsNotNone(result)
        from koko.nlu.schemas import IntentType
        self.assertEqual(result.intent, IntentType.EXTERNAL_AI)
        self.assertEqual(result.parameters["provider"], "chatgpt")

    def test_consulta_en_perplexity(self):
        result = self._fast_match("consulta en perplexity las ultimas noticias de inteligencia artificial")
        self.assertIsNotNone(result)
        from koko.nlu.schemas import IntentType
        self.assertEqual(result.intent, IntentType.EXTERNAL_AI)
        self.assertEqual(result.parameters["provider"], "perplexity")

    def test_preguntale_a_gemini(self):
        result = self._fast_match("preguntale a gemini como funciona un transformer")
        self.assertIsNotNone(result)
        from koko.nlu.schemas import IntentType
        self.assertEqual(result.intent, IntentType.EXTERNAL_AI)
        self.assertEqual(result.parameters["provider"], "gemini")

    def test_preguntale_a_deepseek(self):
        result = self._fast_match("preguntale a deepseek que es la programacion funcional")
        self.assertIsNotNone(result)
        from koko.nlu.schemas import IntentType
        self.assertEqual(result.intent, IntentType.EXTERNAL_AI)
        self.assertEqual(result.parameters["provider"], "deepseek")

    def test_non_ai_query_not_matched(self):
        """General queries should NOT trigger EXTERNAL_AI."""
        result = self._fast_match("cual es el tiempo en Madrid")
        if result is not None:
            from koko.nlu.schemas import IntentType
            self.assertNotEqual(result.intent, IntentType.EXTERNAL_AI)


# ─── 3. Model change / layer reconfiguration NLU tests ────────────────────────

class TestLayerReconfigurationNLU(unittest.TestCase):
    def setUp(self):
        from koko.nlu.intent_parser import IntentParser
        self.parser = IntentParser()

    def _model_change(self, text):
        return self.parser._check_model_change(text)

    def test_chatgpt_recognized_as_model(self):
        result = self._model_change("usa chatgpt para responder")
        self.assertIsNotNone(result)
        from koko.nlu.schemas import IntentType
        self.assertEqual(result.intent, IntentType.MODEL_CHANGE)
        self.assertEqual(result.parameters["model"], "chatgpt")

    def test_perplexity_recognized_as_model(self):
        result = self._model_change("configura perplexity para la capa de investigacion")
        self.assertIsNotNone(result)
        from koko.nlu.schemas import IntentType
        self.assertEqual(result.intent, IntentType.MODEL_CHANGE)
        self.assertEqual(result.parameters["model"], "perplexity")

    def test_deepseek_recognized_as_model(self):
        result = self._model_change("usa deepseek como capa base")
        self.assertIsNotNone(result)
        from koko.nlu.schemas import IntentType
        self.assertEqual(result.intent, IntentType.MODEL_CHANGE)
        self.assertEqual(result.parameters["model"], "deepseek")

    def test_base_layer_target(self):
        result = self._model_change("configura gemini como capa base")
        self.assertIsNotNone(result)
        from koko.nlu.schemas import IntentType
        self.assertEqual(result.intent, IntentType.MODEL_CHANGE)
        self.assertEqual(result.parameters["target"], "base_layer")
        self.assertEqual(result.parameters["model"], "gemini")

    def test_complex_layer_target(self):
        result = self._model_change("usa gpt-4o para la capa compleja")
        self.assertIsNotNone(result)
        from koko.nlu.schemas import IntentType
        self.assertEqual(result.intent, IntentType.MODEL_CHANGE)
        self.assertEqual(result.parameters["target"], "complex_layer")


# ─── 4. call_direct_model dispatch tests (mocked) ─────────────────────────────

class TestCallDirectModel(unittest.TestCase):
    def test_missing_openai_key(self):
        from koko.providers.ai_router import call_direct_model
        result = call_direct_model(provider="chatgpt", prompt="hello", openai_key=None)
        self.assertTrue(result.startswith("[Error]"))
        self.assertIn("openai_api_key", result.lower())

    def test_missing_anthropic_key(self):
        from koko.providers.ai_router import call_direct_model
        result = call_direct_model(provider="claude", prompt="hello", anthropic_key=None)
        self.assertTrue(result.startswith("[Error]"))

    def test_missing_perplexity_key(self):
        from koko.providers.ai_router import call_direct_model
        result = call_direct_model(provider="perplexity", prompt="hello", perplexity_key=None)
        self.assertTrue(result.startswith("[Error]"))

    def test_missing_deepseek_key(self):
        from koko.providers.ai_router import call_direct_model
        result = call_direct_model(provider="deepseek", prompt="hello", deepseek_key=None)
        self.assertTrue(result.startswith("[Error]"))

    def test_missing_gemini_key(self):
        from koko.providers.ai_router import call_direct_model
        result = call_direct_model(provider="gemini", prompt="hello", gemini_key=None)
        self.assertTrue(result.startswith("[Error]"))

    def test_unknown_provider(self):
        from koko.providers.ai_router import call_direct_model
        result = call_direct_model(provider="unknownai", prompt="hello")
        self.assertIn("[Error]", result)
        self.assertIn("unknownai", result.lower())

    def test_openai_mock_call(self):
        """Mock the OpenAI client to verify parameter passing."""
        from koko.providers.ai_router import call_direct_model

        mock_msg = MagicMock()
        mock_msg.content = "mocked response from gpt-4o"
        mock_choice = MagicMock()
        mock_choice.message = mock_msg
        mock_response = MagicMock()
        mock_response.choices = [mock_choice]

        with patch("openai.OpenAI") as MockClient:
            instance = MockClient.return_value
            instance.chat.completions.create.return_value = mock_response
            result = call_direct_model(
                provider="chatgpt",
                prompt="quien eres?",
                openai_key="sk-test-fake-key-1234",
                model="gpt-4o",
            )
            self.assertEqual(result, "mocked response from gpt-4o")
            instance.chat.completions.create.assert_called_once()
            call_kwargs = instance.chat.completions.create.call_args[1]
            self.assertEqual(call_kwargs["model"], "gpt-4o")

    def test_anthropic_mock_call(self):
        """Mock the Anthropic client to verify parameter passing."""
        import sys
        # Use patch.dict to inject a fake anthropic module ONLY for this test.
        # This avoids permanently mutating sys.modules and leaking into later tests.
        fake_anthropic = MagicMock()
        modules_patch = {} if "anthropic" in sys.modules else {"anthropic": fake_anthropic}

        with patch.dict(sys.modules, modules_patch):
            from koko.providers.ai_router import call_direct_model

            mock_content_block = MagicMock()
            mock_content_block.text = "respuesta de claude"
            mock_response = MagicMock()
            mock_response.content = [mock_content_block]

            with patch("anthropic.Anthropic") as MockAnth:
                instance = MockAnth.return_value
                instance.messages.create.return_value = mock_response
                result = call_direct_model(
                    provider="claude",
                    prompt="hola claude",
                    anthropic_key="sk-ant-fake-key-1234",
                )
                self.assertEqual(result, "respuesta de claude")
                instance.messages.create.assert_called_once()


# ─── 5. ExternalAIExtension action tests ──────────────────────────────────────

class TestExternalAIExtensionActions(unittest.TestCase):
    def setUp(self):
        from koko.extensions.external_ai_extension import ExternalAIExtension
        self.ext = ExternalAIExtension(config={})

    def test_list_models_no_keys(self):
        result = self.ext.execute_action("list_models", {})
        self.assertTrue(result["success"])
        self.assertEqual(result["api_keys"]["openai"], "no configurada")
        self.assertEqual(result["layers"]["base"], "groq (default)")

    def test_list_models_with_key(self):
        self.ext.config["openai_api_key"] = "sk-test-key"
        result = self.ext.execute_action("list_models", {})
        self.assertEqual(result["api_keys"]["openai"], "configurada")

    def test_test_connection_no_keys(self):
        result = self.ext.test_connection()
        self.assertFalse(result["success"])

    def test_test_connection_with_key(self):
        self.ext.config["gemini_api_key"] = "AIza-fake-key"
        result = self.ext.test_connection()
        self.assertTrue(result["success"])
        self.assertIn("gemini", result["providers"])

    def test_reconfigure_layers_no_router(self):
        """Layer reconfiguration should succeed without a global router (stores in config)."""
        result = self.ext.execute_action(
            "reconfigure_layers",
            {"layer": "base", "model": "gemini"}
        )
        self.assertTrue(result["success"])
        self.assertEqual(result["model"], "gemini")
        self.assertEqual(self.ext.config.get("base_layer_model"), "gemini")

    def test_reconfigure_unknown_layer(self):
        result = self.ext.execute_action(
            "reconfigure_layers",
            {"layer": "nonexistent_layer", "model": "gemini"}
        )
        self.assertFalse(result["success"])

    def test_query_model_no_provider(self):
        result = self.ext.execute_action("query_model", {"query": "hello"})
        self.assertFalse(result["success"])

    def test_query_model_no_query(self):
        result = self.ext.execute_action("query_model", {"provider": "claude"})
        self.assertFalse(result["success"])

    def test_query_model_missing_key_returns_error(self):
        """If no key is configured, execute_action should return a graceful error."""
        result = self.ext.execute_action("query_model", {"provider": "chatgpt", "query": "test query"})
        self.assertFalse(result["success"])
        self.assertIn("[Error]", result["response"])

    def test_nlu_prompt_snippet(self):
        snippet = self.ext.get_nlu_prompt_snippet()
        self.assertIn("external_ai", snippet)
        self.assertIn("claude", snippet)
        self.assertIn("chatgpt", snippet)
        self.assertIn("perplexity", snippet)


# ─── 6. AIRouter dynamic layer setters ────────────────────────────────────────

class TestAIRouterLayerSetters(unittest.TestCase):
    def setUp(self):
        from koko.providers.ai_router import AIRouter
        self.router = AIRouter()

    def test_default_layer_status(self):
        status = self.router.get_layer_status()
        self.assertIn("groq", status["base_layer"])
        self.assertIn("claude-sonnet", status["complex_layer"])
        self.assertIn("serper", status["web_research"])

    def test_set_base_layer(self):
        self.router.set_base_layer_model("gemini")
        self.assertEqual(self.router._base_layer_model, "gemini")

    def test_set_complex_layer(self):
        self.router.set_complex_layer_model("gpt-4o")
        self.assertEqual(self.router._complex_layer_model, "gpt-4o")

    def test_set_web_layer(self):
        self.router.set_web_research_model("perplexity")
        self.assertEqual(self.router._web_research_model, "perplexity")

    def test_layer_status_after_set(self):
        self.router.set_base_layer_model("deepseek-chat")
        status = self.router.get_layer_status()
        self.assertEqual(status["base_layer"], "deepseek-chat")


# ─── 7. Config loading tests ──────────────────────────────────────────────────

class TestConfigNewKeys(unittest.TestCase):
    def test_appconfig_has_openai_key(self):
        from koko.config import AppConfig
        cfg = AppConfig()
        self.assertTrue(hasattr(cfg, "openai_api_key"))
        self.assertIsNone(cfg.openai_api_key)

    def test_appconfig_has_perplexity_key(self):
        from koko.config import AppConfig
        cfg = AppConfig()
        self.assertTrue(hasattr(cfg, "perplexity_api_key"))

    def test_appconfig_has_deepseek_key(self):
        from koko.config import AppConfig
        cfg = AppConfig()
        self.assertTrue(hasattr(cfg, "deepseek_api_key"))

    def test_load_config_reads_new_keys(self):
        """load_config should read the new keys from env vars."""
        import os
        with patch.dict(os.environ, {
            "OPENAI_API_KEY": "sk-test-openai-12345678",
            "PERPLEXITY_API_KEY": "pplx-test-12345678",
            "DEEPSEEK_API_KEY": "dsk-test-12345678",
        }):
            from koko.config import load_config
            cfg = load_config()
            self.assertEqual(cfg.openai_api_key, "sk-test-openai-12345678")
            self.assertEqual(cfg.perplexity_api_key, "pplx-test-12345678")
            self.assertEqual(cfg.deepseek_api_key, "dsk-test-12345678")


if __name__ == "__main__":
    unittest.main()
