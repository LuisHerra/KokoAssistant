import argparse
import sys
import time

if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

from koko.config import load_config
from koko.core.game_detector import AssistantMode
from koko.pipeline.orchestrator import KokoOrchestrator

def main():
    parser = argparse.ArgumentParser(description="KokoAssistant v2 Mode Router & Cloud BYOK Demo")
    parser.add_argument("--simulate-game", action="store_true", help="Simulate a gaming process in foreground")
    args = parser.parse_args()

    config = load_config()
    print("=== KokoAssistant v2 — Mode Router & Cloud BYOK Demo ===")
    print(f"Groq API Key Configured: {'YES' if config.groq_api_key else 'NO'}")
    print(f"Gemini API Key Configured: {'YES' if config.gemini_api_key else 'NO'}\n")

    def speak(text):
        print(f"🤖 Koko: {text}")

    orchestrator = KokoOrchestrator(config=config, on_response_speak=speak)

    if args.simulate_game:
        print("🎮 SIMULATING GAME IN FOREGROUND (FortniteClient-Win64-Shipping.exe)...")
        orchestrator.game_detector.get_foreground_process_name = lambda: "FortniteClient-Win64-Shipping.exe"
    else:
        print("🖥️ STANDARD DESKTOP FOREGROUND (Explorer / Code)...")

    current_mode = orchestrator.game_detector.check_mode()
    print(f"Active Mode: {current_mode.value.upper()}\n")

    queries = [
        "qué hora es",
        "pon el volumen al 35%",
        "busca en la web sobre la teoría de la relatividad",
        "cuál es el clima en Barcelona"
    ]

    for q in queries:
        print(f"User > {q}")
        t_start = time.perf_counter()
        res = orchestrator.process_user_input(q)
        t_ms = (time.perf_counter() - t_start) * 1000.0
        print(f"⏱️ Turn latency: {t_ms:.1f} ms\n")

    summary = orchestrator.telemetry.get_summary()
    print(f"📊 Telemetry Summary: {summary}")

if __name__ == "__main__":
    main()
