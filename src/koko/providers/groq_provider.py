import io
import json
import logging
import os
import tempfile
from typing import Optional

from koko.nlu.schemas import IntentType, ParsedIntent
from koko.providers.base import BaseNLUProvider, BaseSTTProvider

logger = logging.getLogger(__name__)

class GroqNLUProvider(BaseNLUProvider):
    """
    NLU Provider leveraging Groq Llama-3-70b via BYOK API key with structured JSON output.
    """

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv("GROQ_API_KEY")
        self._client = None
        if self.api_key and self.api_key.startswith("gsk_"):
            try:
                from openai import OpenAI
                self._client = OpenAI(
                    base_url="https://api.groq.com/openai/v1",
                    api_key=self.api_key
                )
            except Exception as e:
                logger.warning(f"Could not initialize Groq client: {e}")

    def parse_intent(self, text: str) -> ParsedIntent:
        if not self._client:
            logger.info("Groq API key not set. Using fast pattern fallback.")
            from koko.nlu.intent_parser import IntentParser
            return IntentParser().parse(text)

        system_prompt = """
You are KokoAssistant NLU Parser. Analyze user voice commands and output strictly valid JSON matching this schema:
{
  "intent": "volume_control" | "get_weather" | "web_search" | "spotify_control" | "general_chat",
  "parameters": {},
  "confidence": 0.95,
  "response_text": "text for speaker if general chat"
}
"""

        try:
            response = self._client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": text}
                ],
                temperature=0.1,
                max_tokens=150
            )

            data = json.loads(response.choices[0].message.content)
            intent_str = data.get("intent", "general_chat")
            try:
                intent_enum = IntentType(intent_str)
            except ValueError:
                intent_enum = IntentType.GENERAL_CHAT

            return ParsedIntent(
                intent=intent_enum,
                parameters=data.get("parameters", {}),
                confidence=float(data.get("confidence", 0.9)),
                response_text=data.get("response_text")
            )
        except Exception as e:
            logger.error(f"Groq NLU API error: {e}. Falling back to pattern parser.")
            from koko.nlu.intent_parser import IntentParser
            return IntentParser().parse(text)


class GroqSTTProvider(BaseSTTProvider):
    """
    STT Provider using Groq Whisper API for ultra-fast voice transcription.
    """

    def __init__(self, api_key: Optional[str] = None, model: str = "whisper-large-v3-turbo"):
        self.api_key = api_key or os.getenv("GROQ_API_KEY")
        self.set_model(model)
        self._client = None
        if self.api_key and self.api_key.startswith("gsk_"):
            try:
                from openai import OpenAI
                self._client = OpenAI(
                    base_url="https://api.groq.com/openai/v1",
                    api_key=self.api_key
                )
            except Exception as e:
                logger.warning(f"Could not initialize Groq STT client: {e}")

    def set_model(self, model: str):
        if "large-v3" in model and "turbo" not in model:
            self.model = "whisper-large-v3"
        else:
            self.model = "whisper-large-v3-turbo"

    def transcribe(self, wav_bytes: bytes) -> str:
        if not self._client or not wav_bytes:
            logger.warning("Groq STT client not initialized or empty audio bytes.")
            return ""

        try:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                tmp.write(wav_bytes)
                tmp_path = tmp.name

            with open(tmp_path, "rb") as file:
                transcription = self._client.audio.transcriptions.create(
                    file=(os.path.basename(tmp_path), file.read()),
                    model=self.model,
                    language="es",
                    response_format="text"
                )

            os.remove(tmp_path)
            result_text = str(transcription).strip()
            logger.info(f"Groq Whisper ({self.model}) Transcribed: '{result_text}'")
            return result_text
        except Exception as e:
            logger.error(f"Groq Whisper STT Error: {e}")
            return ""
