# Video editor and timeline

The editor keeps a project timeline, ordered tracks, and ordered clips in SQLite. Media bytes remain in the local asset store. Timeline timestamps and source trims are integer milliseconds; the backend probes the selected media when adding a clip and prevents a source trim from exceeding that measured duration. Each edit carries an expected timeline revision, so a stale editor cannot silently overwrite newer changes.

## Track and source rules

A new timeline starts with Video, Dialogue, Narration, Music, Sound effects, and Subtitles tracks. More tracks can be added, renamed, reordered, muted, and assigned a volume from 0 to 1. Clips can be moved between compatible tracks, reordered, trimmed, repositioned, and removed. Imported assets link to an exact asset version. Generated AudioTake records can be placed only on their matching dialogue or narration track. Audio and video sources must match the target track; subtitle assets are supported on subtitle tracks. Missing files and changed file sizes are shown in the editor.

## API

- `GET|POST /api/v1/projects/{project_id}/timelines`: list or create timelines for a project (optionally pass an `episode_id` when creating).
- `GET|PATCH /api/v1/timelines/{timeline_id}`: reopen or rename a timeline.
- `POST /api/v1/timelines/{timeline_id}/tracks`, `PATCH|DELETE /api/v1/timeline-tracks/{track_id}`, and `PUT /api/v1/timelines/{timeline_id}/tracks/order`: manage lanes.
- `POST /api/v1/timeline-tracks/{track_id}/clips`, `PATCH|DELETE /api/v1/timeline-clips/{clip_id}`, and `PUT /api/v1/timeline-tracks/{track_id}/clips/order`: manage clips and their timing, source trims, volume, and track placement.
- `GET /api/v1/timeline-media/{asset_version_id}`: stream an available asset version for preview. Starlette's file response supports HTTP byte ranges; the browser requests media metadata and streams content on demand.

Mutating requests include `expected_revision`. The API returns HTTP 409 when the supplied revision is stale. The server computes timeline duration from the latest clip end. SQLite foreign keys prevent removing a referenced source version or audio take. Clips do not copy media into the database or load full video/audio files into memory.

## Preview and limits

The browser timeline provides a playhead, video preview, concurrent dialogue/narration/music/effects preview, and subtitle cue overlay. Media elements use lazy preload behavior; large files are streamed rather than read into application memory. FFprobe is used for supported media duration metadata, WAV duration is read from its header, and subtitle duration is derived from cue timestamps. If FFprobe is unavailable or cannot read a format, importing that media as a timeline clip fails with a clear error. Preview is a lightweight monitor, not a final mixed/exported render. There is no timeline export or audio mixing feature in this phase.

## Validation

Backend tests cover duration probing, clip timing and trim bounds, track compatibility, revision conflicts, reorder/move operations, persistence after reload, missing media, and HTTP range preview. The frontend production build and component tests cover application integration. No media files or models are downloaded by these checks.
