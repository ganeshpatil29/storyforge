# Development status

## Phase 18 — Windows desktop packaging

- Added a Windows per-user setup executable that embeds the production Tauri desktop app and CPython 3.12 backend runtime; it does not require Python, Node, Rust or MSVC on the installed user machine. FFmpeg and creative AI providers remain optional local dependencies.
- Packaged startup applies migrations after creating an integrity-checked SQLite backup when the schema is behind, then starts FastAPI on loopback. Backend logs go under the user app-data logs directory; application exit requests authenticated graceful Uvicorn shutdown with a timeout fallback.
- Setup creates Start Menu/uninstall entries, supports per-user upgrades, rolls app files back on setup failure, and keeps the database/media outside the installation directory. Normal uninstall preserves project data.
- Built `dist/installers/StoryForgeAI-Setup-0.1.0.exe` (52.2 MB). The isolated actual-installer check passed install, backend/database health, project create, upgrade persistence, graceful shutdown, and data-preserving uninstall.
- Backend suite: 39 passed, including shutdown authorization and pre-upgrade backup. Frontend production build passed. Release Rust/Tauri and standalone installer compile passed.
- A separate clean Windows user/VM was unavailable, so clean-user profile acceptance remains unverified. WebView2 Evergreen Runtime is a target prerequisite; the installer detects it and points to Microsoft's official installer if absent. The setup is unsigned.

Updated: 2026-12-02

## Phase 16 — Rendering and export

- Added durable export history linked to the exact project, timeline revision, job, and final asset versions through migration `0013_video_rendering_exports`.
- Added a safe local FFmpeg pipeline that renders each video scene clip to its own normalized MP4, validates each intermediate with FFprobe, then composites scene clips at timeline offsets and mixes positioned dialogue, narration, music, and sound effects.
- Added configurable MP4/H.264 resolution, 24/30 fps, bitrate, and quality controls; AAC stereo mix; UTF-8 SRT generation from explicit subtitle cues or available generated Hindi voice timings; and downloadable export metadata.
- Added persisted job progress, user cancellation, safe manual retry into unique work folders, source SHA-256 checks, disk estimates, and failure details. Final asset registration occurs only after FFprobe validates container, codecs, resolution, FPS, and duration. Final video and subtitle versions await explicit human review.
- Added Video Editor export controls/history and documented the workflow. Blender `.blend` files and still images must first be rendered/imported as video clips; source-video embedded audio is not mixed; subtitles are a sidecar and are not burned into the picture.
- Backend suite: 35 passed, including a real short FFmpeg export and a decoded audio-offset check. Frontend suite: 5 passed. TypeScript/Vite production build passed.
- Applied migration `0013_video_rendering_exports` after verifying backup `C:\StoryForgeData\backups\storyforge-pre-phase16-20261202.sqlite3`; post-migration SQLite integrity and foreign-key checks passed.

Updated: 2026-12-02

## Phase 17 — Quality assurance

- Backend suite: 37 passed in 17.54 seconds; frontend suite: 5 passed; TypeScript/Vite production build passed; Tauri Rust crate compiled with cached dependencies in offline mode.
- Added automated tests for simulated low disk space and unavailable local Ollama provider behavior.
- Actual configured SQLite database passed read-only integrity and foreign-key checks at migration `0013_video_rendering_exports`.
- Isolated API restart/persistence smoke test passed using a disposable database and data directory.
- Windows 11 x64 hardware inspection completed. Blender and Piper are not installed, GPU memory and DirectX remain unknown, and Vulkan diagnostic output reports a missing Steam overlay layer configuration.
- Created QA, integration, known-issues, performance, security and recovery reports under `docs/`. Full desktop launch/restart and real Blender/Piper workflows remain unverified; see `docs/QA_REPORT.md`.

Updated: 2026-12-02

## Phase 15 — Video editor and timeline

- Added persistent timelines, six initial track types, custom/reorderable tracks, clip creation/removal/move/reorder, trim/start/duration/volume controls, and revision-checked edits.
- Added media metadata probing (WAV headers, bounded subtitle parsing, and FFprobe for other audio/video), exact asset-version and generated AudioTake references, source/track validation, and missing/changed-file detection.
- Added range-capable local media streaming and browser timeline preview with lazy media loading, a playhead, audio playback, and subtitle overlay; long media is not read wholesale into application memory.
- Added backend integration coverage for timing, persistence, source constraints, revisions, missing files, and byte-range responses; added video-editor implementation and usage documentation.
- Backend suite: 32 passed in the pinned project virtual environment. Frontend suite: 5 passed. TypeScript production build passed. System Python does not include pytest; repository `.venv` is used.

Updated: 2026-12-02



## Phase 13 — Hindi voice and audio studio

- Added migration `0010_hindi_voice_audio` for project-scoped local Hindi voice profiles and versioned audio-take records linked to exact audio/subtitle asset versions.
- Added local Piper CLI discovery/configuration and Hindi voice-profile validation (`.onnx`, matching JSON `hi_IN` config, optional model card). Models are never downloaded; users must review/confirm the voice license before synthesis.
- Added character voice assignment through immutable character profile versions.
- Added local pronunciation/narration/dialogue synthesis jobs, WAV integrity checks and duration measurement, audio version regeneration, estimated sentence timings, optional SRT asset creation, exact-version approvals, and provider errors.
- Added Voice Studio with local model registration, voice/character assignment, test focus categories (pronunciation, voice differentiation, timing, audio quality), audio playback/history, and WAV/SRT download controls.
- Added `docs/VOICE_AND_AUDIO.md` with primary-source license/model evaluation. Piper Pratham is noted as CC BY-NC-SA 4.0 at the model-card dataset level; every individual voice still needs review.
- Backend suite: 28 passed. Frontend suite: 4 passed. TypeScript production build and Python compilation pass. The configured SQLite database was backed up to `C:\StoryForgeData\backups\storyforge-pre-phase13-20261202.sqlite3`, migrated to `0010_hindi_voice_audio`, and passed SQLite integrity plus foreign-key checks.
- The full Piper discovery check found no Piper executable. No Piper engine or Hindi voice model was installed, so real synthesis remains unverified until a locally licensed model/provider is configured; integration tests use a mocked process and generated WAV fixture.

Updated: 2026-12-02

## Phase 12 — Blender integration

- Added Blender detection across configured paths, `PATH`, Windows registry registrations, and common install folders, plus version checks and a provider executable-path setting.
- Added a strict Pydantic request schema and versioned JSON contract. The backend runs only its bundled trusted Blender script with background/factory mode, `--disable-autoexec`, no shell, a bounded timeout, and project-scoped asset imports.
- Added `test_scene` and `studio_stage` scene templates with camera, lighting, reusable asset imports, `.blend` saving, PNG preview rendering, and a result manifest.
- Added output signature/path/dimension validation, captured stdout/stderr logs, recoverable job tracking, project asset version registration, and pending human approvals for both outputs.
- Added API status, test-scene, and job-log routes plus a Blender executable path control on the Providers page.
- Backend suite: 24 passed. Frontend suite: 4 passed. TypeScript production build and Python compilation pass. Blender integration tests cover provider detection/configuration, contract restrictions, subprocess options, output validation, asset approvals, logs, and failure capture. Blender was not found by the full discovery check on the development machine, so a real scene/render has not yet been run here.

Updated: 2026-12-02

## Phase 11 — Storyboard and scene manager

- Added episode storyboard records with ordered scenes, character/location links, dialogue, narration, sound notes, and ordered shots.
- Scene breakdown requires an explicitly approved screenplay version belonging to the same episode; exact source version is recorded.
- Scene and shot edits/reorders create immutable storyboard snapshots; scene duration is calculated from shot durations when shots exist.
- Added project-scoped location, character, and image-reference validation, exact-version storyboard approval, and stale-state detection when the screenplay advances.
- Added the Storyboard workspace with approved screenplay selection, scene editing, shot editing/reordering, preview, version history, and human review controls.
- Backend suite: 20 passed. Frontend suite: 4 passed. TypeScript production build passes. Applied migration `0009_storyboard_scene_manager` to the configured database on 2026-12-02 after creating a pre-migration backup; SQLite integrity check passed and the foreign-key check is clear.

Updated: 2026-12-02

## Phase 10 — Character and location studio

- Added project-bound character profiles, immutable profile versions, and independently versioned costume records.
- Added reusable location profiles and location version history.
- Added exact asset-version assignments per profile version, with image galleries and visible asset-type labels.
- Added project-scoped creative dependencies with self-link/cycle prevention.
- Added exact-version human approval support for character, costume, and location profiles.
- Asset deletion is blocked while a character, costume, or location references that asset.
- Backend suite: 19 passed. Frontend production build and Python compilation pass.
- Applied Alembic migration `0008_character_location_studio` to the configured StoryForge database.

## Phase 9 — Story and screenplay engine

- Added structured story, screenplay, character, narration, dialogue, and plot schemas backed by SQLite story/version records.
- Added a real Ollama `/api/chat` adapter that requires Ollama to be enabled, reachable, and to report the selected model as already installed.
- Added story generation, selected-section regeneration, human section edits, immutable version history, and exact-version approval.
- Added explicit Markdown and HTML export, gated on approval of the same story version.
- Added the Story Studio UI with Hindi-capable text editing, model availability state, error handling, version selection, review actions, and export controls.
- Applied Alembic migrations through `0007_story_approval_delete_rule` to the configured StoryForge database.

Updated: 2026-12-02

## Foundation and backend database

- [x] React + TypeScript + Vite frontend scaffold
- [x] FastAPI backend scaffold and versioned health endpoint
- [x] Shared health response contract
- [x] Tauri 2 desktop shell configuration
- [x] Local settings and `.env.example`
- [x] Project rules, ignore rules, architecture and startup documentation
- [x] Development dependencies installed in local npm and Python environments
- [x] Browser frontend build verified
- [x] FastAPI health endpoint verified
- [x] Tauri 2 shell compiled and opened in development mode
- [x] SQLite models and migrations
- [x] Responsive frontend shell and dashboard
- [x] Navigation for all planned production sections
- [x] Dashboard wired to real system, project, and job endpoints
- [x] Loading, empty, error, and project creation states
- [x] Frontend component tests and TypeScript production build
- [x] Project and episode CRUD APIs, filtering, archive/restore, metadata and progress
- [x] Project manager listing/detail/settings and episode management UI
- [x] Project deletion confirmation and dependent-data behavior
- [ ] Job orchestration, approval workflows, provider integrations, and production pipeline
- [x] Hardware inspection script and draft report/compatibility matrix created; actual PC hardware values still need collection in native PowerShell
- [x] Local asset storage, version history, integrity verification, approved asset protection, and disk monitoring
- [x] Full SQLite plus asset backup and restore service with restore tests
- [x] Persistent jobs, idempotent creation, atomic worker claims, retry/timeout policy, cancellation, and startup recovery
- [x] Output validation and explicit human approvals tied to asset versions

## Validation state

The latest source migration is `0013_video_rendering_exports`. It persists versioned animation scenes with exact character and location asset-version references. Blender render output is job-tracked and awaits human approval for the `.blend` and both previews. The available development machine has not demonstrated a real Blender render; automated animation tests use a mocked Blender subprocess. The configured database has been backed up and migrated through `0013_video_rendering_exports`; the pre-Phase 16 SQLite backup is `C:\StoryForgeData\backups\storyforge-pre-phase16-20261202.sqlite3`. Hardware details remain unconfirmed until collected in a native Windows session. Story and production media generation still depend on their respective local providers; no models or checkpoints are installed.

Phase 14 adds the initial Blender animation workflow: character transforms, basic idle/walk/run/gesture motion, camera motion, conditional shape-key expressions, lighting, render previews, scene save/reopen validation, and recoverable job errors. Advanced animation and lip-sync are not implemented. See [ANIMATION_ENGINE.md](ANIMATION_ENGINE.md).
# Phase 8 — Local provider framework

- Added a local provider registry for Ollama, ComfyUI, Piper, Blender, and FFmpeg with bounded live checks, capability reporting, version tracking, saved connection settings, and useful unavailable/error states.
- Added `/api/v1/providers` plus provider check and configuration endpoints. HTTP provider URLs are restricted to localhost/loopback.
- Provider-aware job requests now require an enabled, reachable provider before entering the queue.
- Added the Providers dashboard page. It does not generate sample outputs or download models.
- Real generation and synthesis worker handlers are still registered separately; this phase adds provider readiness and job gating, not generated creative results.
