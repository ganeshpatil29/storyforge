# Video rendering and export

Phase 16 adds a local FFmpeg export pipeline for the saved Video Editor timeline. It renders each active video clip into its own normalized intermediate MP4, validates each scene MP4 with FFprobe, then composites those scene videos at their timeline positions and mixes dialogue, narration, music, and effects with their track/clip gain and exact start times. Gaps render as black frames. Embedded audio from source video clips is not mixed; use the timeline's audio tracks for dialogue, music, and effects.

## Export settings

- Container: MP4 with `+faststart` for ordinary player compatibility.
- Video: H.264, 16:9, default 1920×1080, with 24 or 30 fps.
- Quality: configurable CRF (18–35) and video bitrate (500–40,000 kbps); default CRF 23 and 8,000 kbps.
- Audio: AAC, stereo, 48 kHz, 192 kbps.
- Captions: UTF-8 SRT sidecar. Explicit subtitle-track cues are shifted by each clip's timeline start and source trim. If the timeline has no explicit cues, generated voice-take sentence timings are used when available. Those generated timings remain estimated, not phoneme-aligned.

Encoder selection inspects the installed FFmpeg build and prefers `libx264`, then Windows Media Foundation `h264_mf`, then FFmpeg's AMD AMF `h264_amf` encoder when present. Quality and bitrate controls are translated for each encoder. No GPU, ROCm, or AMD acceleration is assumed; CPU `libx264` is preferred when available. Hardware encoder startup/render errors are stored on the failed export job.

## Workflow and API

- `POST /api/v1/timelines/{timeline_id}/exports` queues an export for the exact current timeline revision. The request requires `expected_revision`; output width/height, FPS, bitrate, CRF, and timeout can be set. Default resolution is 1920×1080.
- `GET /api/v1/timelines/{timeline_id}/exports` returns persistent export history and progress.
- `GET /api/v1/video-exports/{export_id}` refreshes one export.
- `POST /api/v1/video-exports/{export_id}/cancel` cancels a queued/running process.
- `POST /api/v1/video-exports/{export_id}/retry` safely retries a failed or interrupted export in a unique working folder.
- Completed files appear as normal project assets and can be downloaded with the asset API. The metadata JSON and SRT are also saved as assets.

Progress is read from FFmpeg's progress protocol and persisted in the job queue. The runner uses argument-list subprocess calls with `shell=False`, no stdin, bounded timeout, trusted on-disk asset-version paths, and bounded clip count. It verifies source SHA-256 values before encoding and refuses a timeline revision that changed after the export was queued. A failed attempt retains stderr logs and intermediates under `C:\StoryForgeData\projects\<project-id>\renders\exports` (or the configured projects directory); retry creates a new unique attempt folder.

An export remains failed until FFprobe validates the final MP4 container, H.264 codec, AAC stereo stream, selected resolution, frame rate, and duration against the timeline. Scene MP4 intermediates are checked before composition too. Successful video and subtitle asset versions receive pending human approvals through the existing job queue; they are never auto-approved. Export approval/decision remains a separate review action.

The backend allows up to 64 active timeline clips per export and a 24-hour timeline. It estimates disk needs before queueing and keeps intermediate scene MP4s for audit/recovery. Long full-HD renders can require substantial disk space and CPU time. This phase exports video clips already present on the timeline; Blender `.blend` files and still images must first be rendered/imported as video clips. Subtitles are delivered as a sidecar SRT; this phase does not burn captions into the image or produce a separate surround mix.

## Validation

The end-to-end test creates a short scene clip, uses a Hindi dialogue WAV starting later on the timeline, exports an MP4 and SRT, checks the resulting audio start offset, runs FFprobe, decodes the output, and verifies asset history. Other tests cover input constraints, cancellation, retry, and failure states. To use export on another PC, first check the local FFmpeg provider/version and H.264 encoders; StoryForge does not install FFmpeg or download media/model assets automatically.
