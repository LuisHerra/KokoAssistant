import argparse
import sys
import time
from typing import Optional

from koko.config import load_config
from koko.core.persona import JARVIS_PROFILE
from koko.pipeline.continuous_voice import ContinuousVoicePipeline
from koko.pipeline.orchestrator import KokoOrchestrator

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

try:
    from rich.console import Console
    console = Console()
    def print_msg(msg: str):
        try:
            console.print(msg)
        except Exception:
            print(msg)
except ImportError:
    def print_msg(msg: str):
        print(msg)


class KokoCLIClient:
    """
    Headless CLI Client for KokoAssistant v2 supporting text, push-to-talk, and continuous streaming voice mode.
    """

    def __init__(
        self,
        config_path: Optional[str] = None,
        port: Optional[int] = None,
        play_audio: bool = True,
        output_json: bool = False,
    ):
        self.config = load_config(config_path)
        self.port = port
        self.output_json = output_json
        self.orchestrator = KokoOrchestrator(
            config=self.config,
            persona=JARVIS_PROFILE,
            on_response_speak=self._handle_speak if not output_json else None,
            play_audio=play_audio,
            # Dangerous actions: ask in the terminal if there's an interactive user.
            # Without a TTY (e.g. JSON subprocess from the daemon) the action is left
            # pending and never executes on its own.
            on_confirm_action=self._confirm_in_terminal if (not output_json and sys.stdin.isatty()) else None,
        )
        self.continuous_pipeline: Optional[ContinuousVoicePipeline] = None

    @staticmethod
    def _confirm_in_terminal(info: dict) -> bool:
        print_msg(f"[bold yellow]{info.get('title', '¿Confirmar?')}[/bold yellow] {info.get('detail', '')}")
        try:
            answer = input(f"  {info.get('confirm_label', 'Confirmar')}? [s/N] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return False
        return answer in ("s", "si", "sí", "y", "yes")

    def _handle_speak(self, text: str):
        print_msg(f"[bold cyan]Koko:[/bold cyan] {text}")

    def process_text(self, text: str) -> str:
        import json
        res = self.orchestrator.process_user_input(text)
        result_text = res.result_text if hasattr(res, "result_text") else str(res)
        debug_steps = (res.data or {}).get("debug_steps", []) if hasattr(res, "data") and res.data else []

        transfer_info = (res.data or {}).get("transfer") if hasattr(res, "data") and res.data else None
        if self.output_json:
            print(json.dumps({
                "status": "ok" if res.success else "error",
                "result_text": result_text,
                "debug_steps": debug_steps,
                "transfer": transfer_info,
                "error": res.error if hasattr(res, "error") else None,
            }, ensure_ascii=False))
            return result_text

        if hasattr(res, "data") and res.data and "debug_steps" in res.data:
            print_msg("[bold magenta]─── [AGENT DEBUG TRACE] ───[/bold magenta]")
            for step in res.data["debug_steps"]:
                s_type = step.get("step", "")
                if s_type == "language_detection":
                    print_msg(f"  [dim]Idioma detectado:[/dim] [cyan]{step.get('language')}[/cyan]")
                elif s_type == "system_inspection":
                    details = step.get('details', '')
                    first_line = details.splitlines()[0] if details else ""
                    print_msg(f"  [dim]Inspección local:[/dim] [yellow]{first_line}[/yellow]")
                elif s_type == "ai_routing":
                    print_msg(f"  [dim]Ruta AI:[/dim] Capa [bold cyan]{step.get('target_layer')}[/bold cyan] (Complejidad: {step.get('complexity')})")
                elif s_type == "intent_parsed":
                    print_msg(f"  [dim]Intent:[/dim] [green]{step.get('intent')}[/green] (Conf: {step.get('confidence')})")
                elif s_type == "tool_executed":
                    path_str = f" → [yellow]{step.get('path')}[/yellow]" if step.get('path') else ""
                    print_msg(f"  [dim]Herramienta:[/dim] [bold green]{step.get('tool')}[/bold green] ({step.get('latency_ms')} ms){path_str}")
                elif s_type == "layer_escalation":
                    print_msg(f"  [dim]Escalado de Capa:[/dim] [bold red]{step.get('target_layer')}[/bold red] (Razón: {step.get('reason')})")
            print_msg("[bold magenta]───────────────────────────[/bold magenta]")
        return result_text

    def run_continuous_stream(self):
        print_msg("[bold green]KokoAssistant v2 — Continuous Streaming Voice Mode[/bold green]")
        print_msg("[MIC ACTIVE] [bold yellow]El microfono esta activo en STREAM CONTINUO. Habla directamente.[/bold yellow]")
        print_msg("[SHORTCUTS] [bold cyan]Presiona 'M' o 'Espacio' para MUTE/DESMUTEAR, o di 'silencio' / 'desmutea' por voz.[/bold cyan]")
        print_msg("Presiona Ctrl+C para salir.\n")

        self.continuous_pipeline = ContinuousVoicePipeline(
            orchestrator=self.orchestrator,
            silence_duration_seconds=0.8,
            energy_threshold=300.0
        )
        self.continuous_pipeline.start()

        try:
            try:
                import msvcrt
                has_msvcrt = True
            except ImportError:
                has_msvcrt = False

            while True:
                if has_msvcrt and msvcrt.kbhit():
                    ch = msvcrt.getch()
                    if ch in (b'm', b'M', b' ', b'\r'):
                        muted = self.continuous_pipeline.toggle_mute()
                        if muted:
                            print_msg("[bold red][MUTED] Microfono silenciado (Presiona 'M' o Espacio para reactivar)[/bold red]")
                        else:
                            print_msg("[bold green][MIC ACTIVE] Microfono activo (Habla libremente)[/bold green]")
                time.sleep(0.05)
        except KeyboardInterrupt:
            print_msg("\nCerrando stream de voz.")
            self.continuous_pipeline.stop()

    def run_interactive(self):
        print_msg("[bold green]KokoAssistant v2 — Headless Console CLI Client[/bold green]")
        print_msg("Ingresa tus comandos (ej: 'que hora es', 'volumen 30', escribe '[bold yellow]stream[/bold yellow]' o '[bold yellow]mic[/bold yellow]' para hablar por el microfono, o 'salir'):\n")
        
        while True:
            try:
                user_input = input("koko> ").strip()
                if not user_input:
                    continue
                
                if user_input.lower() in ("salir", "exit", "quit"):
                    print_msg("Hasta luego!")
                    break

                if user_input.lower() in ("stream", "continuo", "live"):
                    self.run_continuous_stream()
                elif user_input.lower() in ("mic", "voz", "hablar"):
                    print_msg("[MIC] [bold yellow]Grabando microfono (4s)... Habla ahora![/bold yellow]")
                    self.orchestrator.listen_and_process(duration_seconds=4.0)
                else:
                    self.process_text(user_input)

            except (KeyboardInterrupt, EOFError):
                print_msg("\nCerrando cliente CLI.")
                break

    def run_single(self, text: str):
        self.process_text(text)


def main():
    parser = argparse.ArgumentParser(description="KokoAssistant v2 CLI Client")
    parser.add_argument("--text", type=str, help="Single command input")
    parser.add_argument("--config", type=str, help="Custom configuration path")
    parser.add_argument("--listen", action="store_true", help="Record audio directly from microphone (4s)")
    parser.add_argument("--stream", action="store_true", help="Continuous full-duplex streaming voice mode (ChatGPT Voice Mode)")
    parser.add_argument("--no-audio", action="store_true", help="Disable TTS audio playback through speakers")
    parser.add_argument("--json", action="store_true", help="Output result as JSON")
    args = parser.parse_args()

    client = KokoCLIClient(
        config_path=args.config,
        play_audio=not args.no_audio,
        output_json=args.json,
    )
    
    if args.stream:
        client.run_continuous_stream()
    elif args.listen:
        print_msg("[MIC] [bold yellow]Grabando microfono (4s)... Habla ahora![/bold yellow]")
        client.orchestrator.listen_and_process(duration_seconds=4.0)
    elif args.text:
        client.run_single(args.text)
    else:
        client.run_interactive()


if __name__ == "__main__":
    main()
