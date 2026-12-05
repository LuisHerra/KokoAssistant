import json
import logging
from typing import Optional

from koko.nlu.schemas import IntentType, ParsedIntent
from koko.providers.base import BaseNLUProvider
from koko.providers.models import models

logger = logging.getLogger(__name__)

class GeminiNLUProvider(BaseNLUProvider):
    """
    NLU Provider using Google Gemini Flash API as NLU quota fallback.
    """

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key
        self._client = None
        if api_key:
            try:
                from openai import OpenAI
                # Google Gemini supports OpenAI-compatible API endpoint
                self._client = OpenAI(
                    base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                    api_key=api_key
                )
            except Exception as e:
                logger.warning(f"Could not initialize Gemini client: {e}")

    def parse_intent(self, text: str) -> ParsedIntent:
        if not self._client:
            logger.info("Gemini API key not set. Using fast pattern fallback.")
            from koko.nlu.intent_parser import IntentParser
            return IntentParser().parse(text)

        system_prompt = """
Analyze user voice commands and output JSON:
{
  "intent": "volume_control" | "get_weather" | "web_search" | "spotify_control" | "general_chat",
  "parameters": {},
  "confidence": 0.95,
  "response_text": "text response"
}
"""
        for g_model in (*models().gemini_chat, "gemini-flash-latest"):
            try:
                response = self._client.chat.completions.create(
                    model=g_model,
                    response_format={"type": "json_object"},
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": text}
                    ],
                    temperature=0.1
                )
                data = json.loads(response.choices[0].message.content)
                return ParsedIntent(
                    intent=IntentType(data.get("intent", "general_chat")),
                    parameters=data.get("parameters", {}),
                    confidence=float(data.get("confidence", 0.9)),
                    response_text=data.get("response_text")
                )
            except Exception as e:
                logger.warning(f"Gemini NLU ({g_model}) error: {e}")

        from koko.nlu.intent_parser import IntentParser
        return IntentParser().parse(text)
