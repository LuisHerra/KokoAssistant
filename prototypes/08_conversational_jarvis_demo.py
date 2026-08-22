import argparse
import sys

if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

from koko.core.persona import JARVIS_PROFILE
from koko.pipeline.orchestrator import KokoOrchestrator

def main():
    print("=== KokoAssistant v2 — Conversational Jarvis Persona Demo ===")
    print(f"Active Persona: {JARVIS_PROFILE.name} | Voice: {JARVIS_PROFILE.voice_id_es}")
    print(f"Silence Timeout: {JARVIS_PROFILE.silence_timeout_seconds}s | Barge-in: {JARVIS_PROFILE.barge_in_sensitivity}\n")

    def jarvis_speak(text):
        print(f"🎩 {JARVIS_PROFILE.name}: {text}")

    orchestrator = KokoOrchestrator(
        persona=JARVIS_PROFILE,
        on_response_speak=jarvis_speak
    )

    queries = [
        "qué hora es",
        "pon el volumen al 45%",
        "cuál es el clima en Madrid",
        "analizar repositorio git"
    ]

    for q in queries:
        print(f"User > {q}")
        orchestrator.process_user_input(q)
        print()

    print("📊 Complete Telemetry Summary:")
    print(orchestrator.telemetry.get_summary())

if __name__ == "__main__":
    main()
