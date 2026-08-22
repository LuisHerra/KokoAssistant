import sys
import time

if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

from koko.config import load_config
from koko.core.persona import JARVIS_PROFILE
from koko.pipeline.continuous_voice import ContinuousVoicePipeline
from koko.pipeline.orchestrator import KokoOrchestrator

def main():
    config = load_config()
    print("=== KokoAssistant v2 — Continuous Streaming Voice Mode (Estilo ChatGPT Voice Mode) ===")
    print(f"Active Persona: {JARVIS_PROFILE.name} | Voice: {JARVIS_PROFILE.voice_id_es}")
    print(f"Groq Whisper STT: {'Configured' if config.groq_api_key else 'Missing'}")
    print(f"Groq Llama / Gemini BYOK LLM: {'Configured' if config.groq_api_key or config.gemini_api_key else 'Missing'}\n")

    def speak(text):
        print(f"🎩 Jarvis: {text}")

    orchestrator = KokoOrchestrator(
        config=config,
        persona=JARVIS_PROFILE,
        on_response_speak=speak
    )

    pipeline = ContinuousVoicePipeline(
        orchestrator=orchestrator,
        silence_duration_seconds=0.8,
        energy_threshold=300.0
    )

    print("🎙️ El micrófono está activo en STREAM CONTINUO. Habla libremente como en ChatGPT Voice Mode.")
    print("Presiona Ctrl+C para salir.\n")

    pipeline.start()

    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nDeteniendo Stream Continuo de Voz...")
        pipeline.stop()
        print("Hasta luego!")

if __name__ == "__main__":
    main()
