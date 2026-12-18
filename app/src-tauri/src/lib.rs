use std::process::{Child, Command};
use std::sync::Mutex;

/// Optional local backend. In the cloud demo the UI talks to VITE_SPECTRA_API
/// and nothing is spawned. Locally, set SPECTRA_BACKEND_CMD, e.g.
///   SPECTRA_BACKEND_CMD="python -m spectra.api.main"  (run from backend/)
/// The packaged build can point this at a PyInstaller sidecar binary instead.
struct Backend(Mutex<Option<Child>>);

fn spawn_backend() -> Option<Child> {
    let cmd = std::env::var("SPECTRA_BACKEND_CMD").ok()?;
    let mut parts = cmd.split_whitespace();
    let prog = parts.next()?;
    let mut c = Command::new(prog);
    c.args(parts);
    if let Ok(dir) = std::env::var("SPECTRA_BACKEND_DIR") {
        c.current_dir(dir);
    }
    c.spawn().ok()
}

#[tauri::command]
fn backend_url() -> String {
    std::env::var("SPECTRA_API").unwrap_or_else(|_| "http://127.0.0.1:8765".into())
}

pub fn run() {
    let app = tauri::Builder::default()
        .manage(Backend(Mutex::new(spawn_backend())))
        .invoke_handler(tauri::generate_handler![backend_url])
        .build(tauri::generate_context!())
        .expect("error while building SPECTRA");

    app.run(|handle, event| {
        if let tauri::RunEvent::Exit = event {
            use tauri::Manager;
            if let Some(mut child) = handle.state::<Backend>().0.lock().unwrap().take() {
                let _ = child.kill();
            }
        }
    });
}
