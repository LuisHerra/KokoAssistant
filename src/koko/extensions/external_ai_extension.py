"""
koko.extensions.external_ai_extension
======================================
Extension for direct AI delegation and dynamic layer reconfiguration.

Supports:
- Direct query delegation to Claude, ChatGPT, Gemini, Perplexity, DeepSeek via API.
- Dynamic reconfiguration of Koko base/complex/web-research layers at runtime.
"""

import logging
from typing import Any, Dict

from koko.extensions.base import BaseExtension, ExtensionConfigField, ExtensionMetadata

logger = logging.getLogger(__name__)

_PROVIDER_ALIASES = {
    "claude": "claude",
    "anthropic": "claude",
    "chatgpt": "chatgpt",
    "gpt": "chatgpt",
    "gpt-4": "chatgpt",
    "gpt-4o": "chatgpt",
    "openai": "chatgpt",
    "gemini": "gemini",
    "google": "gemini",
    "perplexity": "perplexity",
    "deepseek": "deepseek",
}

_VALID_BASE_MODELS = {"groq", "gemini", "gpt-4o-mini", "haiku", "claude-haiku", "deepseek-chat"}
_VALID_COMPLEX_MODELS = {"claude-sonnet", "gpt-4o", "gemini-2.5-pro", "deepseek-reasoner"}
_VALID_WEB_MODELS = {"serper", "perplexity", "gemini"}


class ExternalAIExtension(BaseExtension):
    """Extension that enables direct AI model delegation and dynamic layer reconfiguration."""

    metadata = ExtensionMetadata(
        id="external_ai",
        name="IAs Externas y Reconfiguracion de Capas",
        description=(
            "Permite consultar directamente a Claude, ChatGPT, Gemini, Perplexity o DeepSeek "
            "y reconfigurar dinamicamente la arquitectura de capas de Koko."
        ),
        icon="Cpu",
        category="developer",
        version="1.0.0",
        author="Koko Core",
        config_fields=[
            ExtensionConfigField(
                name="openai_api_key",
                label="OpenAI API Key (ChatGPT)",
                type="password",
                description="API key de OpenAI para GPT-4o y GPT-4o-mini.",
                required=False,
            ),
            ExtensionConfigField(
                name="anthropic_api_key",
                label="Anthropic API Key (Claude)",
                type="password",
                description="API key de Anthropic para Claude Sonnet y Haiku.",
                required=False,
            ),
            ExtensionConfigField(
                name="gemini_api_key",
                label="Google Gemini API Key",
                type="password",
                description="API key de Google AI Studio para Gemini 2.0/2.5.",
                required=False,
            ),
            ExtensionConfigField(
                name="perplexity_api_key",
                label="Perplexity API Key",
                type="password",
                description="API key de Perplexity AI para Sonar y Sonar Pro.",
                required=False,
            ),
            ExtensionConfigField(
                name="deepseek_api_key",
                label="DeepSeek API Key",
                type="password",
                description="API key de DeepSeek para DeepSeek Chat y DeepSeek Reasoner.",
                required=False,
            ),
            ExtensionConfigField(
                name="base_layer_model",
                label="Modelo Capa Base",
                type="select",
                description="Modelo preferido para la capa base (rapida).",
                default="groq",
                options=["groq", "gemini", "gpt-4o-mini", "haiku"],
                required=False,
            ),
            ExtensionConfigField(
                name="complex_layer_model",
                label="Modelo Capa Compleja",
                type="select",
                description="Modelo preferido para la capa de razonamiento complejo.",
                default="claude-sonnet",
                options=["claude-sonnet", "gpt-4o", "gemini-2.5-pro", "deepseek-reasoner"],
                required=False,
            ),
            ExtensionConfigField(
                name="web_research_model",
                label="Modelo Investigacion Web",
                type="select",
                description="Proveedor preferido para busquedas web.",
                default="serper",
                options=["serper", "perplexity", "gemini"],
                required=False,
            ),
        ],
        voice_triggers=[
            "preguntale a claude",
            "pregunta a claude",
            "dile a claude",
            "preguntale a chatgpt",
            "pregunta a chatgpt",
            "pregunta a chat gpt",
            "dile a chatgpt",
            "pregunta a gpt",
            "consulta en perplexity",
            "pregunta a perplexity",
            "busca en perplexity",
            "preguntale a gemini",
            "pregunta a gemini",
            "preguntale a deepseek",
            "pregunta a deepseek",
            "usa claude",
            "usa chatgpt",
            "usa gemini",
            "usa perplexity",
            "usa deepseek",
            "capa base",
            "capa compleja",
            "capa de investigacion",
        ],
    )

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        if action == "query_model":
            return self._query_model(parameters)
        if action == "reconfigure_layers":
            return self._reconfigure_layers(parameters)
        if action == "list_models":
            return self._list_models()
        return {"success": False, "error": "Unknown action: {}".format(action)}

    def _get_key(self, field_name: str) -> str:
        return self.config.get(field_name) or ""

    def _query_model(self, params: Dict[str, Any]) -> Dict[str, Any]:
        from koko.providers.ai_router import call_direct_model

        provider_raw = params.get("provider", "").lower().strip()
        provider = _PROVIDER_ALIASES.get(provider_raw, provider_raw)
        query = params.get("query", "").strip()
        model_override = params.get("model") or None
        history = params.get("history") or None

        if not query:
            return {"success": False, "error": "No query provided."}
        if not provider:
            return {"success": False, "error": "No provider specified."}

        response = call_direct_model(
            provider=provider,
            prompt=query,
            history=history,
            model=model_override,
            openai_key=self._get_key("openai_api_key"),
            anthropic_key=self._get_key("anthropic_api_key"),
            gemini_key=self._get_key("gemini_api_key"),
            perplexity_key=self._get_key("perplexity_api_key"),
            deepseek_key=self._get_key("deepseek_api_key"),
        )

        success = not response.startswith("[Error]")
        return {"success": success, "provider": provider, "response": response}

    def _reconfigure_layers(self, params: Dict[str, Any]) -> Dict[str, Any]:
        layer = params.get("layer", "").lower().strip()
        model = params.get("model", "").lower().strip()

        if not layer or not model:
            return {"success": False, "error": "Both 'layer' and 'model' params are required."}

        try:
            from koko.pipeline.orchestrator import _global_router  # type: ignore
            router = _global_router
        except (ImportError, AttributeError):
            router = None

        layer_map = {
            "base": "set_base_layer_model",
            "complex": "set_complex_layer_model",
            "compleja": "set_complex_layer_model",
            "web_research": "set_web_research_model",
            "web": "set_web_research_model",
            "investigacion": "set_web_research_model",
        }

        setter_name = layer_map.get(layer)
        if not setter_name:
            return {
                "success": False,
                "error": "Unknown layer '{}'. Use: base, complex, web_research.".format(layer),
            }

        if router is not None:
            setter = getattr(router, setter_name, None)
            if setter:
                setter(model)

        layer_config_key = {
            "set_base_layer_model": "base_layer_model",
            "set_complex_layer_model": "complex_layer_model",
            "set_web_research_model": "web_research_model",
        }.get(setter_name)
        if layer_config_key:
            self.config[layer_config_key] = model

        return {
            "success": True,
            "layer": layer,
            "model": model,
            "message": "Capa '{}' configurada a '{}'.".format(layer, model),
        }

    def _list_models(self) -> Dict[str, Any]:
        def key_status(k):
            val = self.config.get(k, "")
            return "configurada" if val else "no configurada"

        return {
            "success": True,
            "api_keys": {
                "openai": key_status("openai_api_key"),
                "anthropic": key_status("anthropic_api_key"),
                "gemini": key_status("gemini_api_key"),
                "perplexity": key_status("perplexity_api_key"),
                "deepseek": key_status("deepseek_api_key"),
            },
            "layers": {
                "base": self.config.get("base_layer_model", "groq (default)"),
                "complex": self.config.get("complex_layer_model", "claude-sonnet (default)"),
                "web_research": self.config.get("web_research_model", "serper (default)"),
            },
        }

    def test_connection(self) -> Dict[str, Any]:
        results = {}
        for k, label in [
            ("openai_api_key", "openai"),
            ("anthropic_api_key", "anthropic"),
            ("gemini_api_key", "gemini"),
            ("perplexity_api_key", "perplexity"),
            ("deepseek_api_key", "deepseek"),
        ]:
            if self.config.get(k):
                results[label] = "key present"

        if not results:
            return {
                "success": False,
                "message": "No API keys configured. Add at least one API key to use this extension.",
            }
        return {
            "success": True,
            "message": "Keys configured for: {}".format(", ".join(results.keys())),
            "providers": results,
        }

    def get_nlu_prompt_snippet(self) -> str:
        return (
            "- 'external_ai': Delega una consulta directamente a una IA externa (Claude, ChatGPT, "
            "Gemini, Perplexity, DeepSeek) o reconfigura las capas del sistema. "
            "Parametros: {provider: 'claude|chatgpt|gemini|perplexity|deepseek', query: '<texto>', "
            "action: 'query|reconfigure', layer: 'base|complex|web_research', model: '<nombre_modelo>'}. "
            "Ejemplos: [\"preguntale a claude que opina de rust\", \"usa gpt-4o para la capa compleja\", "
            "\"consulta en perplexity las noticias de ia\", \"configura deepseek como capa base\"]."
        )
