"""
run_desktop.py
==============
KokoAssistant Desktop Launcher.
Starts the Python IPC daemon in the background, then launches the Tauri app.

Usage:
    python run_desktop.py                  # Launch full desktop app (daemon + Tauri UI)
    python run_desktop.py --daemon-only    # Only start the IPC daemon (headless)
    python run_desktop.py --ui-only        # Only open Tauri UI (daemon must already be running)
"""

import argparse
import os
import signal
import socket
import subprocess
import sys
import time

# Ensure src/ is on the path so koko modules are importable
SRC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

DAEMON_HOST = "127.0.0.1"
DAEMON_PORT = 8765

# ── Helpers ────────────────────────────────────────────────────────────────────

def is_daemon_running() -> bool:
    """Check if the Koko IPC daemon is listening and responsive on port 8765."""
    import urllib.request
    try:
        req = urllib.request.Request(f"http://{DAEMON_HOST}:{DAEMON_PORT}/api/ping", method="GET")
        with urllib.request.urlopen(req, timeout=1.0) as resp:
            return resp.status == 200
    except Exception:
        try:
            with socket.create_connection((DAEMON_HOST, DAEMON_PORT), timeout=0.5):
                return True
        except (ConnectionRefusedError, OSError):
            return False


def kill_process_tree(proc: subprocess.Popen):
    """Ensure process and all child processes are killed cleanly."""
    if proc and proc.poll() is None:
        try:
            if sys.platform == "win32":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
        except Exception:
            pass


def start_daemon() -> subprocess.Popen:
    """Start the KokoAssistant IPC daemon as a background subprocess."""
    print(f"[KokoDesktop] Starting Koko IPC daemon on {DAEMON_HOST}:{DAEMON_PORT}...")
    proc = subprocess.Popen(
        [sys.executable, "-m", "koko.service.ipc_server"],
        cwd=os.path.dirname(os.path.abspath(__file__)),
        env={**os.environ, "PYTHONPATH": SRC_DIR},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    # Wait up to 20 seconds for daemon to become available
    for i in range(100):
        time.sleep(0.2)
        if is_daemon_running():
            print(f"[KokoDesktop] Daemon online after {(i+1)*0.2:.1f}s")
            return proc
        if proc.poll() is not None:
            out, _ = proc.communicate()
            print(f"[KokoDesktop] ERROR: Daemon exited early.\n{out}")
            sys.exit(1)
    print("[KokoDesktop] WARNING: Daemon did not respond in 20s — continuing anyway.")
    return proc



def launch_tauri() -> subprocess.Popen:
    """Launch the Tauri desktop application or fallback to Vite Web UI."""
    import shutil
    import webbrowser

    # 1. Try pre-built binary first (production release or debug build)
    app_candidates = [
        os.path.join("src-tauri", "target", "release", "KokoAssistant.exe"),
        os.path.join("src-tauri", "target", "release", "koko-assistant-ui.exe"),
        os.path.join("src-tauri", "target", "debug", "KokoAssistant.exe"),
        os.path.join("src-tauri", "target", "debug", "koko-assistant-ui.exe"),
    ]
    for candidate in app_candidates:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), candidate)
        if os.path.isfile(path):
            print(f"[KokoDesktop] Launching Tauri app binary: {path}")
            return subprocess.Popen([path])

    # 2. Check if Cargo/Rust toolchain is installed
    cargo_cmd = shutil.which("cargo")
    cargo_default = os.path.expanduser("~/.cargo/bin/cargo.exe")
    cargo_dir = os.path.expanduser("~/.cargo/bin")

    if not cargo_cmd and os.path.isfile(cargo_default):
        cargo_cmd = cargo_default
        os.environ["PATH"] = f"{cargo_dir};{os.environ.get('PATH', '')}"

    if cargo_cmd:
        # Avoid Windows file locking (OneDrive / Windows Search Indexer) by using LocalAppData Temp for Rust target
        target_dir = os.path.join(os.getenv("LOCALAPPDATA", os.path.expanduser("~")), "koko_tauri_target")
        os.makedirs(target_dir, exist_ok=True)
        os.environ["CARGO_TARGET_DIR"] = target_dir

        ui_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui")
        cargo_tauri_bin = os.path.join(cargo_dir, "cargo-tauri.exe")
        if os.path.isfile(cargo_tauri_bin) or shutil.which("cargo-tauri"):
            print(f"[KokoDesktop] Cargo Tauri detected — launching via 'cargo tauri dev'...")
            return subprocess.Popen(
                [cargo_cmd, "tauri", "dev"],
                cwd=os.path.join(os.path.dirname(os.path.abspath(__file__)), "src-tauri"),
                shell=True,
                env=os.environ,
            )

        else:
            root_dir = os.path.dirname(os.path.abspath(__file__))
            print(f"[KokoDesktop] Cargo detected — launching Tauri desktop app via 'npx @tauri-apps/cli dev'...")
            cmd = "npx.cmd @tauri-apps/cli dev" if sys.platform == "win32" else "npx @tauri-apps/cli dev"
            return subprocess.Popen(
                cmd,
                cwd=root_dir,
                shell=True,
                env=os.environ,
            )





    # 3. Fallback: Launch Vite Web UI dev server and open in browser
    print("[KokoDesktop] Rust/Cargo not found. Launching Web UI via npm/Vite dev server...")
    ui_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui")
    cmd = "npm.cmd run dev" if sys.platform == "win32" else "npm run dev"
    
    proc = subprocess.Popen(
        cmd,
        cwd=ui_dir,
        shell=True,
    )
    
    # Open local browser after 2 seconds
    time.sleep(2.0)
    print("[KokoDesktop] Opening Koko UI in web browser: http://localhost:5173")
    webbrowser.open("http://localhost:5173")
    return proc


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="KokoAssistant Desktop Launcher")
    parser.add_argument("--daemon-only", action="store_true", help="Start only the IPC daemon (headless mode)")
    parser.add_argument("--ui-only", action="store_true", help="Launch only the Tauri UI (daemon must already be running)")
    args = parser.parse_args()

    daemon_proc = None
    ui_proc = None

    def cleanup(sig=None, frame=None):
        print("\n[KokoDesktop] Shutting down...")
        if ui_proc:
            kill_process_tree(ui_proc)
        if daemon_proc:
            kill_process_tree(daemon_proc)
        sys.exit(0)


    signal.signal(signal.SIGINT, cleanup)
    signal.signal(signal.SIGTERM, cleanup)

    # ── Start daemon ───────────────────────────────────────────────────────────
    if not args.ui_only:
        if is_daemon_running():
            print(f"[KokoDesktop] Daemon already running on port {DAEMON_PORT}.")
        else:
            daemon_proc = start_daemon()

    # ── Launch Tauri UI ────────────────────────────────────────────────────────
    if not args.daemon_only:
        ui_proc = launch_tauri()
        print("[KokoDesktop] Tauri UI launched. Press Ctrl+C to stop.")

    # ── Keep alive (daemon-only mode) ─────────────────────────────────────────
    if args.daemon_only:
        print("[KokoDesktop] Running in headless daemon mode. Press Ctrl+C to stop.")
        try:
            while True:
                time.sleep(1)
                if daemon_proc and daemon_proc.poll() is not None:
                    print("[KokoDesktop] Daemon exited unexpectedly. Restarting...")
                    daemon_proc = start_daemon()
        except KeyboardInterrupt:
            cleanup()
    else:
        # Wait for Tauri UI to close then shutdown daemon
        try:
            ui_proc.wait()
        except KeyboardInterrupt:
            pass
        cleanup()


if __name__ == "__main__":
    main()
