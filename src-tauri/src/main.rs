// Prevents additional console window on Windows in release
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::net::TcpStream;
use std::path::PathBuf;
use std::process::{Child, Command};
use std::sync::{Arc, Mutex};
use std::time::Duration;

/// Check if the Koko Python daemon is already listening on port 8765.
fn is_daemon_running() -> bool {
    TcpStream::connect_timeout(
        &"127.0.0.1:8765".parse().unwrap(),
        Duration::from_millis(300),
    )
    .is_ok()
}

/// Resolve the path to the Python executable — prefers the project venv.
fn python_exe(project_root: &PathBuf) -> String {
    let venv_candidates = [
        ".venv/Scripts/python.exe",
        ".venv/bin/python",
        "venv/Scripts/python.exe",
        "venv/bin/python",
    ];

    // 1. Check relative to project root (most reliable for packaged apps)
    for candidate in &venv_candidates {
        let p = project_root.join(candidate);
        if p.exists() {
            return p.to_string_lossy().into_owned();
        }
    }

    // 2. Check current working directory & parent directories
    if let Ok(cwd) = std::env::current_dir() {
        let mut curr = cwd.clone();
        for _ in 0..5 {
            for candidate in &venv_candidates {
                let p = curr.join(candidate);
                if p.exists() {
                    return p.to_string_lossy().into_owned();
                }
            }
            if !curr.pop() {
                break;
            }
        }
    }

    // 3. Check relative to current_exe
    if let Ok(exe_path) = std::env::current_exe() {
        let mut root = exe_path.clone();
        for _ in 0..8 {
            for candidate in &venv_candidates {
                let p = root.join(candidate);
                if p.exists() {
                    return p.to_string_lossy().into_owned();
                }
            }
            if !root.pop() {
                break;
            }
        }
    }

    // Fall back to system python
    "python".to_string()
}

/// Resolve the project root directory — the directory that contains both
/// `src/koko` and `.venv`.  Walking up from the executable is reliable for
/// both `cargo tauri dev` and the packaged installer.
fn resolve_project_root() -> PathBuf {
    // Candidate discovery helpers
    let has_koko = |p: &PathBuf| p.join("src").join("koko").is_dir();

    // 1. Current working directory and its ancestors
    if let Ok(cwd) = std::env::current_dir() {
        let mut curr = cwd.clone();
        for _ in 0..6 {
            if has_koko(&curr) {
                return curr;
            }
            if !curr.pop() {
                break;
            }
        }
    }

    // 2. Walk up from the current executable
    if let Ok(exe_path) = std::env::current_exe() {
        let mut root = exe_path.clone();
        // strip the exe filename, then walk up
        root.pop();
        for _ in 0..10 {
            if has_koko(&root) {
                return root;
            }
            if !root.pop() {
                break;
            }
        }
    }

    // Fallback — best-effort current dir
    std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."))
}

/// Spawn the Koko IPC daemon as a background child process.
fn spawn_daemon() -> Option<Child> {
    let project_root = resolve_project_root();
    let python = python_exe(&project_root);
    let src_dir = project_root.join("src");
    let env_path = project_root.join(".env");

    println!(
        "[KokoTauri] Spawning Koko IPC daemon...\n  python  : {python}\n  root    : {}\n  src     : {}\n  .env    : {}",
        project_root.display(),
        src_dir.display(),
        env_path.display()
    );

    let mut cmd = Command::new(&python);
    cmd.args(["-m", "koko.service.ipc_server"])
        // Set the working directory to the project root so that
        // config.yaml, .env and relative paths resolve correctly.
        .current_dir(&project_root)
        .env("PYTHONPATH", src_dir.to_str().unwrap_or("src"));

    // Tell python-dotenv exactly where to find the .env file
    if env_path.exists() {
        cmd.env("KOKO_ENV_PATH", env_path.to_str().unwrap_or(""));
    }

    let child = cmd.spawn();

    match child {
        Ok(c) => {
            // Wait up to 12s for daemon to become available
            for i in 0..60 {
                std::thread::sleep(Duration::from_millis(200));
                if is_daemon_running() {
                    println!("[KokoTauri] Daemon online after {}ms", (i + 1) * 200);
                    return Some(c);
                }
            }
            println!("[KokoTauri] WARNING: Daemon did not respond in 12s, continuing anyway.");
            Some(c)
        }
        Err(e) => {
            eprintln!("[KokoTauri] Failed to spawn daemon: {e}");
            None
        }
    }
}


use tauri::{Emitter, Manager};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};

#[tauri::command]
fn show_file_transfer_toast(app: tauri::AppHandle, transfer: serde_json::Value) {
    if let Some(toast_win) = app.get_webview_window("toast") {
        if let Ok(Some(monitor)) = toast_win.current_monitor() {
            let screen_size = monitor.size();
            let screen_pos = monitor.position();
            let win_size = toast_win.outer_size().unwrap_or(tauri::PhysicalSize::new(440, 210));
            let x = screen_pos.x + (screen_size.width as i32 - win_size.width as i32) - 24;
            let y = screen_pos.y + 24;
            let _ = toast_win.set_position(tauri::PhysicalPosition::new(x, y));
        }
        let _ = toast_win.show();
        let _ = toast_win.set_always_on_top(true);
        let _ = toast_win.emit("show-file-transfer-toast", transfer);
    }
}

fn main() {
    // Auto-start daemon if not already running
    let daemon: Arc<Mutex<Option<Child>>> = Arc::new(Mutex::new(None));
    if !is_daemon_running() {
        *daemon.lock().unwrap() = spawn_daemon();
    } else {
        println!("[KokoTauri] Daemon already running on port 8765.");
    }

    let daemon_cleanup = Arc::clone(&daemon);
    tauri::Builder::default()
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .invoke_handler(tauri::generate_handler![show_file_transfer_toast])
        .setup(|app| {
            if let Some(main_win) = app.get_webview_window("main") {
                let _ = main_win.set_shadow(false);

                // Initial position at bottom center
                if let Ok(Some(monitor)) = main_win.current_monitor() {
                    let screen_size = monitor.size();
                    let screen_pos = monitor.position();
                    let win_size = main_win.outer_size().unwrap_or(tauri::PhysicalSize::new(780, 520));
                    let x = screen_pos.x + ((screen_size.width as i32 - win_size.width as i32) / 2);
                    let y = screen_pos.y + screen_size.height as i32 - win_size.height as i32;
                    let _ = main_win.set_position(tauri::PhysicalPosition::new(x, y));
                }
            }

            // Position toast popup window at top right of the screen
            if let Some(toast_win) = app.get_webview_window("toast") {
                let _ = toast_win.set_shadow(false);
                if let Ok(Some(monitor)) = toast_win.current_monitor() {
                    let screen_size = monitor.size();
                    let screen_pos = monitor.position();
                    let win_size = toast_win.outer_size().unwrap_or(tauri::PhysicalSize::new(440, 210));
                    let x = screen_pos.x + (screen_size.width as i32 - win_size.width as i32) - 24;
                    let y = screen_pos.y + 24;
                    let _ = toast_win.set_position(tauri::PhysicalPosition::new(x, y));
                }
            }

            // Register shortcut: Ctrl+Shift+K to toggle spotlight dock
            let shortcut = Shortcut::new(Some(Modifiers::CONTROL | Modifiers::SHIFT), Code::KeyK);
            let app_handle = app.handle().clone();

            let _ = app.global_shortcut().on_shortcut(shortcut, move |_app, _shortcut, event| {
                if event.state() == ShortcutState::Pressed {
                    if let Some(main_win) = app_handle.get_webview_window("main") {
                        let is_vis = main_win.is_visible().unwrap_or(false);
                        if is_vis {
                            let _ = main_win.emit("quick-window-close-requested", ());
                            let win_clone = main_win.clone();
                            std::thread::spawn(move || {
                                std::thread::sleep(Duration::from_millis(300));
                                let _ = win_clone.hide();
                            });
                        } else {
                            if let Ok(Some(monitor)) = main_win.current_monitor() {
                                let screen_size = monitor.size();
                                let screen_pos = monitor.position();
                                let win_size = main_win.outer_size().unwrap_or(tauri::PhysicalSize::new(780, 520));
                                let x = screen_pos.x + ((screen_size.width as i32 - win_size.width as i32) / 2);
                                let y = screen_pos.y + screen_size.height as i32 - win_size.height as i32;
                                let _ = main_win.set_position(tauri::PhysicalPosition::new(x, y));
                            }
                            let _ = main_win.show();
                            let _ = main_win.set_focus();
                            let _ = main_win.emit("quick-window-shown", ());
                        }
                    }
                }
            });
            Ok(())
        })
        .on_window_event(move |_window, event| {
            if let tauri::WindowEvent::Destroyed = event {
                // Terminate daemon when the last window closes
                if let Ok(mut guard) = daemon_cleanup.lock() {
                    if let Some(ref mut child) = *guard {
                        let _ = child.kill();
                        println!("[KokoTauri] Daemon terminated on window close.");
                    }
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
