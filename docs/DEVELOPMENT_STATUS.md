# Development status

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

Updated: 2026-12-01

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

Phases 2–7 provide the application foundation, project/episode manager, local asset storage, recoverable job queue, and human approval workflow. The live `C:\StoryForgeData\storyforge.sqlite3` database is migrated to `0005_recoverable_jobs_approvals`; integrity check is `ok`, foreign-key check is clear, and current project/asset/job/approval counts are all zero. Full pre-upgrade backup: `C:\StoryForgeData\backups\storyforge-20261201T103958Z-5f081ae7.zip`. Backend: 18 tests pass; frontend: 4 tests pass; production build succeeds. The hardware script still needs a native PowerShell run to collect exact PC hardware. AI provider integrations and the production pipeline remain future work.
# Phase 8 — Local provider framework

- Added a local provider registry for Ollama, ComfyUI, Piper, Blender, and FFmpeg with bounded live checks, capability reporting, version tracking, saved connection settings, and useful unavailable/error states.
- Added `/api/v1/providers` plus provider check and configuration endpoints. HTTP provider URLs are restricted to localhost/loopback.
- Provider-aware job requests now require an enabled, reachable provider before entering the queue.
- Added the Providers dashboard page. It does not generate sample outputs or download models.
- Real generation and synthesis worker handlers are still registered separately; this phase adds provider readiness and job gating, not generated creative results.

