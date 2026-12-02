# Windows 11 desktop packaging

## Build

On a Windows x64 build machine with the repository's Node/Rust/Python toolchains, run:

```powershell
.\scripts\build_windows.ps1
```

The script builds the production frontend, stages CPython 3.12 and the pinned backend environment, validates imports, compiles the Tauri release executable, creates a ZIP payload with Windows `tar.exe`, and compiles `dist\installers\StoryForgeAI-Setup-0.1.0.exe` with the Rust toolchain. The setup executable embeds the payload and launches the included PowerShell installer. It uses Python 3.12 under `%LOCALAPPDATA%\Programs\Python\Python312`, the repo `.venv`, existing Rust crates, Windows Build Tools and Windows `tar.exe`. It does not install tools or download models. Generated runtime/installer staging files are ignored by Git.

## Installed layout and startup

The setup program installs per-user under `%LOCALAPPDATA%\Programs\StoryForge AI` and creates a Start Menu shortcut and uninstall registration. It does not require administrator rights. The backend Python runtime, application modules, migrations and pinned runtime-package inventory are carried under the app's resources folder.

At release startup, the Tauri process:

1. Uses the app data directory `%APPDATA%\ai.storyforge.desktop\data` unless `STORYFORGE_DATA_DIR` is explicitly set in its environment.
2. Creates local data/log directories, checks the migration revision, creates and integrity-checks a SQLite backup before applying pending migrations, then starts the bundled backend bound to `127.0.0.1:8000`.
3. Waits for `/api/v1/health` before opening the desktop flow. Backend stdout/stderr and migration output append to `%APPDATA%\ai.storyforge.desktop\logs\backend.log`.
4. Requests an authenticated loopback shutdown from Uvicorn and waits for graceful completion; only then uses a process-tree termination fallback if the backend exceeds its shutdown timeout.

SQLite, projects, assets, exports, backups and logs stay outside the install directory. Installing a newer version replaces the app files and keeps the same per-user data directory. Uninstall removes application files and shortcuts but preserves user data; deleting data requires explicitly invoking `uninstall.ps1 -RemoveData`.

## Target requirements and bundled components

- Windows 11 x64 and Microsoft Edge WebView2 Evergreen Runtime are required. The installer checks for WebView2 and stops with Microsoft's official download link when it is absent; it does not download or install the runtime automatically.
- CPython 3.12 runtime and the pinned Python package environment are bundled. A separate Python install, pip, Rust, Node.js, npm, Git, MSVC or development tools are not needed on the target.
- Frontend production assets and the Tauri desktop executable are bundled.
- FFmpeg/ffprobe, Blender, Piper, Ollama, ComfyUI and all models/checkpoints remain optional external local providers and are not bundled.
- Review [third-party notices](THIRD_PARTY_NOTICES.md) and the `runtime-packages.txt` manifest in the packaged backend for redistribution obligations.

## Verification completed

The package build and `scripts\verify_windows_package.ps1` passed on this Windows machine. The smoke test exercised the actual setup EXE, per-user install, desktop launch, backend health/database, local project creation, successful upgrade with project persistence, authenticated graceful shutdown and data-preserving uninstall. Test data and install paths were temporary and removed. A separate clean Windows user profile or VM is still required to complete the clean-user acceptance check; this host is the development user environment.

Final verified installer: `dist\installers\StoryForgeAI-Setup-0.1.0.exe`, 54,691,328 bytes (52.2 MiB), SHA-256 `1B25CA218209E7509A4D886861031683E52EB9A61A669F4AEC387C9C4A5276E4`.

## Current limits

- The installer is unsigned. Windows SmartScreen may show an unknown-publisher warning until the publisher signs releases.
- WebView2 runtime is not bundled and must be installed on the target computer.
- The installer rolls back the app-file swap if a setup step fails. Database backups are created before pending migrations; restoring a backup remains a manual recovery operation.
- The package contains the currently pinned Python environment, including some development/test packages from `.venv`; this can be trimmed after a dedicated runtime dependency lock is established.
