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
        let _ = win.set_ignore_cursor_events(false);
        let _ = win.set_focus();
        let _ = tauri::Emitter::emit_to(app, LABEL, "island:compose", ());
    }
}

/// Like open_compose, but the island opens straight into listening (dictation).
pub fn open_dictate(app: &AppHandle) {
    if let Some(win) = app.get_webview_window(LABEL) {
        let _ = win.set_always_on_top(true);
        let _ = win.show();
        let _ = win.set_ignore_cursor_events(false);
        let _ = win.set_focus();
        let _ = tauri::Emitter::emit_to(app, LABEL, "island:dictate", ());
    }
}

/// Hilo que alterna el click-through según el cursor esté o no sobre la isla.
pub fn spawn_hit_test(app: AppHandle, hit: IslandHit) {
    std::thread::spawn(move || {
        let mut ignoring: Option<bool> = None;
        loop {
            std::thread::sleep(Duration::from_millis(30));
            let Some(win) = app.get_webview_window(LABEL) else { continue };
            if !win.is_visible().unwrap_or(false) {
                continue;
            }
            let (Ok(cursor), Ok(origin), Ok(scale)) =
                (win.cursor_position(), win.outer_position(), win.scale_factor())
            else {
                continue;
            };
            let r = hit.0.lock().map(|r| *r).unwrap_or_default();
            // cursor_position es global (físico); lo pasamos a lógico relativo a la ventana
            let lx = (cursor.x - origin.x as f64) / scale;
            let ly = (cursor.y - origin.y as f64) / scale;
            let inside = lx >= r.x && lx <= r.x + r.w && ly >= r.y && ly <= r.y + r.h;
            let should_ignore = !inside;
            if ignoring != Some(should_ignore) {
                let _ = win.set_ignore_cursor_events(should_ignore);
                ignoring = Some(should_ignore);
            }
        }
    });
}
