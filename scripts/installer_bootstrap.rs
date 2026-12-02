#![windows_subsystem = "windows"]

use std::{
    fs::{self, OpenOptions},
    os::windows::{ffi::OsStrExt, process::CommandExt},
    path::Path,
    ffi::OsString,
    process::{Command, Stdio},
    time::{SystemTime, UNIX_EPOCH},
};

const PAYLOAD: &[u8] = include_bytes!("../packaging/installer-source/payload.zip");
const INSTALL_SCRIPT: &str = include_str!("install_windows.ps1");
const CREATE_NO_WINDOW: u32 = 0x08000000;
const MB_OK: u32 = 0;
const MB_ICONINFORMATION: u32 = 0x40;
const MB_ICONERROR: u32 = 0x10;

#[link(name = "user32")]
unsafe extern "system" {
    fn MessageBoxW(hwnd: *mut core::ffi::c_void, text: *const u16, caption: *const u16, kind: u32) -> i32;
}

fn wide(value: &str) -> Vec<u16> {
    std::ffi::OsStr::new(value).encode_wide().chain(std::iter::once(0)).collect()
}

fn message(title: &str, text: &str, icon: u32) {
    let title = wide(title);
    let text = wide(text);
    unsafe { MessageBoxW(std::ptr::null_mut(), text.as_ptr(), title.as_ptr(), MB_OK | icon); }
}

fn write_setup_files(root: &Path) -> Result<(std::path::PathBuf, std::path::PathBuf), String> {
    fs::create_dir_all(root).map_err(|error| format!("Cannot create temporary setup folder: {error}"))?;
    let archive = root.join("payload.zip");
    let script = root.join("install_windows.ps1");
    fs::write(&archive, PAYLOAD).map_err(|error| format!("Cannot write embedded application payload: {error}"))?;
    fs::write(&script, INSTALL_SCRIPT.as_bytes()).map_err(|error| format!("Cannot write setup script: {error}"))?;
    Ok((archive, script))
}

fn parse_setup_arguments() -> Result<(Vec<OsString>, bool), String> {
    let mut input = std::env::args_os().skip(1);
    let mut output = Vec::new();
    let mut quiet = false;
    let mut install_args = output;
    while let Some(arg) = input.next() {
        match arg.to_str() {
            Some("--install-root") => {
                let value = input.next().ok_or("--install-root needs a path")?;
                install_args.push(OsString::from("-InstallRoot"));
                install_args.push(value);
            }
            Some("--data-root") => {
                let value = input.next().ok_or("--data-root needs a path")?;
                install_args.push(OsString::from("-DataRoot"));
                install_args.push(value);
            }
            Some("--skip-launch") => install_args.push(OsString::from("-SkipLaunch")),
            Some("--skip-registration") => install_args.push(OsString::from("-SkipRegistration")),
            Some("--quiet") => quiet = true,
            Some(other) => return Err(format!("Unknown setup option: {other}")),
            None => return Err("Setup options must be valid Windows command-line text.".into()),
        }
    }
    Ok((install_args, quiet))
}

fn run_install(script: &Path, log_path: &Path, setup_args: Vec<OsString>) -> Result<(), String> {
    let log = OpenOptions::new().create(true).truncate(true).write(true).open(log_path)
        .map_err(|error| format!("Cannot create setup log: {error}"))?;
    let status = Command::new("powershell.exe")
        .args(["-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"])
        .arg(script)
        .args(setup_args)
        .creation_flags(CREATE_NO_WINDOW)
        .stdout(Stdio::from(log.try_clone().map_err(|error| error.to_string())?))
        .stderr(Stdio::from(log))
        .status()
        .map_err(|error| format!("Could not start Windows PowerShell: {error}"))?;
    if status.success() { Ok(()) } else { Err(format!("Setup failed ({status}). Details are in {}", log_path.display())) }
}

fn main() {
    let nonce = SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_nanos();
    let root = std::env::temp_dir().join(format!("StoryForge-Setup-{}-{nonce}", std::process::id()));
    let log_path = root.join("setup.log");
    let (setup_args, quiet) = match parse_setup_arguments() {
        Ok(parsed) => parsed,
        Err(error) => {
            message("StoryForge AI Setup", &error, MB_ICONERROR);
            std::process::exit(2);
        }
    };
    let outcome = write_setup_files(&root).and_then(|(_, script)| run_install(&script, &log_path, setup_args));
    match outcome {
        Ok(()) => {
            let _ = fs::remove_dir_all(&root);
            if !quiet { message("StoryForge AI Setup", "StoryForge AI is installed. Its user data is stored separately and is preserved by uninstall.", MB_ICONINFORMATION); }
        }
        Err(error) => {
            if !quiet { message("StoryForge AI Setup", &error, MB_ICONERROR); }
            std::process::exit(1);
        }
    }
}
