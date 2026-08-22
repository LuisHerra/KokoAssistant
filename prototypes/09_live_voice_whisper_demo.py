import argparse
import sys
import time

if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

from koko.config import load_config
from koko.core.persona import JARVIS_PROFILE
from koko.pipeline.orchestrator import KokoOrchestrator

def main():
    parser = argparse.ArgumentParser(description="KokoAssistant v2 Live Voice & Microphone Demo")
    parser.add_argument("--listen", action="store_true", help="Record audio directly from microphone")
    args = parser.parse_args()

    config = load_config()
    print("=== KokoAssistant v2 — Live Voice & Jarvis AI Agent ===")
    print(f"Active Persona: {JARVIS_PROFILE.name} | Voice: {JARVIS_PROFILE.voice_id_es}")
    print(f"Groq Whisper STT: {'Configured' if config.groq_api_key else 'Missing'}\n")

    def speak(text):
        print(f"🎩 Jarvis: {text}")

    orchestrator = KokoOrchestrator(
        config=config,
        persona=JARVIS_PROFILE,
        on_response_speak=speak
    )

    if args.listen:
        print("🎙️ Presiona ENTER para hablarle a Jarvis por el micrófono (grabación de 4s):")
        while True:
            try:
                input("\n[Presiona ENTER para hablar] ")
                print("🎙️ Grabando... Habla ahora!")
                orchestrator.listen_and_process(duration_seconds=4.0)
            except (KeyboardInterrupt, EOFError):
                print("\nExiting Live Voice Demo...")
                break
    else:
        print("Escribe tus consultas o ejecuta con '--listen' para usar tu micrófono:\n")
        while True:
            try:
                user_input = input("👤 User > ").strip()
                if not user_input:
                    continue
                if user_input.lower() in ("exit", "salir", "quit"):
                    break
                
                orchestrator.process_user_input(user_input)
                print()
            except (KeyboardInterrupt, EOFError):
                print("\nExiting Jarvis Demo...")
                break

if __name__ == "__main__":
    main()
