# Integration Test Report

**Date:** 2026-12-02

## Executed

- Backend suite from `backend`: 37 passing tests in 17.54 seconds, with a single Starlette `BlockingPortal` deprecation warning. It includes migration up/down, foreign-key enforcement, data persistence, project/episode CRUD, asset integrity/versioning, backup restore and malicious archive path rejection, job failure/recovery/approval, storyboard, timeline, voice, animation, provider-unavailable reporting, low-space warning, and export cases.
- Frontend Vitest suite: 5 passing tests, including dashboard loading/error/project confirmation flows.
- `npm run build`: TypeScript and Vite production build passed.
- `cargo check --manifest-path src-tauri\Cargo.toml --locked --offline`: passed using cached dependencies.
- FFmpeg export integration test invokes installed FFmpeg and ffprobe to generate and validate a short sample. Export cancellation/retry and stale-input cases use mocks.
- Added a simulated low-space case and simulated unavailable Ollama case to the backend suite.
- Environment and hardware PowerShell scripts ran; configured live SQLite checked read-only.
- Isolated backend process restart smoke test: initialize disposable DB with migrations, start API on loopback, create a project, stop the process, restart against the same disposable data, then confirm health and project persistence. Passed; temporary files were removed.

## Not executable here

- Blender scene creation/rendering: Blender was not detected.
- Hindi voice synthesis: Piper was not detected and no voice model was installed.
- Actual low-capacity disk behavior: simulated with mocked disk usage to avoid consuming real storage.
- Real Ollama/ComfyUI availability and generation: not established by this run.
- Desktop UI launch/smoke flow and crash during an in-flight operation: not run. `cargo check` proves Rust compilation only.
- Vulkan check reported a missing Steam overlay layer JSON; this does not establish that Vulkan itself is unusable.

## Invocation note

Running `python -m pytest` from repository root fails during collection with `ModuleNotFoundError: No module named 'app'`. Running the same test suite from `backend` passes. The root-level developer command should be adjusted or documented to set the backend import path.
