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
from typing import List, Optional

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
    """

    def __init__(self, complexity_threshold: float = 0.78):
        self.complexity_threshold = complexity_threshold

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
) -> str:
    """
    Try Gemini → Groq Llama → Claude Haiku in order.
    Returns the first successful response text matching the user's language.
    """
    from koko.utils.lang_detect import detect_language
    detected_lang = lang or detect_language(text)
    active_prompt = system_prompt or get_system_prompt(lang=detected_lang)

    # ── 1. Groq Llama 3.3 70B (Ultra-fast ~250ms LPU) ──────────────────────────
    if groq_key and groq_key.startswith("gsk_"):
        try:
            from openai import OpenAI
            client = OpenAI(base_url="https://api.groq.com/openai/v1", api_key=groq_key)
            res = client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[
                    {"role": "system", "content": active_prompt},
                    {"role": "user", "content": text}
                ],
                max_tokens=max_tokens,
                timeout=8,
            )
            if res.choices and res.choices[0].message.content:
                return res.choices[0].message.content.strip()
        except Exception as e:
            logger.warning(f"Groq base call failed: {e}")

    # ── 2. Gemini 2.0 Flash / 1.5 Flash ────────────────────────────────────────
    if gemini_key:
        from openai import OpenAI
        client = OpenAI(
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            api_key=gemini_key
        )
        for g_model in ("gemini-2.0-flash", "gemini-1.5-flash", "gemini-flash-latest"):
            try:
                res = client.chat.completions.create(
                    model=g_model,
                    messages=[
                        {"role": "system", "content": active_prompt},
                        {"role": "user", "content": text}
                    ],
                    max_tokens=max_tokens,
                    timeout=10,
                )
                if res.choices and res.choices[0].message.content:
                    return res.choices[0].message.content.strip()
            except Exception as e:
                err_msg = str(e)
                if "429" in err_msg or "RESOURCE_EXHAUSTED" in err_msg or "quota" in err_msg.lower():
                    logger.info("Gemini quota exceeded (429) — switching to Claude fallback.")
                    break
                logger.warning(f"Gemini model {g_model} base call failed: {e}")

    # ── 3. Claude Haiku (last resort in base layer) ────────────────────────────
    if anthropic_key and anthropic_key.startswith("sk-ant-"):
        try:
            import anthropic
            client = anthropic.Anthropic(api_key=anthropic_key)
            res = client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=max_tokens,
                system=active_prompt,
                messages=[{"role": "user", "content": text}]
            )
            return res.content[0].text.strip()
        except Exception as e:
            logger.warning(f"Claude Haiku base call failed: {e}")

    return f"No pude procesar tu solicitud: '{text}'"


def call_complex_layer(
    text: str,
    system_prompt: Optional[str] = None,
    anthropic_key: Optional[str] = None,
    gemini_key: Optional[str] = None,
    groq_key: Optional[str] = None,
    max_tokens: int = 2500,
    lang: Optional[str] = None,
) -> str:
    """
    Complex layer: Claude Sonnet 4.5 → fallback to base layer.
    """
    from koko.utils.lang_detect import detect_language
    detected_lang = lang or detect_language(text)
    active_prompt = system_prompt or get_system_prompt(mode="complex", lang=detected_lang)

    # ── Claude Sonnet 4.5 ──────────────────────────────────────────────────────
    if anthropic_key and anthropic_key.startswith("sk-ant-"):
        try:
            import anthropic
            client = anthropic.Anthropic(api_key=anthropic_key)
            res = client.messages.create(
                model="claude-sonnet-4-5",
                max_tokens=max_tokens,
                system=active_prompt,
                messages=[{"role": "user", "content": text}]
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
    )

