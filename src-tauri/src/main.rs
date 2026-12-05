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

/// Minimal HTTP request to the daemon (no external dependencies). Returns the body.
fn daemon_http(method: &str, path: &str, token: Option<&str>) -> Option<String> {
    use std::io::{Read, Write};
    let mut s = TcpStream::connect_timeout(&"127.0.0.1:8765".parse().ok()?, Duration::from_millis(500)).ok()?;
    let _ = s.set_read_timeout(Some(Duration::from_secs(3)));
    let auth = token.map(|t| format!("Authorization: Bearer {t}\r\n")).unwrap_or_default();
    let req = format!("{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\n{auth}Content-Length: 0\r\nConnection: close\r\n\r\n");
    s.write_all(req.as_bytes()).ok()?;
    let mut out = String::new();
    let _ = s.read_to_string(&mut out);
    out.split("\r\n\r\n").nth(1).map(|b| b.to_string())
}

/// Newest mtime of src/koko/**/*.py (in seconds), to compare with the running daemon's.
fn local_code_stamp(root: &PathBuf) -> f64 {
    fn walk(dir: &std::path::Path, best: &mut f64) {
        if let Ok(rd) = std::fs::read_dir(dir) {
            for e in rd.flatten() {
                let p = e.path();
                if p.is_dir() {
                    if p.file_name().map_or(false, |n| n == "__pycache__") { continue; }
                    walk(&p, best);
                } else if p.extension().map_or(false, |x| x == "py") {
                    if let Ok(t) = e.metadata().and_then(|m| m.modified()) {
                        if let Ok(d) = t.duration_since(std::time::UNIX_EPOCH) {
                            *best = best.max(d.as_secs_f64());
                        }
                    }
                }
            }
        }
    }
    let mut best = 0.0;
    walk(&root.join("src").join("koko"), &mut best);
    best
}

/// If the running daemon has older code than the files (e.g. after editing Python
/// with `tauri:dev` open), we ask it to shut down so we can start it fresh.
fn restart_daemon_if_outdated() -> bool {
    let root = resolve_project_root();
    let local = local_code_stamp(&root);
    let running = daemon_http("GET", "/api/ping", None)
        .and_then(|b| serde_json::from_str::<serde_json::Value>(&b).ok())
        .and_then(|v| v.get("code_stamp").and_then(|x| x.as_f64()))
        .unwrap_or(0.0); // old daemon without a stamp → consider it outdated
    if local <= running + 1.0 {
        return false;
    }
    println!("[KokoTauri] Daemon has outdated code (stamp {running:.0} < {local:.0}). Restarting...");
    let token = ipc_token();
    let _ = daemon_http("POST", "/api/shutdown", token.as_deref());
    for _ in 0..25 {
        std::thread::sleep(Duration::from_millis(200));
        if !is_daemon_running() {
            return true;
        }
    }
    eprintln!("[KokoTauri] The previous daemon didn't shut down (another version without /api/shutdown?). Close it by hand.");
    false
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

    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        // 0x08000000 = CREATE_NO_WINDOW (runs Python completely hidden without console window)
        cmd.creation_flags(0x08000000);
    }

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


mod island;
mod media;

use tauri::{Emitter, Manager};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};

/// Clear the stored WebView2 permission decisions for this app so that the
/// microphone (or camera) prompt appears again on next launch.
///
/// WebView2 stores per-origin permission grants/denials in the `Preferences`
/// JSON file inside the EBWebView user data directory.  Deleting (or zeroing
/// out) that file forces WebView2 to re-prompt the user instead of silently
/// denying access.
///
/// Returns `true` if the file was found and removed, `false` otherwise.
#[tauri::command]
fn reset_mic_permissions(app: tauri::AppHandle) -> bool {
    // Resolve the path: %LOCALAPPDATA%/<bundle-id>/EBWebView/Default/Preferences
    // Tauri stores WebView2 data alongside the app's local data directory.
    let identifier = app.config().identifier.clone();
    let local_app_data = std::env::var("LOCALAPPDATA").unwrap_or_default();
    if local_app_data.is_empty() {
        eprintln!("[KokoTauri] LOCALAPPDATA not set, cannot reset permissions.");
        return false;
    }

    let prefs_path = std::path::PathBuf::from(&local_app_data)
        .join(&identifier)
        .join("EBWebView")
        .join("Default")
        .join("Preferences");

    if prefs_path.exists() {
        match std::fs::remove_file(&prefs_path) {
            Ok(_) => {
                println!("[KokoTauri] Removed WebView2 Preferences → mic permission reset.");
                true
            }
            Err(e) => {
                eprintln!("[KokoTauri] Failed to remove Preferences: {e}");
                false
            }
        }
    } else {
        println!(
            "[KokoTauri] Preferences not found at {}, nothing to reset.",
            prefs_path.display()
        );
        false
    }
}

fn kill_child_tree(child: &mut Child) {
    let pid = child.id();
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        let mut cmd = Command::new("taskkill");
        cmd.args(["/F", "/T", "/PID", &pid.to_string()]);
        cmd.creation_flags(0x08000000);
        let _ = cmd.output();
    }
    let _ = child.kill();
    let _ = child.wait();
}

/// Registers a custom shortcut that opens the island in compose mode.
#[tauri::command]
fn register_toggle_hotkey(app: tauri::AppHandle, hotkey: String) -> bool {
    use std::str::FromStr;
    match Shortcut::from_str(&hotkey) {
        Ok(shortcut) => {
            let app_handle = app.clone();
            app.global_shortcut()
                .on_shortcut(shortcut, move |_app, _shortcut, event| {
                    if event.state() == ShortcutState::Pressed {
                        island::open_compose(&app_handle);
                    }
                })
                .is_ok()
        }
        Err(_) => false,
    }
}

/// Session token for the Python daemon (written by the daemon to ~/.koko/ipc_token on startup).
/// Read on every call: if the daemon restarts, the token changes.
#[tauri::command]
fn ipc_token() -> Option<String> {
    if let Ok(t) = std::env::var("KOKO_IPC_TOKEN") {
        if !t.trim().is_empty() {
            return Some(t.trim().to_string());
        }
    }
    let home = std::env::var("USERPROFILE").or_else(|_| std::env::var("HOME")).ok()?;
    let path = PathBuf::from(home).join(".koko").join("ipc_token");
    std::fs::read_to_string(path).ok().map(|s| s.trim().to_string()).filter(|s| !s.is_empty())
}

#[tauri::command]
fn exit_app(app: tauri::AppHandle) {
    app.exit(0);
}

fn main() {
    // Auto-start daemon if not already running
    let daemon: Arc<Mutex<Option<Child>>> = Arc::new(Mutex::new(None));
    if is_daemon_running() {
        restart_daemon_if_outdated();
    }
    if !is_daemon_running() {
        *daemon.lock().unwrap() = spawn_daemon();
    } else {
        println!("[KokoTauri] Daemon already running on port 8765.");
    }

    let daemon_cleanup = Arc::clone(&daemon);
    let daemon_exit = Arc::clone(&daemon);
    tauri::Builder::default()
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .manage(island::IslandHit::default())
        .invoke_handler(tauri::generate_handler![
            reset_mic_permissions,
            register_toggle_hotkey,
            exit_app,
            ipc_token,
            island::island_set_hit_rect,
            media::media_now_playing,
            media::media_control,
            media::media_volume
        ])
        .setup(|app| {
            // Koko Island: arriba en el centro, con click-through fuera de la forma
            if let Some(island_win) = app.get_webview_window(island::LABEL) {
                let _ = island_win.set_shadow(false);
                island::position(&island_win);
                let _ = island_win.set_ignore_cursor_events(true);
                island::spawn_hit_test(app.handle().clone(), app.state::<island::IslandHit>().inner().clone());
            }

            // Demo: Ctrl+Alt+I avanza por los estados de la isla (Ctrl+Alt+K es el atajo del portapapeles)
            let demo_shortcut = Shortcut::new(Some(Modifiers::CONTROL | Modifiers::ALT), Code::KeyI);
            let app_handle_demo = app.handle().clone();
            let _ = app.global_shortcut().on_shortcut(demo_shortcut, move |_app, _shortcut, event| {
                if event.state() == ShortcutState::Pressed {
                    let _ = app_handle_demo.emit_to(island::LABEL, "island:demo-next", ());
                }
            });

            // Ctrl+Shift+K: the island opens in compose mode (text or voice)
            let compose_shortcut = Shortcut::new(Some(Modifiers::CONTROL | Modifiers::SHIFT), Code::KeyK);
            let app_handle_compose = app.handle().clone();
            let _ = app.global_shortcut().on_shortcut(compose_shortcut, move |_app, _shortcut, event| {
                if event.state() == ShortcutState::Pressed {
                    island::open_compose(&app_handle_compose);
                }
            });

            // Ctrl+Shift+M: the island opens already listening (voice, live transcription)
            let dictate_shortcut = Shortcut::new(Some(Modifiers::CONTROL | Modifiers::SHIFT), Code::KeyM);
            let app_handle_dictate = app.handle().clone();
            let _ = app.global_shortcut().on_shortcut(dictate_shortcut, move |_app, _shortcut, event| {
                if event.state() == ShortcutState::Pressed {
                    island::open_dictate(&app_handle_dictate);
                }
            });

            // Register global shortcut: Ctrl+Shift+X to stop voice / TTS immediately
            let stop_shortcut_x = Shortcut::new(Some(Modifiers::CONTROL | Modifiers::SHIFT), Code::KeyX);
            let app_handle_stop = app.handle().clone();
            let _ = app.global_shortcut().on_shortcut(stop_shortcut_x, move |_app, _shortcut, event| {
                if event.state() == ShortcutState::Pressed {
                    let _ = app_handle_stop.emit_to(island::LABEL, "stop-speech", ());
                }
            });

            // Register global shortcut: Ctrl+Alt+S to stop voice / TTS immediately
            let stop_shortcut_s = Shortcut::new(Some(Modifiers::CONTROL | Modifiers::ALT), Code::KeyS);
            let app_handle_stop2 = app.handle().clone();
            let _ = app.global_shortcut().on_shortcut(stop_shortcut_s, move |_app, _shortcut, event| {
                if event.state() == ShortcutState::Pressed {
                    let _ = app_handle_stop2.emit_to(island::LABEL, "stop-speech", ());
                }
            });

            Ok(())
        })
        .on_window_event(move |window, event| {
            match event {
                // Z-order: when you switch to another app, the island drops behind it
                tauri::WindowEvent::Focused(false) if window.label() == island::LABEL => {
                    let _ = window.set_always_on_top(false);
                }
                tauri::WindowEvent::Focused(true) if window.label() == island::LABEL => {
                    let _ = window.set_always_on_top(true);
                }
                tauri::WindowEvent::CloseRequested { .. } | tauri::WindowEvent::Destroyed => {
                    if window.label() == island::LABEL {
                        if let Ok(mut guard) = daemon_cleanup.lock() {
                            if let Some(ref mut child) = *guard {
                                kill_child_tree(child);
                                println!("[KokoTauri] Daemon and child processes terminated on island close.");
                            }
                        }
                        std::process::exit(0);
                    }
                }
                _ => {}
            }
        })
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(move |_app_handle, event| {
            if let tauri::RunEvent::Exit = event {
                if let Ok(mut guard) = daemon_exit.lock() {
                    if let Some(ref mut child) = *guard {
                        kill_child_tree(child);
                        println!("[KokoTauri] Daemon terminated on app exit.");
                    }
                }
            }
        });
}
