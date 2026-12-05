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
    ultra_mode: bool = False    # True: desactiva pattern matching y usa siempre el clasificador LLM con prompt exhaustivo
    auto_ultra: bool = True     # True: activa automáticamente el Modo Ultra (LLM) de forma silenciosa en consultas complejas o ambiguas


class WakeWordConfig(BaseModel):
    engine: str = "openwakeword"
    model_name: str = "alexa"
    threshold: float = 0.5
    sample_rate: int = 16000
    chunk_size: int = 1280


class GamingModeConfig(BaseModel):
    auto_detect: bool = True
    check_interval_seconds: float = 2.0
    stt_model_gaming: str = "small"  # STT model used in Gaming Mode. Options: "tiny", "base", "small", "medium". Smaller = less CPU/VRAM.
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
    # Model selection for NLU classification and AI response generation.
    # Accepted values: "auto" (default fallback chain), "claude-haiku", "claude-sonnet", "groq", "gemini"
    nlu_classifier_model: str = "auto"   # Model used for intent classification (NLU)
    response_model: str = "auto"         # Model used for conversational AI responses


class FilesystemConfig(BaseModel):
    scope: str = "restricted"            # "restricted" (default, safe) | "extended"
    # Only used when scope=restricted. Empty = usual user folders
    # (Desktop, Documents, Downloads, Pictures, Music, Videos; see permissions.default_user_folders)
    allowed_paths: List[str] = Field(default_factory=list)
    denied_paths: List[str] = Field(default_factory=list)    # Always blocked regardless of scope
    audit_log: bool = True               # Append-only audit log at ~/.koko/audit.jsonl


class AutomationsConfig(BaseModel):
    clipboard_hotkey: str = "ctrl+alt+k"           # Hotkey to capture selected text as context
    clipboard_enabled: bool = True                  # Enable/disable clipboard hotkey watcher
    whatsapp_contacts: Dict[str, str] = Field(      # Name → phone number (+countrycode...)
        default_factory=dict
    )


class MacroConfig(BaseModel):
    name: str
    description: str = ""
    triggers: List[str] = Field(default_factory=list)
    commands: List[str] = Field(default_factory=list)
    enabled: bool = True


class ModelsConfig(BaseModel):
    """
    Cloud model IDs (BYOK). Everything is overridable in config.yaml under `models:`,
    so a model can be updated without touching code. Lists are fallback chains
    (tried in order).
    """
    anthropic_fast: str = "claude-haiku-4-5-20251001"     # NLU, quick answers, search
    anthropic_smart: str = "claude-sonnet-4-5"            # complex layer, dev tasks
    groq_chat: List[str] = Field(default_factory=lambda: ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"])
    groq_nlu: List[str] = Field(default_factory=lambda: ["llama-3.3-70b-versatile", "openai/gpt-oss-20b"])
    groq_stt: str = "whisper-large-v3-turbo"
    gemini_chat: List[str] = Field(default_factory=lambda: ["gemini-2.5-flash", "gemini-3.5-flash-lite"])
    gemini_lite: str = "gemini-3.5-flash-lite"            # NLU (2.0-flash-lite was retired by Google)
    gemini_research: str = "gemini-3.5-flash-lite"        # web_research / ACP
    gemini_vision: List[str] = Field(default_factory=lambda: ["gemini-3.5-flash-lite", "gemini-2.5-flash"])
    openai_chat: str = "gpt-4o"
    perplexity_chat: str = "sonar"
    deepseek_chat: str = "deepseek-chat"


class AppConfig(BaseModel):
    assistant: AssistantConfig = Field(default_factory=AssistantConfig)
    models: ModelsConfig = Field(default_factory=ModelsConfig)
    wakeword: WakeWordConfig = Field(default_factory=WakeWordConfig)
    gaming_mode: GamingModeConfig = Field(default_factory=GamingModeConfig)
    providers: ProvidersConfig = Field(default_factory=ProvidersConfig)
    filesystem: FilesystemConfig = Field(default_factory=FilesystemConfig)
    automations: AutomationsConfig = Field(default_factory=AutomationsConfig)
    macros: List[MacroConfig] = Field(default_factory=list)
    groq_api_key: Optional[str] = None
    gemini_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None
    serper_api_key: Optional[str] = None     # Serper.dev (Google search)
    openai_api_key: Optional[str] = None     # OpenAI ChatGPT (gpt-4o, gpt-4o-mini)
    perplexity_api_key: Optional[str] = None # Perplexity AI (sonar, sonar-pro)
    deepseek_api_key: Optional[str] = None   # DeepSeek (deepseek-chat, deepseek-reasoner)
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
    
    # Auto-initialize config.yaml and .env from example templates on first run
    root_dir = Path(__file__).resolve().parent.parent.parent
    local_cfg = Path("config.yaml")
    example_cfg = Path("config.example.yaml")
    if not local_cfg.exists() and example_cfg.exists():
        try:
            import shutil
            shutil.copy(example_cfg, local_cfg)
        except Exception:
            pass

    local_env = Path(".env")
    example_env = Path(".env.example")
    if not local_env.exists() and example_env.exists():
        try:
            import shutil
            shutil.copy(example_env, local_env)
        except Exception:
            pass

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
    raw_openai = data.get("api_keys", {}).get("openai")
    raw_perplexity = data.get("api_keys", {}).get("perplexity")
    raw_deepseek = data.get("api_keys", {}).get("deepseek")

    groq_key = _clean_key(raw_groq, "GROQ_API_KEY")
    gemini_key = _clean_key(raw_gemini, "GEMINI_API_KEY")
    anthropic_key = _clean_key(raw_anthropic, "ANTHROPIC_API_KEY")
    serper_key = _clean_key(raw_serper, "SERPER_API_KEY")
    openai_key = _clean_key(raw_openai, "OPENAI_API_KEY")
    perplexity_key = _clean_key(raw_perplexity, "PERPLEXITY_API_KEY")
    deepseek_key = _clean_key(raw_deepseek, "DEEPSEEK_API_KEY")

    fs_data = data.get("filesystem", {})
    automations_data = data.get("automations", {}) or {}
    # whatsapp_contacts may be None in YAML when all entries are commented out
    if "whatsapp_contacts" in automations_data and automations_data["whatsapp_contacts"] is None:
        automations_data["whatsapp_contacts"] = {}

    macros_raw = data.get("macros", []) or []
    parsed_macros = []
    for m in macros_raw:
        if isinstance(m, dict):
            parsed_macros.append(MacroConfig(**m))
        elif isinstance(m, MacroConfig):
            parsed_macros.append(m)

    return AppConfig(
        assistant=AssistantConfig(**data.get("assistant", {})),
        wakeword=WakeWordConfig(**data.get("wakeword", {})),
        gaming_mode=GamingModeConfig(**data.get("gaming_mode", {})),
        providers=ProvidersConfig(**data.get("providers", {})),
        filesystem=FilesystemConfig(**fs_data),
        automations=AutomationsConfig(**automations_data),
        macros=parsed_macros,
        groq_api_key=groq_key,
        gemini_api_key=gemini_key,
        anthropic_api_key=anthropic_key,
        serper_api_key=serper_key,
        openai_api_key=openai_key,
        perplexity_api_key=perplexity_key,
        deepseek_api_key=deepseek_key,
        voice_auth_enabled=data.get("voice_auth_enabled", False),
    )
