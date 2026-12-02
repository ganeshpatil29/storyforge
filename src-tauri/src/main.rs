#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::{
    fs::{self, OpenOptions},
    io::{Read, Write},
    net::{TcpListener, TcpStream},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::Mutex,
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};
#[cfg(windows)]
use std::os::windows::process::CommandExt;
use tauri::{Manager, RunEvent};

const API_HOST: &str = "127.0.0.1";
const API_PORT: u16 = 8000;
const MIGRATION_HEAD: &str = "0013_video_rendering_exports";

struct BackendProcess(Mutex<Option<(Child, String)>>);

fn backend_paths(resource_dir: &Path) -> Result<(PathBuf, PathBuf), String> {
    for backend in [resource_dir.join("backend"), resource_dir.join("resources").join("backend")] {
        let python = backend.join("runtime").join("python.exe");
        if python.is_file() && backend.join("app").is_dir() && backend.join("migrations").is_dir() {
            return Ok((backend, python));
        }
    }
    Err(format!("Bundled backend files are missing under {}", resource_dir.display()))
}

fn configure_backend_command(command: &mut Command, backend: &Path, data_root: &Path, logs: &Path) -> Result<(), String> {
    fs::create_dir_all(data_root).map_err(|error| format!("Cannot create data directory: {error}"))?;
    fs::create_dir_all(logs).map_err(|error| format!("Cannot create log directory: {error}"))?;
    command
        .current_dir(backend)
        .env("STORYFORGE_API_HOST", API_HOST)
        .env("STORYFORGE_API_PORT", API_PORT.to_string())
        .env("STORYFORGE_DATA_DIR", data_root)
        .env("STORYFORGE_DATABASE", data_root.join("storyforge.sqlite3"))
        .env("STORYFORGE_LOG_LEVEL", "INFO");
    Ok(())
}

fn append_log(log_path: &Path) -> Result<fs::File, String> {
    OpenOptions::new().create(true).append(true).open(log_path)
        .map_err(|error| format!("Cannot open backend log {}: {error}", log_path.display()))
}

fn ensure_port_available() -> Result<(), String> {
    TcpListener::bind((API_HOST, API_PORT))
        .map(|listener| drop(listener))
        .map_err(|error| format!("StoryForge API port {API_PORT} is already in use: {error}"))
}

fn wait_for_health(child: &mut Child, timeout: Duration) -> Result<(), String> {
    let started = Instant::now();
    while started.elapsed() < timeout {
        if let Some(status) = child.try_wait().map_err(|error| format!("Cannot inspect backend process: {error}"))? {
            return Err(format!("Backend exited during startup with {status}. Check backend.log in the StoryForge logs directory."));
        }
        if let Ok(mut stream) = TcpStream::connect_timeout(&format!("{API_HOST}:{API_PORT}").parse().unwrap(), Duration::from_millis(300)) {
            let _ = stream.set_read_timeout(Some(Duration::from_secs(2)));
            let request = b"GET /api/v1/health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n";
            if stream.write_all(request).is_ok() {
                let mut response = Vec::new();
                let _ = stream.take(4096).read_to_end(&mut response);
                let response = String::from_utf8_lossy(&response);
                if response.starts_with("HTTP/1.1 200") && response.contains("\"status\":\"ok\"") {
                    return Ok(());
                }
            }
        }
        thread::sleep(Duration::from_millis(250));
    }
    Err("StoryForge backend did not become healthy within 45 seconds. Check backend.log.".into())
}

#[cfg(windows)]
fn stop_backend(child: &mut Child, shutdown_token: &str) {
    if child.try_wait().ok().flatten().is_some() { return; }
    if let Ok(mut stream) = TcpStream::connect_timeout(&format!("{API_HOST}:{API_PORT}").parse().unwrap(), Duration::from_millis(500)) {
        let request = format!(
            "POST /api/v1/desktop/shutdown HTTP/1.1\r\nHost: 127.0.0.1\r\nX-StoryForge-Shutdown-Token: {shutdown_token}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
        );
        let _ = stream.write_all(request.as_bytes());
    }
    let graceful_deadline = Instant::now() + Duration::from_secs(35);
    while Instant::now() < graceful_deadline {
        if child.try_wait().ok().flatten().is_some() { return; }
        thread::sleep(Duration::from_millis(250));
    }
    let pid = child.id().to_string();
    let _ = Command::new("taskkill.exe")
        .args(["/PID", &pid, "/T", "/F"])
        .creation_flags(0x08000000)
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status();
    let _ = child.wait();
}

#[cfg(not(windows))]
fn stop_backend(child: &mut Child, _shutdown_token: &str) {
    let _ = child.kill();
    let _ = child.wait();
}

fn main() {
    let app = tauri::Builder::default()
        .setup(|_app| {
            #[cfg(not(debug_assertions))]
            {
                ensure_port_available().map_err(std::io::Error::other)?;
                let resource_dir = _app.path().resource_dir().map_err(std::io::Error::other)?;
                let (backend, python) = backend_paths(&resource_dir).map_err(std::io::Error::other)?;
                let app_data = _app.path().app_data_dir().map_err(std::io::Error::other)?;
                let data_root = std::env::var_os("STORYFORGE_DATA_DIR")
                    .map(PathBuf::from)
                    .unwrap_or_else(|| app_data.join("data"));
                let logs = std::env::var_os("STORYFORGE_LOG_DIR")
                    .map(PathBuf::from)
                    .unwrap_or_else(|| app_data.join("logs"));
                let log_path = logs.join("backend.log");
                let shutdown_token = format!(
                    "{:032x}",
                    SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_nanos()
                        ^ ((std::process::id() as u128) << 64)
                );
                let database = data_root.join("storyforge.sqlite3");

                if database.is_file() {
                    let backup_script = backend.join("backup_before_upgrade.py");
                    let mut backup = Command::new(&python);
                    backup.arg(backup_script)
                        .arg(&database)
                        .arg(MIGRATION_HEAD)
                        .arg(data_root.join("backups"));
                    configure_backend_command(&mut backup, &backend, &data_root, &logs).map_err(std::io::Error::other)?;
                    let backup_log = append_log(&log_path).map_err(std::io::Error::other)?;
                    backup.stdout(Stdio::from(backup_log.try_clone()?)).stderr(Stdio::from(backup_log));
                    #[cfg(windows)]
                    backup.creation_flags(0x08000000);
                    let backup_status = backup.status()?;
                    if !backup_status.success() {
                        return Err(std::io::Error::other(format!("Pre-migration database backup failed ({backup_status}). Check {}", log_path.display())).into());
                    }
                }

                let mut migration = Command::new(&python);
                migration.args(["-m", "alembic", "-c", "alembic.ini", "upgrade", "head"]);
                configure_backend_command(&mut migration, &backend, &data_root, &logs).map_err(std::io::Error::other)?;
                let migration_log = append_log(&log_path).map_err(std::io::Error::other)?;
                migration.stdout(Stdio::from(migration_log.try_clone()?)).stderr(Stdio::from(migration_log));
                #[cfg(windows)]
                migration.creation_flags(0x08000000);
                let migration_status = migration.status()?;
                if !migration_status.success() {
                    return Err(std::io::Error::other(format!("Database migration failed ({migration_status}). Check {}", log_path.display())).into());
                }

                let mut backend_command = Command::new(&python);
                backend_command.args(["-m", "app"]);
                configure_backend_command(&mut backend_command, &backend, &data_root, &logs).map_err(std::io::Error::other)?;
                backend_command.env("STORYFORGE_SHUTDOWN_TOKEN", &shutdown_token);
                let backend_log = append_log(&log_path).map_err(std::io::Error::other)?;
                backend_command.stdout(Stdio::from(backend_log.try_clone()?)).stderr(Stdio::from(backend_log));
                #[cfg(windows)]
                backend_command.creation_flags(0x08000000);
                let mut child = backend_command.spawn()?;
                if let Err(error) = wait_for_health(&mut child, Duration::from_secs(45)) {
                    stop_backend(&mut child, &shutdown_token);
                    return Err(std::io::Error::other(error).into());
                }
                _app.manage(BackendProcess(Mutex::new(Some((child, shutdown_token)))));
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("Failed to initialize StoryForge AI");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            if let Some(state) = handle.try_state::<BackendProcess>() {
                if let Ok(mut guard) = state.0.lock() {
                    if let Some((mut child, shutdown_token)) = guard.take() {
                        stop_backend(&mut child, &shutdown_token);
                    }
                }
            }
        }
    });
}
