import argparse
import sys

# Force UTF-8 stdout on Windows if needed
if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

try:
    from rich.console import Console
    from rich.panel import Panel
    console = Console()
    def print_msg(msg):
        console.print(msg)
except ImportError:
    def print_msg(msg):
        print(msg)

from koko.pipeline.orchestrator import KokoOrchestrator

def main():
    parser = argparse.ArgumentParser(description="KokoAssistant v2 MVP Full Pipeline Interactive Test")
    parser.add_argument("--text", type=str, help="Single query text to execute immediately")
    args = parser.parse_args()

    print_msg("[bold cyan]KokoAssistant v2 — MVP Core Pipeline Demo[/bold cyan]\n")

    def speak_output(text: str):
        print_msg(f"[bold green]Koko:[/bold green] {text}")

    orchestrator = KokoOrchestrator(on_response_speak=speak_output)

    if args.text:
        print_msg(f"[bold yellow]User:[/bold yellow] {args.text}")
        orchestrator.process_user_input(args.text)
        return

    print_msg("[dim]Ingresa tus comandos (ej: 'qué hora es', 'pon el volumen al 40', 'busca en la web sobre Python', 'pausa la música'):[/dim]\n")

    while True:
        try:
            user_input = input("User > ").strip()
            if not user_input:
                continue
            if user_input.lower() in ("exit", "salir", "quit"):
                break
            
            orchestrator.process_user_input(user_input)
            print()
        except (KeyboardInterrupt, EOFError):
            print_msg("\n[yellow]Exiting MVP demo...[/yellow]")
            break

if __name__ == "__main__":
    main()
