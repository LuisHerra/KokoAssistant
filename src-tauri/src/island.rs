//! Koko Island: ventana transparente pegada al borde superior del monitor.
//!
//! La ventana es más grande que la isla visible, así que el área fuera de la
//! forma debe dejar pasar los clics. El frontend informa del rectángulo
//! "clicable" (`island_set_hit_rect`) y un hilo comprueba la posición del
//! cursor para activar/desactivar `set_ignore_cursor_events`.

use std::sync::{Arc, Mutex};
use std::time::Duration;

use tauri::{AppHandle, Manager, PhysicalPosition, WebviewWindow};

pub const LABEL: &str = "island";

/// Rectángulo clicable en px lógicos, relativo a la esquina superior izquierda de la ventana.
#[derive(Clone, Copy, Default)]
pub struct HitRect {
    pub x: f64,
    pub y: f64,
    pub w: f64,
    pub h: f64,
}

#[derive(Default, Clone)]
pub struct IslandHit(pub Arc<Mutex<HitRect>>);

#[tauri::command]
pub fn island_set_hit_rect(state: tauri::State<'_, IslandHit>, x: f64, y: f64, w: f64, h: f64) {
    if let Ok(mut r) = state.0.lock() {
        *r = HitRect { x, y, w, h };
    }
}

/// Centra la ventana de la isla en la parte superior del monitor principal (y = 0).
pub fn position(win: &WebviewWindow) {
    let monitor = win
        .primary_monitor()
        .ok()
        .flatten()
        .or_else(|| win.current_monitor().ok().flatten());
    if let Some(m) = monitor {
        let size = win.outer_size().unwrap_or_default();
        let x = m.position().x + (m.size().width as i32 - size.width as i32) / 2;
        let y = m.position().y;
        let _ = win.set_position(PhysicalPosition::new(x, y));
    }
}

/// Shows the island, gives it keyboard focus and switches it to compose mode.
pub fn open_compose(app: &AppHandle) {
    if let Some(win) = app.get_webview_window(LABEL) {
        let _ = win.set_always_on_top(true);
        let _ = win.show();
        let _ = win.set_focus();
        let _ = tauri::Emitter::emit_to(app, LABEL, "island:compose", ());
    }
}

/// Like open_compose, but the island opens straight into listening (dictation).
pub fn open_dictate(app: &AppHandle) {
    if let Some(win) = app.get_webview_window(LABEL) {
        let _ = win.set_always_on_top(true);
        let _ = win.show();
        let _ = win.set_focus();
        let _ = tauri::Emitter::emit_to(app, LABEL, "island:dictate", ());
    }
}

/// Global cursor position in physical pixels (Win32; more reliable than
/// `Window::cursor_position`, which can fail when the cursor is over another window).
#[cfg(windows)]
fn global_cursor() -> Option<(f64, f64)> {
    use windows::Win32::Foundation::POINT;
    use windows::Win32::UI::WindowsAndMessaging::GetCursorPos;
    let mut p = POINT::default();
    unsafe { GetCursorPos(&mut p).ok()? };
    Some((p.x as f64, p.y as f64))
}
#[cfg(not(windows))]
fn global_cursor() -> Option<(f64, f64)> {
    None
}

/// Thread that toggles click-through depending on whether the cursor is over the island.
///
/// It's the ONLY one that touches `set_ignore_cursor_events`: previously other places
/// changed it too and this thread, remembering the old value, didn't restore it →
/// the transparent area blocked clicks. On top of that, it re-applies the value every
/// ~0.5 s just in case (hide/show of the window can reset it).
pub fn spawn_hit_test(app: AppHandle, hit: IslandHit) {
    std::thread::spawn(move || {
        let mut ignoring: Option<bool> = None;
        let mut tick: u32 = 0;
        loop {
            std::thread::sleep(Duration::from_millis(30));
            tick = tick.wrapping_add(1);
            let Some(win) = app.get_webview_window(LABEL) else { continue };
            if !win.is_visible().unwrap_or(false) {
                ignoring = None; // when it's shown again, force apply
                continue;
            }
            let r = hit.0.lock().map(|r| *r).unwrap_or_default();
            let inside = match (global_cursor().or_else(|| win.cursor_position().ok().map(|c| (c.x, c.y))),
                                win.outer_position(), win.scale_factor()) {
                (Some((cx, cy)), Ok(origin), Ok(scale)) => {
                    let lx = (cx - origin.x as f64) / scale;
                    let ly = (cy - origin.y as f64) / scale;
                    r.w > 0.0 && r.h > 0.0 && lx >= r.x && lx <= r.x + r.w && ly >= r.y && ly <= r.y + r.h
                }
                _ => false, // if in doubt: let clicks through
            };
            let should_ignore = !inside;
            if ignoring != Some(should_ignore) || tick % 16 == 0 {
                let _ = win.set_ignore_cursor_events(should_ignore);
                ignoring = Some(should_ignore);
            }
        }
    });
}
