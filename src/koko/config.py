import os
import yaml
from pathlib import Path
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class AssistantConfig(BaseModel):
    name: str = "Koko"
    language: str = "es"
    fallback_languages: List[str] = Field(default_factory=lambda: ["en", "fr"])
    verbosity: str = "concise"  # "concise" (1-2 frases para voz) | "detailed" (explicativa)


class WakeWordConfig(BaseModel):
    engine: str = "openwakeword"
    model_name: str = "alexa"
    threshold: float = 0.5
    sample_rate: int = 16000
    chunk_size: int = 1280


class GamingModeConfig(BaseModel):
    auto_detect: bool = True
    check_interval_seconds: float = 2.0
    game_executables: List[str] = Field(default_factory=lambda: [
        "FortniteClient-Win64-Shipping.exe",
        "Valorant-Win64-Shipping.exe",
        "League of Legends.exe",
        "CS2.exe",
        "Overwatch.exe",
    ])


class ProvidersConfig(BaseModel):
    stt_cloud: str = "groq_whisper"
    stt_local: str = "faster_whisper"
    stt_model: str = "medium"  # Default: "medium" (heavier, higher transcription accuracy). Options: "tiny", "base", "small", "medium", "large-v3-turbo", "large-v3"
    stt_device: str = "auto"   # "auto", "cpu", "cuda"
    stt_compute_type: str = "auto"  # "auto", "int8", "float16", "float32"
    nlu: str = "groq_llama"
    tts_cloud: str = "edge_tts"
    tts_local: str = "piper"


class FilesystemConfig(BaseModel):
    scope: str = "extended"              # "restricted" | "extended"
    allowed_paths: List[str] = Field(default_factory=list)   # Only used when scope=restricted
    denied_paths: List[str] = Field(default_factory=list)    # Always blocked regardless of scope
    audit_log: bool = True               # Append-only audit log at ~/.koko/audit.jsonl


class AppConfig(BaseModel):
    assistant: AssistantConfig = Field(default_factory=AssistantConfig)
    wakeword: WakeWordConfig = Field(default_factory=WakeWordConfig)
    gaming_mode: GamingModeConfig = Field(default_factory=GamingModeConfig)
    providers: ProvidersConfig = Field(default_factory=ProvidersConfig)
    filesystem: FilesystemConfig = Field(default_factory=FilesystemConfig)
    groq_api_key: Optional[str] = None
    gemini_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None
    serper_api_key: Optional[str] = None     # Serper.dev (Google search)
    voice_auth_enabled: bool = False         # False = solo-user mode (auto-approve elevations)


def _clean_key(key: Optional[str], env_var_name: str) -> Optional[str]:
    env_val = os.getenv(env_var_name)
    if env_val and not env_val.startswith("${") and len(env_val) > 5:
        return env_val
    if key and not key.startswith("${") and len(key) > 5:
        return key
    return None


def load_config(config_path: Optional[str] = None) -> AppConfig:
    """
    Loads AppConfig from YAML file and environment variables with strict key resolution.
    """
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except Exception:
        pass

    data: Dict[str, Any] = {}
    
    paths_to_check = [
        config_path,
        "config.yaml",
        "config.example.yaml"
    ]
    
    for p in paths_to_check:
        if p and Path(p).exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f) or {}
                break
            except Exception:
                pass

    raw_groq = data.get("api_keys", {}).get("groq")
    raw_gemini = data.get("api_keys", {}).get("gemini")
    raw_anthropic = data.get("api_keys", {}).get("anthropic")
    raw_serper = data.get("api_keys", {}).get("serper")

    groq_key = _clean_key(raw_groq, "GROQ_API_KEY")
    gemini_key = _clean_key(raw_gemini, "GEMINI_API_KEY")
    anthropic_key = _clean_key(raw_anthropic, "ANTHROPIC_API_KEY")
    serper_key = _clean_key(raw_serper, "SERPER_API_KEY")

    fs_data = data.get("filesystem", {})

    return AppConfig(
        assistant=AssistantConfig(**data.get("assistant", {})),
        wakeword=WakeWordConfig(**data.get("wakeword", {})),
        gaming_mode=GamingModeConfig(**data.get("gaming_mode", {})),
        providers=ProvidersConfig(**data.get("providers", {})),
        filesystem=FilesystemConfig(**fs_data),
        groq_api_key=groq_key,
        gemini_api_key=gemini_key,
        anthropic_api_key=anthropic_key,
        serper_api_key=serper_key,
        voice_auth_enabled=data.get("voice_auth_enabled", False),
    )
