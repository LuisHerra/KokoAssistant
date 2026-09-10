from typing import Optional
from pydantic import BaseModel, Field

class PersonaProfile(BaseModel):
    name: str = "Jarvis"
    voice_id: str = "en-GB-RyanNeural"  # or es-ES-AlvaroNeural for Spanish Jarvis
    voice_id_es: str = "es-ES-AlvaroNeural"
    system_prompt: str = ""
    silence_timeout_seconds: float = 1.2
    barge_in_sensitivity: float = 0.7  # 0.0 to 1.0
    verbosity: str = "concise"
    ultra_mode: bool = False


JARVIS_PROFILE = PersonaProfile(
    name="Jarvis",
    voice_id="en-GB-RyanNeural",
    voice_id_es="es-ES-AlvaroNeural",
    system_prompt="",
    silence_timeout_seconds=1.0,
    barge_in_sensitivity=0.8
)

KOKO_PROFILE = PersonaProfile(
    name="Koko",
    voice_id="es-ES-ElviraNeural",
    voice_id_es="es-ES-ElviraNeural",
    system_prompt="",
    silence_timeout_seconds=1.5,
    barge_in_sensitivity=0.5
)
