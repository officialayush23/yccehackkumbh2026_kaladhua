use std::path::PathBuf;
use std::process::{Child, Command};
use std::sync::Mutex;

/// SPECTRA runs fully on this computer: the Tauri shell starts the local Python
/// engine (FastAPI + science + LangGraph) and stops it on exit. Only the LLM
/// planner/report calls leave the machine.
///
/// Resolution order for the engine command:
///   1. SPECTRA_BACKEND_CMD (e.g. "C:\\...\\python.exe -m uvicorn spectra.api.main:app --port 8765")
///   2. backend/.venv python (created by scripts/setup-windows.ps1)
///   3. "python" on PATH
/// SPECTRA_BACKEND_DIR overrides the working directory (defaults to ../../backend in dev).
struct Backend(Mutex<Option<Child>>);

fn backend_dir() -> PathBuf {
    if let Ok(d) = std::env::var("SPECTRA_BACKEND_DIR") {
        return PathBuf::from(d);
    }
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("..").join("..").join("backend")
}

fn spawn_backend() -> Option<Child> {
    if std::env::var("SPECTRA_NO_BACKEND").is_ok() {
        return None;
    }
    // already running (e.g. started by hand)? don't start a second one
    if std::net::TcpStream::connect("127.0.0.1:8765").is_ok() {
        return None;
    }
    let dir = backend_dir();
    let (prog, args): (String, Vec<String>) = if let Ok(cmd) = std::env::var("SPECTRA_BACKEND_CMD") {
        let mut it = cmd.split_whitespace().map(String::from);
        (it.next()?, it.collect())
    } else {
        let venv = if cfg!(windows) { dir.join(".venv").join("Scripts").join("python.exe") } else { dir.join(".venv").join("bin").join("python") };
        let py = if venv.exists() { venv.to_string_lossy().to_string() } else { "python".to_string() };
        (py, ["-m", "uvicorn", "spectra.api.main:app", "--host", "127.0.0.1", "--port", "8765", "--workers", "1"].iter().map(|s| s.to_string()).collect())
    };
    let mut c = Command::new(prog);
    c.args(args).current_dir(dir);
    // PostGIS installs set these to an old PROJ database that breaks rasterio
    for v in ["PROJ_LIB", "PROJ_DATA", "GDAL_DATA"] {
        c.env_remove(v);
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        c.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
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
