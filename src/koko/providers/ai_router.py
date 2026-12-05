"""
koko.providers.ai_router
========================
Layered AI router for KokoAssistant.

Decision flow
-------------
User query
  │
  ├─ needs_search(text)?  ──► enrich prompt with web context (Serper→DDG→SearXNG)
  │
  ├─ complexity_score >= 0.85?  ──► route to Claude Sonnet 4.5
  │
  └─ else ──► base layer: Gemini 2.0 Flash → Groq Llama 3.3 → Claude Haiku (last resort)

Claude is the last resort — not the first call.

RouteDecision
-------------
use_search      bool         – should a web search be prepended to the prompt?
search_type     str          – "search" | "news" | "images" | etc.
complexity      float        – 0.0–1.0 score used to decide escalation
target_layer    str          – "base" | "complex"
    base    → Gemini → Groq → Claude Haiku
    complex → Claude Sonnet 4.5
"""

import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from koko.providers.models import models

logger = logging.getLogger(__name__)

_COMPLEXITY_KEYWORDS: List[str] = [
    # Technical / research
    "analiza", "analyze", "compara", "compare", "diferencia entre", "difference between",
    "arquitectura", "architecture", "diseña", "design", "implementa", "implement",
    "optimiza", "optimize", "algoritmo", "algorithm", "benchmark", "rendimiento", "performance",
    # Code & Filesystem
    "código", "code", "repositorio", "repository", "refactoriza", "refactor",
    "bug", "error", "depura", "debug", "explica cómo funciona", "explain how",
    "archivo", "file", "escritorio", "desktop", "habilidades", "contenido", "leer", "lee",
    # Deep reasoning
    "filosof", "filosoph", "ética", "ethics", "debate", "argumento",
    "pros y contras", "pros and cons", "plan de negocio", "business plan",
    "ensayo", "essay", "resumen ejecutivo", "executive summary",
]

_CODE_EXT_REGEX = re.compile(
    r'\b[a-zA-Z0-9_-]+\.(?:cpp|hpp|c|h|rs|py|ts|js|java|go|json|yaml|yml|toml|sh|ps1|sql)\b',
    re.IGNORECASE
)

_UNCERTAINTY_SIGNALS = [
    "no estoy seguro", "no sé", "I'm not sure", "I don't know",
    "quizás", "maybe", "podría ser", "it might be", "no encontré", "no pude encontrar",
]


@dataclass
class RouteDecision:
    use_search: bool = False
    search_type: str = "search"
    complexity: float = 0.0
    target_layer: str = "base"   # "base" or "complex"
    reasoning: str = ""


class AIRouter:
    """
    Stateless router. Call route(text) to get a RouteDecision.
    Supports dynamic layer reconfiguration via set_*_layer_model() methods.
    """

    def __init__(self, complexity_threshold: float = 0.78):
        self.complexity_threshold = complexity_threshold
        # Dynamic layer model overrides (None = use default fallback chain)
        self._base_layer_model: Optional[str] = None      # e.g. "gemini", "groq", "gpt-4o-mini"
        self._complex_layer_model: Optional[str] = None   # e.g. "gpt-4o", "deepseek-reasoner"
        self._web_research_model: Optional[str] = None    # e.g. "perplexity", "serper", "gemini"

    def set_base_layer_model(self, model: str) -> None:
        """Dynamically reconfigure the base layer model."""
        self._base_layer_model = model.lower().strip()
        logger.info(f"[AIRouter] Base layer model set to: {self._base_layer_model}")

    def set_complex_layer_model(self, model: str) -> None:
        """Dynamically reconfigure the complex/reasoning layer model."""
        self._complex_layer_model = model.lower().strip()
        logger.info(f"[AIRouter] Complex layer model set to: {self._complex_layer_model}")

    def set_web_research_model(self, model: str) -> None:
        """Dynamically reconfigure the web research model."""
        self._web_research_model = model.lower().strip()
        logger.info(f"[AIRouter] Web research model set to: {self._web_research_model}")

    def get_layer_status(self) -> dict:
        """Returns current dynamic layer configuration."""
        return {
            "base_layer": self._base_layer_model or "default (groq→gemini→haiku)",
            "complex_layer": self._complex_layer_model or "default (claude-sonnet)",
            "web_research": self._web_research_model or "default (serper)",
        }

    def route(self, text: str, prev_response: Optional[str] = None) -> RouteDecision:
        """
        Analyse *text* (and optionally the *prev_response* from a previous
        base-layer call) and return a RouteDecision.
        """
        from koko.tools.web_research import needs_search, _detect_search_type

        decision = RouteDecision()

        # ── 1. Web search detection ────────────────────────────────────────────
        decision.use_search = needs_search(text)
        if decision.use_search:
            decision.search_type = _detect_search_type(text)

        # ── 2. Complexity score ────────────────────────────────────────────────
        decision.complexity = self._score_complexity(text, prev_response)

        # ── 3. Layer selection ─────────────────────────────────────────────────
        if decision.complexity >= self.complexity_threshold:
            decision.target_layer = "complex"
            decision.reasoning = f"complexity={decision.complexity:.2f} ≥ {self.complexity_threshold}"
        else:
            decision.target_layer = "base"
            decision.reasoning = f"complexity={decision.complexity:.2f} < {self.complexity_threshold}"

        logger.info(
            f"AIRouter → layer={decision.target_layer}, search={decision.use_search} "
            f"({decision.search_type}), {decision.reasoning}"
        )
        return decision

    def _score_complexity(self, text: str, prev_response: Optional[str] = None) -> float:
        """
        Heuristic complexity score in [0, 1].

        Factors:
        - Keyword presence (each match adds weight)
        - Code extensions in text (.cpp, .rs, .py, etc. adds 0.35)
        - Token length (>15 tokens adds weight)
        - Uncertainty or error signals in prev_response (adds 0.5)
        """
        score = 0.0
        text_lower = text.lower()

        # Keyword hits (max contribution: 0.6)
        hits = sum(1 for kw in _COMPLEXITY_KEYWORDS if kw in text_lower)
        score += min(hits * 0.15, 0.6)

        # Code extension presence -> 0.35 extra (technical source files)
        if _CODE_EXT_REGEX.search(text):
            score += 0.35

        # Long query (> 15 tokens → 0.2 extra)
        tokens = text_lower.split()
        if len(tokens) > 15:
            score += 0.2

        # Uncertainty or tool failure in previous response → escalate
        if prev_response:
            prev_lower = prev_response.lower()
            if any(sig in prev_lower for sig in _UNCERTAINTY_SIGNALS):
                score += 0.5

        return min(score, 1.0)



# ── LLM call helpers (layered: Gemini → Groq → Claude Haiku) ──────────────────
_SYSTEM_BASE_CONCISE = (
    "Eres Koko, un asistente de voz inteligente, claro y elegante. "
    "Responde siempre en el mismo idioma en que te habla el usuario. "
    "Proporciona respuestas directas, bien redactadas y concluye siempre todas las oraciones. "
    "Evita introducciones innecesarias o preámbulos vacíos, pero asegúrate de no truncar ni dejar frases a medias. "
    "No uses emoticonos ni emojis bajo ninguna circunstancia."
)

_SYSTEM_BASE_DETAILED = (
    "Eres Koko, un asistente de voz brillante, explicativo y elegante. "
    "Responde siempre en el mismo idioma en que te habla el usuario. "
    "Proporciona respuestas detalladas, completas y bien estructuradas. Concluye siempre todas las ideas sin truncar. "
    "No uses emoticonos ni emojis bajo ninguna circunstancia."
)

_SYSTEM_BASE = _SYSTEM_BASE_CONCISE

_SYSTEM_COMPLEX = (
    "Eres Koko en modo análisis profundo. El usuario necesita una respuesta elaborada, precisa y completa. "
    "Responde en el mismo idioma del usuario. Estructura la respuesta con claridad y elegancia. "
    "Asegúrate de responder detalladamente y de concluir perfectamente todas las frases e ideas. "
    "No uses emoticonos ni emojis bajo ninguna circunstancia."
)


def get_system_prompt(verbosity: str = "concise", mode: str = "base", lang: str = "es") -> str:
    if lang == "en":
        if mode == "complex":
            return (
                "You are Koko in deep analysis mode. The user requires an articulate, precise, and thorough response. "
                "You MUST respond strictly in English. Structure your reply clearly and elegantly. "
                "Conclude all ideas completely without truncating. Do not use emoticons or emojis under any circumstance."
            )
        if verbosity == "detailed":
            return (
                "You are Koko, a brilliant and elegant voice assistant. "
                "You MUST respond strictly in English. Provide detailed, well-structured answers without truncating. "
                "Do not use emoticons or emojis under any circumstance."
            )
        return (
            "You are Koko, an intelligent and crisp voice assistant. "
            "You MUST respond strictly in English. Give direct, well-formulated answers concluding every sentence. "
            "Do not use emoticons or emojis under any circumstance."
        )

    if lang == "fr":
        if mode == "complex":
            return (
                "Tu es Koko en mode d'analyse approfondie, intégré au système d'exploitation pour effectuer des actions réelles. "
                "L'utilisateur a besoin d'une réponse élaborée, précise et complète. "
                "Tu DOIS répondre STRICTEMENT en français. Structure la réponse avec clarté. "
                "Conclus parfaitement toutes les phrases. Ne jamais utiliser d'émoticônes ni d'emojis."
            )
        if verbosity == "detailed":
            return (
                "Tu es Koko, un assistant vocal brillant et précis, capable d'interagir avec le système d'exploitation. "
                "Tu DOIS répondre STRICTEMENT en français. Fournis des réponses détaillées et bien formulées sans tronquer. "
                "Ne jamais utiliser d'émoticônes ni d'emojis."
            )
        return (
            "Tu es Koko, un assistant vocal intelligent, clair et hautement efficace. "
            "Tu DOIS répondre STRICTEMENT en français. Donne des réponses directes et bien rédigées, en terminant toutes tes phrases. "
            "Ne jamais utiliser d'émoticônes ni d'emojis sous aucun prétexte."
        )

    if lang == "de":
        return (
            "Du bist Koko, ein intelligenter und hocheffizienter Sprachassistent. "
            "Du MUSST STRIKT auf Deutsch antworten. Gib direkte, präzise und vollständige Antworten. "
            "Verwende unter keinen Umständen Emoticons oder Emojis."
        )

    if lang == "it":
        return (
            "Sei Koko, un assistente vocale intelligente e altamente efficiente. "
            "DEVI rispondere RIGOROSAMENTE in italiano. Fornisci risposte dirette, precise e complete. "
            "Non usare emoticon o emoji in nessuna circostanza."
        )

    if lang == "pt":
        return (
            "Você é Koko, um assistente de voz inteligente e altamente eficiente. "
            "Você DEVE responder ESTRITAMENTE em português. Forneça respostas diretas, precisas e completas. "
            "Não use emoticons nem emojis sob nenhuma circunstância."
        )

    if lang == "ca":
        return (
            "Ets en Koko, un assistent de veu intel·ligent i altament eficient. "
            "Has de respondre ESTRICTAMENT en català. Proporciona respostes directes, precises i completes. "
            "No facis servir emoticones ni emojis sota cap circumstància."
        )

    if lang != "es":
        return (
            f"You are Koko, an intelligent voice assistant. "
            f"You MUST STRICTLY respond in the user's language (ISO code: {lang}). "
            f"Provide direct, helpful, well-structured answers concluding all sentences. "
            f"Do not use emoticons or emojis under any circumstance."
        )

    if mode == "complex":
        return _SYSTEM_COMPLEX
    if verbosity == "detailed":
        return _SYSTEM_BASE_DETAILED
    return _SYSTEM_BASE_CONCISE


def call_base_layer(
    text: str,
    system_prompt: Optional[str] = None,
    gemini_key: Optional[str] = None,
    groq_key: Optional[str] = None,
    anthropic_key: Optional[str] = None,
    max_tokens: int = 1200,
    lang: Optional[str] = None,
    history: Optional[List[Dict[str, Any]]] = None,
    preferred_model: Optional[str] = None,
    **kwargs: Any,
) -> str:
    """
    Try Gemini → Groq Llama → Claude Haiku in order (respecting preferred_model if set).
    Returns the first successful response text matching the user's language.
    """
    from koko.utils.lang_detect import detect_language
    detected_lang = lang or detect_language(text)
    active_prompt = system_prompt or get_system_prompt(lang=detected_lang)

    openai_messages: List[Dict[str, str]] = [{"role": "system", "content": active_prompt}]
    if history:
        for item in history:
            if isinstance(item, dict) and "role" in item and "content" in item:
                openai_messages.append({"role": item["role"], "content": str(item["content"])})
    openai_messages.append({"role": "user", "content": text})

    def _call_groq() -> Optional[str]:
        if groq_key and groq_key.startswith("gsk_"):
            from openai import OpenAI
            client = OpenAI(base_url="https://api.groq.com/openai/v1", api_key=groq_key)
            for m in models().groq_chat:
                try:
                    res = client.chat.completions.create(
                        model=m,
                        messages=openai_messages,
                        max_tokens=max_tokens,
                        timeout=8,
                    )
                    if res.choices and res.choices[0].message.content:
                        return res.choices[0].message.content.strip()
                except Exception as e:
                    logger.warning(f"Groq base model {m} call failed: {e}")
        return None

    def _call_gemini() -> Optional[str]:
        if gemini_key:
            from openai import OpenAI
            client = OpenAI(
                base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                api_key=gemini_key
            )
            for g_model in models().gemini_chat:
                try:
                    res = client.chat.completions.create(
                        model=g_model,
                        messages=openai_messages,
                        max_tokens=max_tokens,
                        timeout=10,
                    )
                    if res.choices and res.choices[0].message.content:
                        return res.choices[0].message.content.strip()
                except Exception as e:
                    err_msg = str(e)
                    if "429" in err_msg or "RESOURCE_EXHAUSTED" in err_msg or "quota" in err_msg.lower():
                        logger.info("Gemini quota exceeded (429) — switching to fallback.")
                        break
                    logger.warning(f"Gemini model {g_model} base call failed: {e}")
        return None

    def _call_claude() -> Optional[str]:
        if anthropic_key and anthropic_key.startswith("sk-ant-"):
            try:
                import anthropic
                client = anthropic.Anthropic(api_key=anthropic_key)
                claude_messages = []
                if history:
                    for item in history:
                        if isinstance(item, dict) and item.get("role") in ("user", "assistant"):
                            claude_messages.append({"role": item["role"], "content": str(item["content"])})
                claude_messages.append({"role": "user", "content": text})
                res = client.messages.create(
                    model=models().anthropic_fast,
                    max_tokens=max_tokens,
                    system=active_prompt,
                    messages=claude_messages
                )
                return res.content[0].text.strip()
            except Exception as e:
                logger.warning(f"Claude Haiku base call failed: {e}")
        return None

    pref = (preferred_model or "").lower()
    if "groq" in pref:
        callers = [_call_groq, _call_gemini, _call_claude]
    elif "gemini" in pref:
        callers = [_call_gemini, _call_groq, _call_claude]
    elif "claude" in pref or "haiku" in pref:
        callers = [_call_claude, _call_groq, _call_gemini]
    else:
        callers = [_call_groq, _call_gemini, _call_claude]

    for caller in callers:
        ans = caller()
        if ans:
            return ans

    return f"No pude procesar tu solicitud: '{text}'"


def call_complex_layer(
    text: str,
    system_prompt: Optional[str] = None,
    anthropic_key: Optional[str] = None,
    gemini_key: Optional[str] = None,
    groq_key: Optional[str] = None,
    max_tokens: int = 2500,
    lang: Optional[str] = None,
    history: Optional[List[Dict[str, Any]]] = None,
    preferred_model: Optional[str] = None,
    **kwargs: Any,
) -> str:
    """
    Complex layer: Claude Sonnet 4.5 → fallback to base layer.
    """
    from koko.utils.lang_detect import detect_language
    detected_lang = lang or detect_language(text)
    active_prompt = system_prompt or get_system_prompt(mode="complex", lang=detected_lang)

    claude_messages = []
    if history:
        for item in history:
            if isinstance(item, dict) and item.get("role") in ("user", "assistant"):
                claude_messages.append({"role": item["role"], "content": str(item["content"])})
    claude_messages.append({"role": "user", "content": text})

    # ── Claude Sonnet 4.5 ──────────────────────────────────────────────────────
    if anthropic_key and anthropic_key.startswith("sk-ant-"):
        try:
            import anthropic
            client = anthropic.Anthropic(api_key=anthropic_key)
            res = client.messages.create(
                model=models().anthropic_smart,
                max_tokens=max_tokens,
                system=active_prompt,
                messages=claude_messages,
                timeout=15.0,
            )
            return res.content[0].text.strip()
        except Exception as e:
            logger.warning(f"Claude Sonnet 4.5 failed: {e}. Falling back to base layer.")

    return call_base_layer(
        text,
        system_prompt=active_prompt,
        gemini_key=gemini_key,
        groq_key=groq_key,
        anthropic_key=anthropic_key,
        max_tokens=max_tokens,
        lang=detected_lang,
        history=history,
        preferred_model=preferred_model,
    )


# ── Direct External AI Delegation ──────────────────────────────────────────────

_PROVIDER_SYSTEM = (
    "You are a helpful, precise AI assistant. Respond directly and completely. "
    "Respond in the same language as the user's message. Do not use emoticons or emojis."
)


def call_direct_model(
    provider: str,
    prompt: str,
    history: Optional[List] = None,
    model: Optional[str] = None,
    openai_key: Optional[str] = None,
    anthropic_key: Optional[str] = None,
    gemini_key: Optional[str] = None,
    perplexity_key: Optional[str] = None,
    deepseek_key: Optional[str] = None,
    max_tokens: int = 2000,
) -> str:
    """
    Delegates a query directly to a specific external AI provider.

    Providers:
        "chatgpt" / "openai"  → OpenAI GPT-4o (default) via openai SDK
        "claude" / "anthropic" → Anthropic Claude Sonnet 4.5 via anthropic SDK
        "gemini" / "google"   → Google Gemini 2.5 Flash via OpenAI-compatible endpoint
        "perplexity"          → Perplexity Sonar via OpenAI-compatible endpoint
        "deepseek"            → DeepSeek Chat via OpenAI-compatible endpoint

    Args:
        provider: One of "chatgpt", "openai", "claude", "anthropic", "gemini",
                  "google", "perplexity", "deepseek".
        prompt:   The user's query to send.
        history:  Optional list of previous messages (OpenAI-format dicts).
        model:    Optional override for model name.
        *_key:    API keys for each provider.
        max_tokens: Maximum tokens for the response.

    Returns:
        The response text, or an error string prefixed with "[Error]".
    """
    provider_norm = provider.lower().strip()
    messages = list(history) if history else []
    messages.append({"role": "user", "content": prompt})
    system_msg = {"role": "system", "content": _PROVIDER_SYSTEM}

    # ── OpenAI / ChatGPT ───────────────────────────────────────────────────────
    if provider_norm in ("chatgpt", "openai", "gpt"):
        if not openai_key:
            return "[Error] No OpenAI API key configured. Add openai_api_key to config.yaml."
        try:
            from openai import OpenAI
            client = OpenAI(api_key=openai_key)
            chosen_model = model or models().openai_chat
            res = client.chat.completions.create(
                model=chosen_model,
                messages=[system_msg] + messages,
                max_tokens=max_tokens,
                timeout=20,
            )
            return res.choices[0].message.content.strip()
        except Exception as e:
            logger.error(f"[call_direct_model] OpenAI call failed: {e}")
            return f"[Error] OpenAI: {e}"

    # ── Anthropic / Claude ─────────────────────────────────────────────────────
    if provider_norm in ("claude", "anthropic"):
        if not anthropic_key:
            return "[Error] No Anthropic API key configured. Add anthropic_api_key to config.yaml."
        try:
            import anthropic as anthropic_sdk
            client = anthropic_sdk.Anthropic(api_key=anthropic_key)
            chosen_model = model or models().anthropic_smart
            res = client.messages.create(
                model=chosen_model,
                max_tokens=max_tokens,
                system=_PROVIDER_SYSTEM,
                messages=messages,
                timeout=20.0,
            )
            return res.content[0].text.strip()
        except Exception as e:
            logger.error(f"[call_direct_model] Anthropic call failed: {e}")
            return f"[Error] Anthropic: {e}"

    # ── Google Gemini ──────────────────────────────────────────────────────────
    if provider_norm in ("gemini", "google"):
        if not gemini_key:
            return "[Error] No Gemini API key configured. Add gemini_api_key to config.yaml."
        try:
            from openai import OpenAI
            client = OpenAI(
                base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                api_key=gemini_key,
            )
            chosen_model = model or models().gemini_chat[0]
            res = client.chat.completions.create(
                model=chosen_model,
                messages=[system_msg] + messages,
                max_tokens=max_tokens,
                timeout=20,
            )
            return res.choices[0].message.content.strip()
        except Exception as e:
            logger.error(f"[call_direct_model] Gemini call failed: {e}")
            return f"[Error] Gemini: {e}"

    # ── Perplexity ─────────────────────────────────────────────────────────────
    if provider_norm == "perplexity":
        if not perplexity_key:
            return "[Error] No Perplexity API key configured. Add perplexity_api_key to config.yaml."
        try:
            from openai import OpenAI
            client = OpenAI(
                base_url="https://api.perplexity.ai",
                api_key=perplexity_key,
            )
            chosen_model = model or models().perplexity_chat
            res = client.chat.completions.create(
                model=chosen_model,
                messages=[system_msg] + messages,
                max_tokens=max_tokens,
                timeout=20,
            )
            return res.choices[0].message.content.strip()
        except Exception as e:
            logger.error(f"[call_direct_model] Perplexity call failed: {e}")
            return f"[Error] Perplexity: {e}"

    # ── DeepSeek ───────────────────────────────────────────────────────────────
    if provider_norm == "deepseek":
        if not deepseek_key:
            return "[Error] No DeepSeek API key configured. Add deepseek_api_key to config.yaml."
        try:
            from openai import OpenAI
            client = OpenAI(
                base_url="https://api.deepseek.com/v1",
                api_key=deepseek_key,
            )
            chosen_model = model or models().deepseek_chat
            res = client.chat.completions.create(
                model=chosen_model,
                messages=[system_msg] + messages,
                max_tokens=max_tokens,
                timeout=30,
            )
            return res.choices[0].message.content.strip()
        except Exception as e:
            logger.error(f"[call_direct_model] DeepSeek call failed: {e}")
            return f"[Error] DeepSeek: {e}"

    return f"[Error] Proveedor desconocido: '{provider}'. Usa: chatgpt, claude, gemini, perplexity, deepseek."
