# StoryForge AI architecture

## Foundation

The repository is a local modular application with four main parts:

- `frontend/`: React and TypeScript user interface, built by Vite.
- `backend/`: Python 3.12 FastAPI service, bound to loopback.
- `shared/contracts/`: frontend-facing API types; API routes are versioned.
- `src-tauri/`: Tauri 2 desktop host that loads the same Vite frontend used by browser development.

SQLite stores project, episode, job, provider, approval, and asset metadata. Alembic migrations manage schema changes. Images, models, Blender files, documents, audio, video, subtitles, and rendered scene files live on disk under the configurable data root; SQLite stores paths, sizes, MIME types, SHA-256 checksums, and version history rather than file blobs.

## Runtime flow

```text
Browser or Tauri WebView
        │ HTTP on 127.0.0.1
        ▼
FastAPI service ── SQLite metadata
        │
        ├── local project and asset files
        ├── backup/restore archives
        ├── local worker and recoverable job queue
        └── local provider registry (Ollama, ComfyUI, Piper, Blender, FFmpeg)
```

Vite serves at `127.0.0.1:1420`. FastAPI serves at `127.0.0.1:8000`. CORS permits the local Vite origins and Tauri's Windows WebView origin. Keep loopback binding and restrict the API surface as it grows.

## Configuration

Backend settings use `STORYFORGE_API_HOST`, `STORYFORGE_API_PORT`, `STORYFORGE_APP_NAME`, `STORYFORGE_DATABASE`, `STORYFORGE_DATA_DIR`, and optional `STORYFORGE_PROJECTS_DIR`, `STORYFORGE_ASSETS_DIR`, `STORYFORGE_TEMP_DIR`, and `STORYFORGE_BACKUPS_DIR`. Storage monitoring uses `STORYFORGE_LOW_STORAGE_WARNING_GB`; imports are capped by `STORYFORGE_MAX_ASSET_SIZE_BYTES`. Frontend API URL uses `VITE_API_BASE_URL`. `.env.example` documents defaults; secrets and local overrides are excluded by `.gitignore`.

Assets are imported as raw request bodies to stream large files through a temporary file. The API checks the filename extension, declared MIME type, and supported file signatures, generates its own storage path, stores a SHA-256 digest and metadata, and retains prior versions. Storage status reports free space on both the data and asset volumes, the configured low-space warning threshold, and tracked bytes across all stored versions. Backups combine an online SQLite copy with the on-disk asset tree in a checksummed ZIP archive. Restore validates archive paths, file hashes, and SQLite integrity before replacing the configured database and asset tree.

The SQLite job queue persists attempts, leases, deadlines, idempotency keys, error details, and event history. Workers atomically claim queued work and must present a per-attempt lease token for progress or completion. Startup marks previously running jobs interrupted so they can be reclaimed safely. The local executor accepts registered Python handlers and does not run user-provided shell commands. Creative job outputs reference asset-version IDs; they enter `needs_review` and create `pending` approvals. Human decisions are explicit and are recorded against that exact version.

## Local providers

`GET /api/v1/providers` performs bounded, live checks for Ollama (`/api/version` and `/api/tags`), ComfyUI (`/system_stats`), and the local Piper, Blender, and FFmpeg executables. Executable checks use `--version` without a shell. Provider status, enabled state, timeout, local endpoint, and last seen version are stored in the existing `providers` table. Configurable HTTP endpoints are restricted to loopback addresses. Checks report unavailable providers and errors without generating content or downloading models. Jobs may name a `provider_key`; enqueueing such a job requires that provider to be enabled and currently reachable. Generation handlers remain explicit worker registrations; the provider page tests connectivity only.

## Story and screenplay engine

Stories belong to a project and may also link to an episode. Every generation, manual section edit, or section regeneration appends a validated immutable version. Story generation and selected-section regeneration require the enabled local Ollama provider and a model name returned by its live `/api/tags` check; model calls use Ollama's structured JSON response format and validate the full story schema before saving. The content shape includes concept, logline, synopsis, plot beats, characters, conflict, twists, climax, ending, scenes, narration blocks, and dialogue. No fallback or hardcoded story output is generated. Human approval references the exact story version, and Markdown or HTML export is available only for a version with an explicit approval decision.

## Character and location studio

Characters and locations belong to projects. Character profiles and location profiles are immutable version snapshots; costumes have independent version histories. Asset assignments point to a precise asset version and profile version, so reference galleries remain accurate over time. UI labels use the stored asset type and purpose; an image reference is never shown as a completed 3D model. Dependencies are project-scoped and checked to prevent self-links and cycles. Approvals reference exact character, location, or costume profile versions and require an explicit human decision.

## Storyboard and scene manager

Each episode can have one storyboard with ordered production scenes and ordered shots. A storyboard generation request must name a screenplay version that belongs to that episode and has an explicit approved decision. Generated scene rows retain the screenplay dialogue and narration, match known project characters and locations where possible, and record that exact screenplay version as their source. Every edit, reorder, shot change, and regeneration writes an immutable storyboard version snapshot. Scene duration is the sum of its shot durations when shots exist; otherwise it uses the planned scene duration. A storyboard is marked stale when its source story has a later version; pending and approved storyboard reviews are then marked stale, and stale boards cannot be submitted for approval. Storyboard approvals reference the exact storyboard version.

## Development modes

- Browser: run API and `npm run dev` independently.
- Desktop: run API, then `npm run desktop:dev`; Tauri starts Vite through its `beforeDevCommand`.
- Build: `npm run build` creates `dist/`, consumed by Tauri's bundle configuration.

No cloud service or paid API is required. The frontend currently uses a hosted Google Fonts stylesheet as an optional visual enhancement; system sans-serif fallback remains available, and the stylesheet can be removed to make the interface fully offline.
