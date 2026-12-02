# StoryForge AI

StoryForge AI is a local-first Windows desktop foundation for an automated Hindi storytelling production workflow. The user-facing role is monitoring, review, feedback, and approval. This repository provides a React/Vite interface, FastAPI and SQLite backend, Tauri 2 desktop shell, project and episode management, local-provider readiness checks, structured story development, character and location studios, versioned scene and shot planning, trusted-script Blender scene/render integration, and an optional local Hindi voice/audio studio. Blender, Piper, and voice models must be installed/configured locally to run their workflows; no tools or models are downloaded automatically.

## Requirements

- Git
- Python 3.12
- Node.js LTS and npm
- Rust stable with `x86_64-pc-windows-msvc`
- Microsoft C++ Build Tools and Windows SDK
- WebView2 Evergreen Runtime
- FFmpeg (for later media pipeline work)

See [environment setup](docs/ENVIRONMENT_SETUP.md) and [troubleshooting](docs/TROUBLESHOOTING.md).

## Setup

```powershell
npm install
# Use the installed Python 3.12 executable explicitly if `python` selects another version.
$python312 = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
& $python312 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
Push-Location backend
try { ..\.venv\Scripts\alembic.exe -c alembic.ini upgrade head } finally { Pop-Location }
```

If Python 3.12 is installed elsewhere, set `$python312` to that `python.exe` path. Confirm the created environment with `python --version` after activation.

Copy `.env.example` to `.env` to customize local settings. Defaults bind the API to `127.0.0.1`.

## Development

Start the backend in one terminal from the repository root:

```powershell
npm run backend:dev
```

Start the browser frontend separately:

```powershell
npm run dev
```

Open `http://127.0.0.1:1420`. The browser and Tauri shell use the same Vite frontend. The backend health endpoint is `http://127.0.0.1:8000/api/v1/health`.

For the desktop shell, keep the backend running and use:

```powershell
npm run desktop:dev
```

Production frontend build: `npm run build`. Windows desktop installer packaging: `npm run desktop:build` (see [Windows packaging](docs/WINDOWS_PACKAGING.md)).
Frontend checks: `npm test`. Backend checks: from `backend`, run `..\.venv\Scripts\python.exe -m pytest -q`.

## Storage and job workflow

Assets are stored on disk; SQLite holds their metadata and version checksums. See [docs/DATABASE.md](docs/DATABASE.md) for asset import, version retrieval, integrity verification, backups, restore, job queue, and approval API routes. Apply current Alembic migrations before starting the API.

For Blender detection, trusted scene templates, and the local preview-scene API workflow, see [docs/BLENDER_INTEGRATION.md](docs/BLENDER_INTEGRATION.md).

For Hindi TTS setup, model/license evaluation, voice profiles, audio versions, and the limits of estimated subtitle timing, see [docs/VOICE_AND_AUDIO.md](docs/VOICE_AND_AUDIO.md).

For versioned animation scenes, supported basic actions, Blender render jobs, and current rig/facial limitations, see [docs/ANIMATION_ENGINE.md](docs/ANIMATION_ENGINE.md).

## Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DATABASE.md](docs/DATABASE.md), and [docs/DEVELOPMENT_STATUS.md](docs/DEVELOPMENT_STATUS.md). There are no paid dependencies in this foundation. Local generation features require their respective installed providers.

For timeline editing, persistent clip/track data, local streaming preview, API routes, and current export limitations, see [docs/VIDEO_EDITOR.md](docs/VIDEO_EDITOR.md).


For final MP4 rendering, H.264/AAC options, synchronized dialogue/audio, SRT generation, job progress/cancellation/retry, and FFprobe validation, see [docs/VIDEO_EXPORTS.md](docs/VIDEO_EXPORTS.md).
