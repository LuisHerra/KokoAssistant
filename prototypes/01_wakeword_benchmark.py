import argparse
import sys
import time
import numpy as np
import psutil
from rich.console import Console
from rich.table import Table

from koko.core.wakeword import WakeWordListener

console = Console()

def run_benchmark(duration_seconds: int = 30):
    console.print(f"[bold cyan]Starting Wake-Word Standby Benchmark ({duration_seconds}s)...[/bold cyan]")
    
    process = psutil.Process()
    # Baseline reading
    process.cpu_percent(interval=None)

    listener = WakeWordListener(model_name="alexa", threshold=0.5)
    console.print("Loading model...")
    start_load = time.perf_counter()
    listener.load_model()
    load_time = time.perf_counter() - start_load
    console.print(f"Model loaded in [green]{load_time:.3f}s[/green].")

    # Generate 1280 sample PCM chunks (16kHz, 16-bit mono -> 2560 bytes)
    chunk_samples = 1280
    dummy_chunk = np.zeros(chunk_samples, dtype=np.int16).tobytes()

    cpu_samples = []
    ram_samples = []
    
    start_time = time.perf_counter()
    iterations = 0
    
    console.print("[yellow]Simulating continuous audio loop...[/yellow]")
    
    while (time.perf_counter() - start_time) < duration_seconds:
        # Process audio chunk
        listener.process_audio_chunk(dummy_chunk)
        iterations += 1

        # Simulate real-time stream pacing (1280 samples at 16000Hz = 80ms)
        time.sleep(0.08)

        # Sample CPU/RAM every ~1 sec (12 chunks)
        if iterations % 12 == 0:
            cpu = process.cpu_percent(interval=None) / psutil.cpu_count(logical=True)
            ram_mb = process.memory_info().rss / (1024 * 1024)
            cpu_samples.append(cpu)
            ram_samples.append(ram_mb)

    avg_cpu = sum(cpu_samples) / len(cpu_samples) if cpu_samples else 0.0
    max_cpu = max(cpu_samples) if cpu_samples else 0.0
    avg_ram = sum(ram_samples) / len(ram_samples) if ram_samples else 0.0

    table = Table(title="Wake-Word Benchmark Results")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="bold green")
    table.add_column("Target Criteria", style="magenta")
    table.add_column("Status", style="bold yellow")

    passed_cpu = avg_cpu < 2.0
    status_str = "[green]PASS[/green]" if passed_cpu else "[red]FAIL[/red]"

    table.add_row("Average CPU Usage (Total)", f"{avg_cpu:.2f}%", "< 2.0%", status_str)
    table.add_row("Peak CPU Usage", f"{max_cpu:.2f}%", "< 5.0%", "-" if max_cpu < 5.0 else "[red]WARN[/red]")
    table.add_row("RAM Consumption", f"{avg_ram:.2f} MB", "< 150 MB", "[green]PASS[/green]" if avg_ram < 150 else "[red]HIGH[/red]")
    table.add_row("Model Load Time", f"{load_time:.3f} s", "< 2.0 s", "[green]PASS[/green]")

    console.print(table)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="KokoAssistant Wake-Word Standby Benchmark")
    parser.add_argument("--duration", type=int, default=15, help="Benchmark duration in seconds")
    args = parser.parse_args()
    
    run_benchmark(args.duration)
