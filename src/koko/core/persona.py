from typing import Optional
from pydantic import BaseModel, Field

class PersonaProfile(BaseModel):
    name: str = "Jarvis"
    voice_id: str = "en-GB-RyanNeural"  # or es-ES-AlvaroNeural for Spanish Jarvis
    voice_id_es: str = "es-ES-AlvaroNeural"
    system_prompt: str = "Eres Jarvis, un asistente personal de voz altamente eficiente, conciso y elegante. No uses emoticonos ni emojis."
    silence_timeout_seconds: float = 1.2
    barge_in_sensitivity: float = 0.7  # 0.0 to 1.0


JARVIS_PROFILE = PersonaProfile(
    name="Jarvis",
    voice_id="en-GB-RyanNeural",
    voice_id_es="es-ES-AlvaroNeural",
    system_prompt="Eres Jarvis. Responde con elegancia, precisión y la máxima brevedad posible. No uses emoticonos ni emojis.",
    silence_timeout_seconds=1.0,
    barge_in_sensitivity=0.8
)

KOKO_PROFILE = PersonaProfile(
    name="Koko",
    voice_id="es-ES-ElviraNeural",
    voice_id_es="es-ES-ElviraNeural",
    system_prompt="Eres Koko, una asistente conversacional amable y servicial. No uses emoticonos ni emojis.",
    silence_timeout_seconds=1.5,
    barge_in_sensitivity=0.5
)
