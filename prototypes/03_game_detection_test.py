import time

try:
    from rich.console import Console
    console = Console()
    def print_msg(msg, style=""):
        console.print(msg)
except ImportError:
    def print_msg(msg, style=""):
        # Strip simple rich tags for standard print fallback
        clean_msg = msg.replace("[bold red]", "").replace("[/bold red]", "")
        clean_msg = clean_msg.replace("[bold green]", "").replace("[/bold green]", "")
        clean_msg = clean_msg.replace("[bold cyan]", "").replace("[/bold cyan]", "")
        clean_msg = clean_msg.replace("[dim]", "").replace("[/dim]", "")
        clean_msg = clean_msg.replace("[yellow]", "").replace("[/yellow]", "")
        clean_msg = clean_msg.replace("[green]", "").replace("[/green]", "")
        clean_msg = clean_msg.replace("[bold]", "").replace("[/bold]", "")
        print(clean_msg)

from koko.core.game_detector import AssistantMode, GameDetector

def on_mode_change(new_mode: AssistantMode):
    if new_mode == AssistantMode.GAMING:
        print_msg("[bold red]🚨 GAMING MODE ACTIVATED! Switching to Cloud BYOK (Groq STT/TTS).[/bold red]")
    else:
        print_msg("[bold green]✨ QUALITY MODE ACTIVATED! Using Local GPU models.[/bold green]")

def run_test(duration: int = 10):
    print_msg(f"[bold cyan]Starting Game Detector Test ({duration}s)...[/bold cyan]")
    print_msg("Try focusing on different windows (Browser, Games, Notepad, Code, etc.)\n")

    detector = GameDetector(on_mode_change=on_mode_change)

    start = time.time()
    last_proc = ""

    while (time.time() - start) < duration:
        proc = detector.get_foreground_process_name() or "Unknown"
        mode = detector.check_mode()
        
        if proc != last_proc:
            print_msg(f"[dim]Foreground process:[/dim] [yellow]{proc}[/yellow] | Mode: [bold]{mode.value}[/bold]")
            last_proc = proc

        time.sleep(1.0)

    print_msg("[green]Game detection test completed successfully.[/green]")

if __name__ == "__main__":
    run_test(10)
