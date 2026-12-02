# StoryForge AI Windows environment setup

## Current inspection (2026-12-01)

Existing installs were retained; nothing was reinstalled. The following values came from `scripts/verify_environment.ps1 -Json` on 2026-12-01.

| Requirement | Result |
|---|---|
| Git | 2.56.0.windows.4 recognized |
| Python 3.12 | 3.12.10 found at `%LOCALAPPDATA%\Programs\Python\Python312\python.exe`; `python` on PATH still resolves to 3.11.9 and `py -0p` finds no installations |
| Node.js | v26.13.1; LTS per official Node release schedule |
| npm | 12.2.3 |
| Rust stable MSVC | rustc/cargo 1.99.1 present; target/toolchain still needs verification |
| Microsoft C++ Build Tools | VS Build Tools 2022 found; MSVC compiler `14.44.35207` found |
| WebView2 Evergreen Runtime | 158.0.4370.45 found in machine registry |
| FFmpeg | 9.0.1 essentials build recognized |

The verifier passed its required-command and directory checks. It does not confirm that Rust's `x86_64-pc-windows-msvc` target is installed; check with `rustup target list --installed`. WebView2 detection uses Microsoft's runtime registry key. The MSVC version is read from the installed compiler path.

To create a project virtual environment with the detected Python 3.12 rather than the older PATH default, use:

```powershell
$python312 = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
& $python312 -m venv .venv
```

After activation, `python --version` should report Python 3.12.10. If that executable path differs on another computer, set `$python312` to its actual location.

## Directory layout created

`C:\StoryForge` contains `frontend`, `backend`, `workers`, `providers`, `shared`, `scripts`, `docs`, and `tests`.

`C:\StoryForgeData` contains `projects`, `assets`, `models`, `cache`, `logs`, `exports`, `backups`, and `temp`.

## Verification

Run from this repository in PowerShell:

```powershell
.\scripts\verify_environment.ps1
.\scripts\verify_environment.ps1 -Json
```

The script is non-destructive. It reports a failed readiness result when an essential command/runtime is missing. PATH lookup checks the current process PATH; open a new terminal after any future PATH changes. MSVC is checked by locating `cl.exe` under the Visual Studio installation, not by requiring a Developer Command Prompt PATH.

## Remaining setup

Install Python 3.12 using the official Windows installer or `winget install --id Python.Python.3.12`; select the launcher and PATH options. In Visual Studio Installer, modify the existing Build Tools 2022 installation and add **Desktop development with C++**, including the MSVC x64/x86 build tools and Windows SDK. Do not install a second Build Tools instance.

Then verify Rust MSVC target/toolchain with `rustup show` and `rustup target list --installed`; add `x86_64-pc-windows-msvc` if absent. Verify PATH and run the verification script again.

No paid tools are required. This setup did not install Blender, AI models, ComfyUI, ROCm, or language models.
