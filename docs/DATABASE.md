# Database and backend

## Storage

The backend uses SQLAlchemy 2 with SQLite. The default database is `C:\StoryForgeData\storyforge.sqlite3`; override it with `STORYFORGE_DATABASE`. SQLite foreign key enforcement is enabled on every SQLAlchemy connection. IDs are UUID strings. Media binaries are deliberately excluded from the schema; store those files under the data root and keep only metadata/path/checksum records in SQLite.

## Initial schema

Alembic migration `0001_initial` creates projects, episodes, settings, providers, jobs, job events, and approvals. Project deletion cascades to its episodes and approvals; jobs/events and approvals use explicit foreign-key deletion behavior. Episode numbers are unique within a project.

Migration `0002_project_episode_metadata` adds project language, genre, target duration, and creative guidelines plus episode synopsis and optional duration override. Existing projects migrate with Hindi, drama, and 15-minute defaults. Project and episode IDs are generated server-side as UUIDs; input schemas reject client-supplied IDs and extra fields.

Migration `0003_local_assets` adds `assets` and `asset_versions`. Migration `0004_asset_version_filenames` preserves each version's original filename. Only metadata, relative paths, sizes, MIME types, checksums, and approval state are stored in SQLite. Media bytes remain on the filesystem. Project deletion is blocked while it has assets, preventing silent metadata or file loss.

Migration `0005_recoverable_jobs_approvals` adds idempotency keys, active duplicate keys, lease/worker ownership, attempts, timeouts, retry scheduling, timestamps, and error details to jobs. It also links approvals to exact asset versions. Job payload and output metadata are limited to 1 MiB; media must be imported as an asset and referenced by ID.

Migration `0006_story_engine` adds project-linked stories and immutable structured story versions, plus an optional exact story-version reference on approvals. Story content is JSON metadata in SQLite and is Unicode-preserving; exports are generated only on explicit download and only after approval of that exact version.

Migration `0007_story_approval_delete_rule` lets approval links be cleared if their story version is removed as part of a parent-project deletion.

Migration `0008_character_location_studio` adds project-linked characters, immutable character versions, separately versioned costumes, versioned locations, exact-version asset assignments, and project-scoped creative dependencies. Character, costume, and location approvals link to their exact profile versions. Asset assignments reference both the asset and asset-version rows, and prevent deletion until the reference is removed.

Migration `0009_storyboard_scene_manager` adds versioned episode storyboards, ordered scenes and shots, and exact storyboard approvals. Migration `0010_hindi_voice_audio` adds project voice profiles and immutable logical audio takes, each linked to exact audio/subtitle asset versions, voice license label, duration, sample rate, dialogue timing metadata, and provider job history. WAV and subtitle contents stay in the filesystem asset store.

The configured local database is at `0013_video_rendering_exports` (2026-12-02). Before Phase 16, a consistent SQLite backup was saved to `C:\StoryForgeData\backups\storyforge-pre-phase16-20261202.sqlite3`; the migrated database passed SQLite integrity and foreign-key checks. The pre-Phase 15 backup remains available at `C:\StoryForgeData\backups\storyforge-pre-phase15-20261202.sqlite3`.

## Commands

From the repository root, create and activate the Python 3.12 virtual environment and install dependencies as described in `README.md`. Then apply or inspect migrations:

```powershell
cd backend
..\.venv\Scripts\alembic.exe upgrade head
..\.venv\Scripts\alembic.exe current
..\.venv\Scripts\alembic.exe downgrade -1
..\.venv\Scripts\alembic.exe upgrade head
..\.venv\Scripts\python.exe -m pytest -q
```

Use `alembic revision --autogenerate -m "describe schema change"` to propose later migrations, review the generated operations, and commit the migration. Never edit an already-applied migration to change a deployed schema.

## API

- `GET /api/v1/health`: API and database connectivity.
- `GET /api/v1/system/status`: SQLite version, database location/size, and registered entity names.
- `GET /api/v1/projects`: list project metadata.
- `POST /api/v1/projects`: create a project.
- `GET /api/v1/projects/{id}` and `PATCH /api/v1/projects/{id}`: read/update project metadata.
- `GET /api/v1/projects?search=...&status=active|archived|all`: search and filter project records.
- `POST /api/v1/projects/{id}/archive` and `/restore`; `DELETE /api/v1/projects/{id}`.
- `GET|POST /api/v1/projects/{id}/episodes`: list/create episodes.
- `GET|PATCH|DELETE /api/v1/projects/{id}/episodes/{episode_id}`: read/update/delete an episode.
- `GET /api/v1/storage/status`: free/total disk space, asset count/size, and low-space warning state.
- `POST /api/v1/projects/{id}/assets?filename=...`: import raw file bytes; send the file's MIME type in `Content-Type`.
- `GET /api/v1/projects/{id}/assets` and `GET /api/v1/assets/{id}/download`: list and retrieve assets.
- `POST /api/v1/assets/{id}/versions?filename=...`, `GET /api/v1/assets/{id}/versions`, `GET /api/v1/assets/{id}/versions/{N}/download`, and `POST /api/v1/assets/{id}/verify`: add/retrieve versions, inspect history, and verify integrity (optionally `?version=N`).
- `POST /api/v1/assets/{id}/approve`, `/unapprove`, and `DELETE /api/v1/assets/{id}`: protect approved assets from deletion.
- `GET|POST /api/v1/storage/backups`: list/create full database-plus-media backups. `POST /api/v1/storage/restore` accepts `{"filename":"storyforge-....zip"}` from the configured backup directory and requires an application restart after restore.
- `POST /api/v1/storage/temp/cleanup?older_than_hours=24`: clean old temporary files.
- `POST /api/v1/jobs` and `GET /api/v1/jobs`: create idempotent jobs and inspect job history.
- `POST /api/v1/jobs/claim`: atomically claim one available job and return a per-attempt lease token.
- `POST /api/v1/jobs/{id}/heartbeat`, `/complete`, `/fail`, `/cancel`, and `/retry`: report progress/results, fail or cancel, and retry jobs.
- `GET /api/v1/jobs/{id}/events` and `POST /api/v1/jobs/maintenance`: inspect history and process timed-out jobs.
- `GET|POST /api/v1/approvals` and `POST /api/v1/approvals/{id}/decision`: create pending reviews for exact asset versions and record explicit human decisions.
- `GET|POST /api/v1/projects/{id}/stories`: list stories and request structured story generation from an enabled, reachable local Ollama model already installed on this PC.
- `GET /api/v1/stories/{id}` and `/versions`: read current story and immutable version history.
- `PATCH /api/v1/stories/{id}/sections`: edit one validated story or screenplay section and save a new version.
- `POST /api/v1/stories/{id}/sections/{section}/regenerate`: regenerate only one section using the selected installed Ollama model.
- `POST /api/v1/stories/{id}/versions/{version_id}/approval` and `POST /api/v1/approvals/{id}/decision`: request and decide human review for an exact story version.
- `GET /api/v1/stories/{id}/versions/{version_id}/export?format=markdown|html`: explicitly download an approved version as Markdown or HTML.
- `GET /api/v1/episodes/{id}/storyboard` and `POST /api/v1/episodes/{id}/storyboard/generate`: view an episode storyboard and create its scene breakdown from an explicitly approved screenplay version.
- `POST /api/v1/episodes/{id}/scenes`, `PATCH|DELETE /api/v1/scenes/{id}`, and `POST /api/v1/episodes/{id}/scenes/reorder`: manage and reorder scene plans.
- `POST /api/v1/scenes/{id}/shots`, `PATCH|DELETE /api/v1/shots/{id}`, and `POST /api/v1/scenes/{id}/shots/reorder`: manage shots, their scene relationship, durations, character positions, and exact asset-version references.
- `GET /api/v1/storyboards/{id}/versions` and `/versions/{version_id}`: inspect immutable storyboard snapshots.
- `POST /api/v1/storyboards/{id}/versions/{version_id}/approval`: request human review for the exact current, non-stale storyboard version; decide through the standard approval endpoint.
- `GET|POST /api/v1/projects/{id}/characters`, `GET|PATCH /api/v1/characters/{id}`, and `GET /api/v1/characters/{id}/versions`: manage character profiles and immutable versions.
- `GET|POST /api/v1/characters/{id}/costumes`, `PATCH /api/v1/costumes/{id}`, and `GET /api/v1/costumes/{id}/versions`: create and version costume records.
- `GET|POST /api/v1/projects/{id}/locations`, `GET|PATCH /api/v1/locations/{id}`, and `GET /api/v1/locations/{id}/versions`: manage reusable project locations and their histories.
- `GET|POST /api/v1/creative-assets`: link a project's exact asset version to a current character, costume, or location version; `DELETE /api/v1/creative-assets/{id}` removes a link.
- `GET|POST /api/v1/creative/dependencies` and `DELETE /api/v1/creative/dependencies/{id}`: record and remove same-project creative dependencies with cycle protection.
- `POST /api/v1/creative/{owner_type}/{owner_id}/versions/{version_id}/approval`: request human approval for an exact current character, costume, or location version.
- `GET|POST /api/v1/projects/{id}/voice-profiles`: list/register local Hindi Piper profiles; the profile points at existing ONNX/config/model-card files and stores license review state.
- `PUT /api/v1/characters/{id}/voice-assignment`: assign a same-project voice profile and create a new immutable character profile version.
- `POST /api/v1/projects/{id}/audio/generate`: generate local pronunciation/narration/dialogue audio from an installed, enabled Piper CLI and user-registered Hindi model.
- `GET /api/v1/projects/{id}/audio/takes`: list audio line versions, measured durations, estimated timings, and exact WAV/SRT download URLs.
- `GET|POST /api/v1/projects/{id}/animation/scenes`, `GET|PUT /api/v1/animation/scenes/{scene_id}`, and `GET /api/v1/animation/scenes/{scene_id}/versions`: manage immutable animation scene versions pinned to exact character and location asset versions.
- `POST /api/v1/animation/scenes/{scene_id}/render` and `GET /api/v1/animation/scenes/{scene_id}/renders`: create and inspect durable Blender render jobs.

Project deletion removes its episodes and approvals through foreign-key rules. Jobs remain as history with project and episode references cleared; job events remain attached to those jobs. Episode progress is the average progress of its non-cancelled jobs and is zero when no jobs exist.

Job states are `queued`, `running`, `completed`, `failed`, `cancelled`, `needs_review`, and `interrupted`. A worker must claim a job and present its lease token to update it; stale workers cannot complete a reclaimed job. Repeated idempotency keys return the original job only when the request matches. Identical active requests are blocked. Startup changes running jobs to interrupted; retryable attempts can then be reclaimed. Timeouts and failures retry with bounded exponential delay until the configured attempt limit.

Approvals begin as `pending` and reference `asset_version_id`. Job output validation may create pending approval records; no code path marks creative output approved automatically. Only an explicit decision action can approve, reject, or request revision. Pending approvals for an earlier asset version become stale when a new version is added.

Successful responses use `{ "data": ..., "request_id": ... }`. Errors use `{ "error": { "code": ..., "message": ..., "details": ... }, "request_id": ... }`.

## Backups

`app.backup.backup_database(engine, destination)` uses SQLite's online backup API for a consistent database copy. `app.backup_restore.BackupRestoreService` creates a ZIP containing that copy plus all asset files, with per-file checksums. Restore validates archive paths and checksums and runs SQLite integrity validation before replacement. Keep backup copies on another physical device for drive-failure protection; no application can protect data from failure of the only stored copy.

## Video editor timeline

Migration `0012_video_editor_timeline` adds project/episode-linked timelines, ordered tracks, and ordered clips. Clip records point to an exact `asset_version_id` or an `audio_take_id`; media remains in the existing on-disk asset store. Integer millisecond fields store timeline start, source-in, duration, and probed source duration. Track volume/mute and clip volume are saved in SQLite. Unique track/clip ordering constraints and foreign keys preserve relationships. API edits require a revision number to avoid stale concurrent updates. See [VIDEO_EDITOR.md](VIDEO_EDITOR.md) for the routes and preview behavior.

## Video export history

Migration `0013_video_rendering_exports` adds `video_exports`, linking the project, timeline revision, recoverable export job, settings, progress/state, and exact MP4/SRT/metadata asset versions. Final media and scene intermediates remain files under project storage; SQLite stores only metadata and references. A successful transcode is not recorded until FFprobe validates the completed file. The job completes to `needs_review` with pending exact-version approvals for the MP4 and SRT. See [VIDEO_EXPORTS.md](VIDEO_EXPORTS.md).
