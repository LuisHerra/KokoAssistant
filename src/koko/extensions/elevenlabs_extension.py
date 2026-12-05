"""
ElevenLabs plugin: Koko's voice through ElevenLabs (BYOK).

When it's enabled and has an API key, koko.providers.tts_router uses it as the
primary engine; if it fails (no credit, no network) it falls back to Edge TTS → pyttsx3.
"""
from typing import Any, Dict

from koko.extensions.base import BaseExtension, ExtensionConfigField, ExtensionMetadata
from koko.providers.elevenlabs_provider import DEFAULT_MODEL, PREMADE_VOICES, ElevenLabsTTSProvider


class ElevenLabsExtension(BaseExtension):
    metadata = ExtensionMetadata(
        id="elevenlabs_tts",
        name="ElevenLabs",
        description="Voz de Koko con ElevenLabs (requiere tu API key). Si falla, Koko vuelve a la voz por defecto.",
        icon="AudioLines",
        category="voice",
        version="1.0.0",
        author="Koko",
        config_fields=[
            ExtensionConfigField(name="api_key", label="API key", type="password", required=True,
                                 description="elevenlabs.io → Profile → API keys"),
            ExtensionConfigField(name="voice", label="Voz", type="select", default="George",
                                 options=list(PREMADE_VOICES), description="Voces que funcionan también en el plan gratuito"),
            ExtensionConfigField(name="voice_id", label="Voice ID propio (opcional)", type="text", default="",
                                 description="Para una voz tuya o clonada; si lo rellenas, sustituye a la de arriba"),
            ExtensionConfigField(name="model_id", label="Modelo", type="select", default=DEFAULT_MODEL,
                                 options=["eleven_flash_v2_5", "eleven_multilingual_v2", "eleven_turbo_v2_5", "eleven_v3"],
                                 description="flash: más rápido · multilingual v2: más natural"),
        ],
        voice_triggers=[],
    )

    def build_provider(self) -> ElevenLabsTTSProvider:
        return ElevenLabsTTSProvider(
            api_key=self.config.get("api_key", ""),
            voice_id=(self.config.get("voice_id") or "").strip()
            or PREMADE_VOICES.get(self.config.get("voice") or "George", PREMADE_VOICES["George"]),
            model_id=self.config.get("model_id") or DEFAULT_MODEL,
        )

    def execute_action(self, action: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        if action in ("test", "probar"):
            return self.test_connection()
        return {"success": False, "message": "ElevenLabs se usa automáticamente como voz de Koko."}

    def test_connection(self) -> Dict[str, Any]:
        if not self.is_configured():
            return {"success": False, "message": "Falta la API key."}
        return self.build_provider().test()
