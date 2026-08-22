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
    config = load_config()
    print("=== KokoAssistant v2 — Demostración de Escalado Complejo a Agente Claude 3.5 ===")
    print(f"Active Persona: {JARVIS_PROFILE.name}")
    print(f"Claude Anthropic API: {'Configurada (' + config.anthropic_api_key[:12] + '...)' if config.anthropic_api_key else 'Falta clave ANTHROPIC_API_KEY en .env'}\n")

    def speak(text):
        print(f"🎩 Jarvis: {text}")

    orchestrator = KokoOrchestrator(
        config=config,
        persona=JARVIS_PROFILE,
        on_response_speak=speak,
        play_audio=False
    )

    test_queries = [
        "Revisa la carpeta KokoAssistant y dime si es un repositorio Git y qué rama tiene activa.",
        "Analiza las diferencias principales entre la arquitectura de Pipecat y un pipeline síncrono tradicional.",
        "Explica cómo podemos optimizar el rendimiento del detector de juegos para minimizar el consumo de CPU."
    ]

    for q in test_queries:
        print(f"\n👤 Consulta de usuario: '{q}'")
        res = orchestrator.process_user_input(q)
        time.sleep(1.0)

if __name__ == "__main__":
    main()
