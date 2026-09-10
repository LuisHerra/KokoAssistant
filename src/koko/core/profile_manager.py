"""
Profile Manager for KokoAssistant.

Allows creating, managing, and switching between different AI profiles/instances
(e.g., 'Koko' friendly assistant vs 'JARVIS' technical/formal assistant vs 'Estudio'),
each with its own:
- Name and Icon
- Personality / System Prompt
- Voice ID and reading speed
- Response Verbosity
- Dedicated Persistent Core Memory
- Active Extensions
"""

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

PROFILES_FILE = Path.home() / ".koko" / "profiles.json"


class UserProfile(BaseModel):
    id: str
    name: str
    icon: str = "user"
    description: str = ""
    system_prompt: str = ""
    voice_id: str = "es-ES-ElviraNeural"
    voice_rate: float = 1.0
    verbosity: str = "concise"  # "concise" | "normal" | "detailed"
    ultra_mode: bool = False
    core_memory: str = ""
    active_extensions: List[str] = Field(default_factory=lambda: ["email", "youtube", "weather", "music"])
    is_active: bool = False


DEFAULT_PROFILES: List[UserProfile] = [
    UserProfile(
        id="koko",
        name="Koko",
        icon="user",
        description="Asistente general, cercana, rápida y amigable.",
        system_prompt="",
        voice_id="es-ES-ElviraNeural",
        voice_rate=1.0,
        verbosity="concise",
        ultra_mode=False,
        core_memory="",
        active_extensions=["email", "youtube", "weather", "music"],
        is_active=True,
    ),
    UserProfile(
        id="jarvis",
        name="JARVIS",
        icon="shield",
        description="Asistente de alta precisión, sofisticado, técnico y formal.",
        system_prompt="",
        voice_id="es-ES-AlvaroNeural",
        voice_rate=1.0,
        verbosity="concise",
        ultra_mode=True,
        core_memory="",
        active_extensions=["email", "youtube", "weather", "music"],
        is_active=False,
    ),
]


class ProfileManager:
    """Manages AI profiles saved to ~/.koko/profiles.json."""

    def __init__(self, filepath: Optional[Path] = None):
        self.filepath = filepath or PROFILES_FILE
        self._profiles: List[UserProfile] = []
        self._load()

    def _load(self):
        self.filepath.parent.mkdir(parents=True, exist_ok=True)
        if not self.filepath.exists():
            self._profiles = [p.model_copy() for p in DEFAULT_PROFILES]
            self._save()
            return

        try:
            with open(self.filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list) and len(data) > 0:
                    self._profiles = [UserProfile(**item) for item in data]
                else:
                    self._profiles = [p.model_copy() for p in DEFAULT_PROFILES]
                    self._save()
        except Exception as e:
            logger.warning(f"[ProfileManager] Error loading profiles: {e}. Using defaults.")
            self._profiles = [p.model_copy() for p in DEFAULT_PROFILES]
            self._save()

        # Migrate legacy default Spanish prompts to empty string so user-chosen language isn't forced to Spanish
        LEGACY_DEFAULT_PROMPTS = {
            "Eres Koko, una asistente de inteligencia artificial personal, amable, proactiva y resolutiva. Responde de forma directa, útil y cercana.",
            "Eres JARVIS, un sistema de inteligencia artificial sofisticado, analítico, formal y de máxima precisión. Responde con elegancia técnica, brevedad y profesionalidad.",
            "Eres Jarvis, un asistente personal de voz altamente eficiente, conciso y elegante. No uses emoticonos ni emojis.",
            "Eres Koko en modo Jarvis. Responde con elegancia, precisión y la máxima brevedad posible. Tienes integración completa con el sistema operativo, automatizaciones y visión multimodal. No uses emoticonos ni emojis.",
            "Eres Koko, una asistente conversacional amable y servicial. No uses emoticonos ni emojis."
        }
        modified = False
        for p in self._profiles:
            if p.system_prompt in LEGACY_DEFAULT_PROMPTS:
                p.system_prompt = ""
                modified = True

        # Ensure at least one profile is active
        if not any(p.is_active for p in self._profiles) and len(self._profiles) > 0:
            self._profiles[0].is_active = True
            modified = True

        if modified:
            self._save()

    def _save(self):
        try:
            self.filepath.parent.mkdir(parents=True, exist_ok=True)
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump([p.model_dump() for p in self._profiles], f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.error(f"[ProfileManager] Error saving profiles: {e}")

    def list_profiles(self) -> List[UserProfile]:
        return [p.model_copy() for p in self._profiles]

    def get_profile(self, profile_id: str) -> Optional[UserProfile]:
        for p in self._profiles:
            if p.id.lower() == profile_id.lower() or p.name.lower() == profile_id.lower():
                return p.model_copy()
        return None

    def get_active_profile(self) -> UserProfile:
        for p in self._profiles:
            if p.is_active:
                return p.model_copy()
        if self._profiles:
            self._profiles[0].is_active = True
            self._save()
            return self._profiles[0].model_copy()
        default = DEFAULT_PROFILES[0].model_copy()
        default.is_active = True
        return default

    def set_active_profile(self, profile_id: str) -> Optional[UserProfile]:
        found = False
        target = None
        for p in self._profiles:
            if p.id == profile_id:
                p.is_active = True
                found = True
                target = p
            else:
                p.is_active = False

        if found and target:
            self._save()
            return target.model_copy()
        return None

    def save_profile(self, data: Dict[str, Any]) -> UserProfile:
        pid = str(data.get("id") or "").strip().lower()
        if not pid:
            name = str(data.get("name") or "Nuevo Perfil").strip()
            pid = name.lower().replace(" ", "_")

        # Ensure unique id
        data["id"] = pid

        existing_index = next((i for i, p in enumerate(self._profiles) if p.id == pid), None)
        if existing_index is not None:
            # Update existing
            cur = self._profiles[existing_index].model_dump()
            cur.update(data)
            updated = UserProfile(**cur)
            self._profiles[existing_index] = updated
            self._save()
            return updated.model_copy()
        else:
            # Create new
            new_profile = UserProfile(**data)
            self._profiles.append(new_profile)
            self._save()
            return new_profile.model_copy()

    def delete_profile(self, profile_id: str) -> bool:
        if len(self._profiles) <= 1:
            return False  # Cannot delete last profile

        initial_len = len(self._profiles)
        target = next((p for p in self._profiles if p.id == profile_id), None)
        if not target:
            return False

        was_active = target.is_active
        self._profiles = [p for p in self._profiles if p.id != profile_id]

        if was_active and len(self._profiles) > 0:
            self._profiles[0].is_active = True

        self._save()
        return len(self._profiles) < initial_len


_instance: Optional[ProfileManager] = None


def get_profile_manager() -> ProfileManager:
    global _instance
    if _instance is None:
        _instance = ProfileManager()
    return _instance
