import sys
import time

if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

from koko.config import load_config
from koko.pipeline.orchestrator import KokoOrchestrator

def main():
    print("=== KokoAssistant v2 — Permission Broker & ACP Agent Demo ===")
    
    def on_confirm_prompt(req):
        print(f"\n⚠️  [PERMISSION PROMPT] The tool '{req.tool_name}' requires approval to run with params: {req.parameters}")
        print("    Auto-approving for demo purposes...\n")
        return True

    def speak(text):
        print(f"🤖 Koko: {text}")

    orchestrator = KokoOrchestrator(
        on_response_speak=speak,
        on_permission_prompt=on_confirm_prompt
    )

    print("1. Standard query (Permission Level: READ_ONLY):")
    orchestrator.process_user_input("qué hora es")
    print()

    print("2. Software engineering task via ACP (Permission Level: CONFIRM):")
    orchestrator.process_user_input("analizar repositorio git")
    print()

if __name__ == "__main__":
    main()
