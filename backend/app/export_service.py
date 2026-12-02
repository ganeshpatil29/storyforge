from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import SessionLocal
from .jobs import JobQueueService
from .models import Asset, AssetVersion, AudioTake, Job, Timeline, TimelineClip, TimelineTrack, VideoExport, now_utc
from .schemas import JobCreate
from .settings import Settings, settings
from .storage import AssetStorageService
from .export_schemas import VideoExportCreate


_processes: dict[str, subprocess.Popen] = {}
_process_lock = threading.Lock()
_TIMESTAMP = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[,.](\d{1,3})")


def _stamp(milliseconds: int) -> str:
    milliseconds = max(0, milliseconds)
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, millis = divmod(remainder, 1_000)
    return f"{hours:02}:{minutes:02}:{seconds:02},{millis:03}"


def _time_ms(raw: str) -> int:
    match = _TIMESTAMP.fullmatch(raw.strip())
    if not match:
        raise ValueError("Subtitle file contains an invalid timestamp.")
    hours, minutes, seconds, millis = match.groups()
    fraction = int((millis + "00")[:3])
    return ((int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds)) * 1000) + fraction


def parse_subtitle_cues(path: Path) -> list[dict[str, Any]]:
    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("Subtitle source exceeds the 8 MiB export limit.")
    text = path.read_text(encoding="utf-8-sig")
    blocks = re.split(r"\r?\n\s*\r?\n", re.sub(r"^\ufeff?WEBVTT[^\r\n]*\r?\n", "", text, flags=re.I))
    cues = []
    for block in blocks:
        lines = block.strip().splitlines()
        timing_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if timing_index is None:
            continue
        start_text, end_text = (part.strip().split()[0] for part in lines[timing_index].split("-->", 1))
        start, end = _time_ms(start_text), _time_ms(end_text)
        content = "\n".join(lines[timing_index + 1:]).strip()
        if content and end > start:
            cues.append({"start_ms": start, "end_ms": end, "text": content})
    return cues


class VideoExportService:
    def __init__(self, session: Session, configuration: Settings = settings):
        self.session = session
        self.configuration = configuration
        self.queue = JobQueueService(session)
        self.storage = AssetStorageService(session, configuration)

    def _timeline(self, timeline_id: str) -> Timeline:
        timeline = self.session.get(Timeline, timeline_id)
        if timeline is None:
            raise HTTPException(status_code=404, detail="Timeline not found.")
        return timeline

    def _export(self, export_id: str) -> VideoExport:
        row = self.session.get(VideoExport, export_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Video export was not found.")
        return row

    def _read(self, row: VideoExport) -> dict:
        job = self.session.get(Job, row.job_id)
        status = row.status
        progress = row.progress
        message = row.error_message
        if job:
            if job.status in {"queued", "running", "failed", "cancelled", "interrupted"}:
                status = job.status
            progress = max(progress, job.progress) if status == "running" else row.progress
            message = job.error_message or message
        return {"id": row.id, "project_id": row.project_id, "timeline_id": row.timeline_id, "job_id": row.job_id,
            "timeline_revision": row.timeline_revision, "settings": row.settings, "status": status, "progress": progress,
            "output_asset_id": row.output_asset_id, "output_asset_version_id": row.output_asset_version_id,
            "subtitle_asset_id": row.subtitle_asset_id, "subtitle_asset_version_id": row.subtitle_asset_version_id,
            "metadata_asset_id": row.metadata_asset_id, "metadata_asset_version_id": row.metadata_asset_version_id,
            "metadata": row.metadata_json, "error_message": message,
            "created_at": row.created_at, "updated_at": row.updated_at}

    def get(self, export_id: str) -> dict:
        return self._read(self._export(export_id))

    def list(self, timeline_id: str) -> list[dict]:
        self._timeline(timeline_id)
        rows = self.session.scalars(select(VideoExport).where(VideoExport.timeline_id == timeline_id).order_by(VideoExport.created_at.desc()).limit(100))
        return [self._read(row) for row in rows]

    def queue_export(self, timeline_id: str, request: VideoExportCreate) -> VideoExport:
        timeline = self._timeline(timeline_id)
        if timeline.revision != request.expected_revision:
            raise HTTPException(status_code=409, detail=f"Timeline changed; reload revision {timeline.revision} before exporting.")
        project_id = timeline.project_id
        if not self.session.scalar(select(TimelineTrack.id).where(TimelineTrack.timeline_id == timeline.id)):
            raise HTTPException(status_code=422, detail="Timeline has no tracks.")
        clips = list(self.session.scalars(select(TimelineClip).join(TimelineTrack).where(TimelineTrack.timeline_id == timeline.id)))
        if not clips or not any((track := self.session.get(TimelineTrack, clip.track_id)) is not None and track.track_type == "video" and not track.muted for clip in clips):
            raise HTTPException(status_code=422, detail="Add at least one unmuted video scene clip before exporting.")
        if len(clips) > 64:
            raise HTTPException(status_code=422, detail="A single export supports at most 64 timeline clips to keep subprocess arguments bounded.")
        ffmpeg, ffprobe = self._executables()
        encoders = self._available_encoders(ffmpeg)
        encoder = next((name for name in ("libx264", "h264_mf", "h264_amf") if name in encoders), None)
        if encoder is None:
            raise HTTPException(status_code=503, detail="FFmpeg is installed, but no H.264 encoder (libx264, Media Foundation, or AMD AMF) is available.")
        duration_ms = max(clip.start_ms + clip.duration_ms for clip in clips)
        estimate_bytes = int(duration_ms / 1000 * (request.video_bitrate_kbps * 1000 / 8 + 192_000 / 8) * 2.5)
        free_bytes = shutil.disk_usage(self.configuration.data_root).free
        if estimate_bytes > free_bytes:
            raise HTTPException(status_code=507, detail=f"Export needs about {estimate_bytes // (1024 * 1024)} MiB of working space; only {free_bytes // (1024 * 1024)} MiB is free.")
        export_id = str(uuid.uuid4())
        self.session.commit()
        settings_data = request.model_dump(exclude={"expected_revision"}) | {"container": "mp4", "video_codec": "h264", "audio_codec": "aac", "audio_channels": 2, "subtitle_format": "srt"}
        job, _ = self.queue.create(JobCreate(project_id=project_id, episode_id=timeline.episode_id, kind="video_timeline_export",
            input_data={"export_id": export_id, "timeline_id": timeline.id, "timeline_revision": timeline.revision,
                "settings": settings_data, "ffmpeg_encoder": encoder}, idempotency_key=f"video-export:{export_id}",
            max_attempts=1, timeout_seconds=request.timeout_seconds, retry_delay_seconds=0))
        row = VideoExport(id=export_id, project_id=project_id, timeline_id=timeline.id, job_id=job.id,
            timeline_revision=timeline.revision, settings=settings_data, status="queued", progress=0)
        self.session.add(row)
        self.session.commit()
        return row

    @staticmethod
    def _executables() -> tuple[str, str]:
        ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
        if not ffmpeg or not ffprobe:
            raise HTTPException(status_code=503, detail="FFmpeg and FFprobe must both be installed and available on PATH.")
        return ffmpeg, ffprobe

    @staticmethod
    def _available_encoders(ffmpeg: str) -> set[str]:
        try:
            result = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=20, check=False, shell=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise HTTPException(status_code=503, detail=f"Could not inspect FFmpeg encoders: {exc}") from exc
        if result.returncode:
            raise HTTPException(status_code=503, detail="FFmpeg encoder check failed.")
        found = set()
        for line in result.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 2 and re.fullmatch(r"[VASD.]{6}", parts[0]) and parts[1].startswith(("libx264", "h264_")):
                found.add(parts[1])
        return found

    def cancel(self, export_id: str) -> dict:
        row = self._export(export_id)
        self.session.commit()
        job = self.queue.cancel(row.job_id, "Video export cancelled by the user.")
        with _process_lock:
            process = _processes.get(row.job_id)
        if process and process.poll() is None:
            process.terminate()
        row.status, row.progress, row.error_message = "cancelled", job.progress, job.error_message
        self.session.commit()
        return self._read(row)

    def retry(self, export_id: str) -> dict:
        row = self._export(export_id)
        self.session.commit()
        job = self.queue.retry(row.job_id, "Video export retry requested by the user.")
        row.status, row.progress, row.error_message = "queued", 0, None
        row.output_asset_id = row.output_asset_version_id = None
        row.subtitle_asset_id = row.subtitle_asset_version_id = None
        row.metadata_asset_id = row.metadata_asset_version_id = None
        row.metadata_json = None
        self.session.commit()
        return self._read(row)

    @staticmethod
    def _source_path(session: Session, clip: TimelineClip, track: TimelineTrack, project_id: str, storage: AssetStorageService) -> tuple[Path, AssetVersion, AudioTake | None]:
        take = session.get(AudioTake, clip.audio_take_id) if clip.audio_take_id else None
        version = session.get(AssetVersion, take.asset_version_id) if take else session.get(AssetVersion, clip.asset_version_id)
        asset = session.get(Asset, version.asset_id) if version else None
        if not version or not asset or asset.project_id != project_id:
            raise RuntimeError(f"Clip {clip.title} has no valid project asset version.")
        if not take and track.track_type in {"dialogue", "narration"}:
            raise RuntimeError(f"{track.track_type.title()} clip {clip.title} must reference a generated voice take.")
        try:
            path = storage.safe_asset_path(asset, version.relative_path)
        except HTTPException as exc:
            raise RuntimeError(f"Clip {clip.title} has an unsafe asset path.") from exc
        if not path.is_file():
            raise RuntimeError(f"Clip {clip.title} source is missing: {version.original_filename}.")
        if path.stat().st_size != version.size_bytes:
            raise RuntimeError(f"Clip {clip.title} source size changed; re-import or verify this exact asset version.")
        return path, version, take

    @staticmethod
    def _subtitle_file(session: Session, clip: TimelineClip, storage: AssetStorageService) -> list[dict[str, Any]]:
        version = session.get(AssetVersion, clip.asset_version_id) if clip.asset_version_id else None
        asset = session.get(Asset, version.asset_id) if version else None
        if not version or not asset:
            return []
        path = storage.safe_asset_path(asset, version.relative_path)
        return parse_subtitle_cues(path)

    @staticmethod
    def _shift_cues(cues: list[dict[str, Any]], clip: TimelineClip) -> list[dict[str, Any]]:
        result = []
        for cue in cues:
            start = max(clip.start_ms, clip.start_ms + cue["start_ms"] - clip.source_in_ms)
            end = min(clip.start_ms + clip.duration_ms, clip.start_ms + cue["end_ms"] - clip.source_in_ms)
            if end > start:
                result.append({"start_ms": start, "end_ms": end, "text": cue["text"]})
        return result

    def _run_ffmpeg_progress(self, argv: list[str], *, job: Job, worker: str, lease: str, export: VideoExport,
            progress_path: Path, stderr_path: Path, job_dir: Path, deadline: float, phase_start: int, phase_span: int, duration_ms: int) -> None:
        progress_path.unlink(missing_ok=True)
        with stderr_path.open("wb") as stderr:
            process = subprocess.Popen(argv, cwd=str(job_dir), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=stderr, shell=False, env=os.environ.copy())
            with _process_lock:
                _processes[job.id] = process
            try:
                last_progress = phase_start
                while process.poll() is None:
                    if time.monotonic() >= deadline:
                        process.kill()
                        process.wait(timeout=10)
                        raise TimeoutError(f"FFmpeg exceeded the {job.timeout_seconds}-second export timeout.")
                    state = self.queue.get(job.id)
                    cancelled = state.status == "cancelled"
                    self.session.commit()
                    if cancelled:
                        process.terminate()
                        try:
                            process.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            process.kill()
                        raise RuntimeError("Video export was cancelled.")
                    try:
                        text = progress_path.read_text(encoding="utf-8", errors="ignore") if progress_path.exists() else ""
                        values = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
                        out_us = int(values.get("out_time_us", "0"))
                        current = min(phase_start + phase_span, phase_start + int(out_us / max(1, duration_ms * 1000) * phase_span))
                    except (OSError, ValueError, ZeroDivisionError):
                        current = last_progress
                    if current > last_progress:
                        self.queue.heartbeat(job.id, worker, lease, min(99, current), "FFmpeg is rendering scenes and mixing the timeline.")
                        export.progress = current
                        self.session.commit()
                        last_progress = current
                    time.sleep(0.2)
                return_code = process.wait()
                if return_code != 0:
                    raise RuntimeError(f"FFmpeg exited with code {return_code}: {_tail(stderr_path)[-4000:]}")
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=10)
                with _process_lock:
                    _processes.pop(job.id, None)

    def _srt_for_timeline(self, tracks: list[TimelineTrack], clips_by_track: dict[str, list[TimelineClip]], project_id: str) -> tuple[str, int]:
        cues: list[dict[str, Any]] = []
        explicit_subtitles = False
        for track in tracks:
            if track.track_type != "subtitles" or track.muted:
                continue
            for clip in clips_by_track.get(track.id, []):
                if clip.asset_version_id:
                    subtitle_path, subtitle_version, _take = self._source_path(self.session, clip, track, project_id, self.storage)
                    if not hashlib_check(subtitle_path, subtitle_version.sha256):
                        raise RuntimeError(f"Subtitle clip {clip.title} failed SHA-256 integrity validation.")
                    cues.extend(self._shift_cues(self._subtitle_file(self.session, clip, self.storage), clip))
                    explicit_subtitles = True
        if not explicit_subtitles:
            for track in tracks:
                if track.track_type not in {"dialogue", "narration"} or track.muted:
                    continue
                for clip in clips_by_track.get(track.id, []):
                    if not clip.audio_take_id:
                        continue
                    take = self.session.get(AudioTake, clip.audio_take_id)
                    segments = (take.timings or {}).get("segments", []) if take else []
                    parsed = [{"start_ms": int(item["start_ms"]), "end_ms": int(item["end_ms"]), "text": str(item["text"])}
                        for item in segments if isinstance(item, dict) and "start_ms" in item and "end_ms" in item and item.get("text")]
                    if not parsed and take and take.subtitle_asset_version_id:
                        version = self.session.get(AssetVersion, take.subtitle_asset_version_id)
                        asset = self.session.get(Asset, version.asset_id) if version else None
                        if version and asset:
                            parsed = parse_subtitle_cues(self.storage.safe_asset_path(asset, version.relative_path))
                    cues.extend(self._shift_cues(parsed, clip))
        cues.sort(key=lambda cue: (cue["start_ms"], cue["end_ms"]))
        lines = []
        for index, cue in enumerate(cues, start=1):
            lines.append(f"{index}\n{_stamp(cue['start_ms'])} --> {_stamp(cue['end_ms'])}\n{cue['text']}")
        return ("\n\n".join(lines) + ("\n" if lines else ""), len(cues))

    def run(self, job_id: str) -> dict:
        job = self.queue.get(job_id)
        if job.kind != "video_timeline_export":
            raise HTTPException(status_code=404, detail="Video export job not found.")
        export_id = job.input_data["export_id"]
        export = self._export(export_id)
        self.session.commit()
        worker = f"ffmpeg-export:{job.id}"
        claimed = self.queue.claim_specific(job.id, worker)
        lease = claimed.lease_token
        if not lease:
            raise RuntimeError("Video export job is missing its worker lease.")
        progress_path = stderr_path = output_path = None
        process = None
        try:
            timeline = self._timeline(export.timeline_id)
            if timeline.revision != export.timeline_revision:
                raise RuntimeError("Timeline changed after this export was queued; queue a new export for the current revision.")
            tracks = list(self.session.scalars(select(TimelineTrack).where(TimelineTrack.timeline_id == timeline.id).order_by(TimelineTrack.track_order)))
            clips_by_track = {track.id: list(self.session.scalars(select(TimelineClip).where(TimelineClip.track_id == track.id).order_by(TimelineClip.clip_order))) for track in tracks}
            flat = [(track, clip) for track in tracks for clip in clips_by_track[track.id] if not track.muted]
            video_clips = [(track, clip) for track, clip in flat if track.track_type == "video"]
            if not video_clips:
                raise RuntimeError("Timeline has no active video scene clips.")
            settings_data = export.settings
            duration_ms = max(clip.start_ms + clip.duration_ms for clip in (item for rows in clips_by_track.values() for item in rows))
            width, height, fps = int(settings_data["width"]), int(settings_data["height"]), int(settings_data["fps"])
            duration_seconds = duration_ms / 1000
            root = self.configuration.projects_directory.resolve()
            job_dir = (root / export.project_id / "renders" / "exports" / export.id / f"attempt-{claimed.attempt_count}-{uuid.uuid4().hex[:8]}").resolve()
            if not job_dir.is_relative_to(root):
                raise RuntimeError("Video export working directory escaped configured project storage.")
            job_dir.mkdir(parents=True, exist_ok=False)
            output_path = job_dir / "final.mp4"
            progress_path = job_dir / "ffmpeg-progress.txt"
            stderr_path = job_dir / "ffmpeg.stderr.log"
            srt_path = job_dir / "subtitles.srt"
            subtitles, subtitle_count = self._srt_for_timeline(tracks, clips_by_track, export.project_id)
            srt_path.write_text(subtitles, encoding="utf-8")
            ffmpeg, ffprobe = self._executables()
            encoder = job.input_data["ffmpeg_encoder"]
            self.session.commit()
            self.queue.heartbeat(job.id, worker, lease, 2, "Rendering each scene clip to a validated intermediate MP4.")
            export.status, export.progress = "running", 2
            self.session.commit()
            deadline = time.monotonic() + job.timeout_seconds
            scenes_dir = job_dir / "scenes"
            scenes_dir.mkdir()
            rendered_scenes: list[dict[str, Any]] = []
            sources: dict[str, tuple[Path, AssetVersion, AudioTake | None]] = {}
            for index, (track, clip) in enumerate(video_clips):
                source_path, source_version, take = self._source_path(self.session, clip, track, export.project_id, self.storage)
                if not hashlib_check(source_path, source_version.sha256):
                    raise RuntimeError(f"Scene clip {clip.title} failed SHA-256 integrity validation.")
                sources[clip.id] = (source_path, source_version, take)
                scene_path = scenes_dir / f"scene-{index + 1:03d}.mp4"
                scene_stderr = job_dir / f"scene-{index + 1:03d}.stderr.log"
                scene_progress = job_dir / f"scene-{index + 1:03d}.progress.txt"
                scene_duration = clip.duration_ms / 1000
                video_filter = (f"trim=start={clip.source_in_ms / 1000:.3f}:duration={scene_duration:.3f},setpts=PTS-STARTPTS,fps={fps},"
                    f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,format=yuv420p")
                scene_argv = [ffmpeg, "-nostdin", "-hide_banner", "-y", "-loglevel", "warning", "-stats_period", "0.5",
                    "-progress", str(scene_progress), "-i", str(source_path), "-vf", video_filter, "-an", "-t", f"{scene_duration:.3f}",
                    "-r", str(fps), "-c:v", encoder]
                scene_argv.extend(_h264_arguments(encoder, settings_data))
                scene_argv.extend(["-pix_fmt", "yuv420p", "-movflags", "+faststart", "-f", "mp4", str(scene_path)])
                phase_start = 3 + int(39 * index / len(video_clips))
                phase_end = 3 + int(39 * (index + 1) / len(video_clips))
                self._run_ffmpeg_progress(scene_argv, job=job, worker=worker, lease=lease, export=export,
                    progress_path=scene_progress, stderr_path=scene_stderr, job_dir=job_dir, deadline=deadline,
                    phase_start=phase_start, phase_span=max(1, phase_end - phase_start), duration_ms=clip.duration_ms)
                scene_metadata = probe_scene(ffprobe, scene_path, settings_data, clip.duration_ms)
                rendered_scenes.append({"clip_id": clip.id, "path": scene_path, "duration_ms": scene_metadata["duration_ms"],
                    "size_bytes": scene_path.stat().st_size, "validated": True})
                self.queue.heartbeat(job.id, worker, lease, min(44, phase_end), f"Scene {index + 1} of {len(video_clips)} rendered and validated.")
                export.progress = min(44, phase_end)
                self.session.commit()

            audio_sources = [(track, clip) for track, clip in flat if track.track_type in {"dialogue", "narration", "music", "sound_effects"}]
            input_map: dict[str, int] = {}
            argv = [ffmpeg, "-nostdin", "-hide_banner", "-y", "-loglevel", "warning", "-stats_period", "0.5", "-progress", str(progress_path)]
            for scene in rendered_scenes:
                argv.extend(["-i", str(scene["path"])])
            for track, clip in audio_sources:
                path, version, take = self._source_path(self.session, clip, track, export.project_id, self.storage)
                if not hashlib_check(path, version.sha256):
                    raise RuntimeError(f"Audio clip {clip.title} failed SHA-256 integrity validation.")
                sources[clip.id] = (path, version, take)
                input_map[clip.id] = len(rendered_scenes) + len(input_map)
                argv.extend(["-i", str(path)])
            if not audio_sources:
                input_map["_silence"] = len(rendered_scenes)
                argv.extend(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"])
            graph = []
            graph.append(f"color=c=black:s={width}x{height}:r={fps}:d={duration_seconds:.3f}[base0]")
            current = "base0"
            for index, (track, clip) in enumerate(video_clips):
                input_index = index
                label = f"scene{index}"
                clip_duration, start = clip.duration_ms / 1000, clip.start_ms / 1000
                graph.append(f"[{input_index}:v:0]trim=start=0:duration={clip_duration:.3f},setpts=PTS-STARTPTS,setpts=PTS+{start:.3f}/TB[{label}]")
                next_label = f"base{index + 1}"
                graph.append(f"[{current}][{label}]overlay=eof_action=pass:shortest=0:repeatlast=0:enable='between(t,{start:.3f},{start + clip_duration:.3f})'[{next_label}]")
                current = next_label
            graph.append(f"[{current}]trim=duration={duration_seconds:.3f},setpts=PTS-STARTPTS[vout]")
            audio_labels = []
            for index, (track, clip) in enumerate(audio_sources):
                input_index = input_map[clip.id]
                trim_start, clip_duration, start = clip.source_in_ms / 1000, clip.duration_ms / 1000, clip.start_ms / 1000
                gain = 0 if track.muted else max(0.0, min(1.0, track.volume * clip.volume))
                label = f"a{index}"
                graph.append(f"[{input_index}:a:0]atrim=start={trim_start:.3f}:duration={clip_duration:.3f},asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,volume={gain:.4f},adelay=delays={clip.start_ms}:all=1,apad=whole_dur={duration_seconds:.3f},atrim=duration={duration_seconds:.3f}[{label}]")
                audio_labels.append(f"[{label}]")
            if audio_sources:
                graph.append(f"{' '.join(audio_labels)}amix=inputs={len(audio_labels)}:duration=longest:dropout_transition=0,alimiter=limit=0.95,atrim=duration={duration_seconds:.3f},asetpts=PTS-STARTPTS[aout]")
            else:
                silence_index = input_map["_silence"]
                graph.append(f"[{silence_index}:a:0]atrim=duration={duration_seconds:.3f},asetpts=PTS-STARTPTS[aout]")
            argv.extend(["-filter_complex", ";".join(graph), "-map", "[vout]", "-map", "[aout]", "-t", f"{duration_seconds:.3f}", "-r", str(fps), "-c:v", encoder])
            argv.extend(_h264_arguments(encoder, settings_data))
            argv.extend(["-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-ar", "48000", "-movflags", "+faststart", "-f", "mp4", str(output_path)])
            self.session.commit()
            self.queue.heartbeat(job.id, worker, lease, 45, "Combining validated scene videos and synchronizing the audio mix.")
            export.progress = 45
            self.session.commit()
            self._run_ffmpeg_progress(argv, job=job, worker=worker, lease=lease, export=export,
                progress_path=progress_path, stderr_path=stderr_path, job_dir=job_dir, deadline=deadline,
                phase_start=45, phase_span=49, duration_ms=duration_ms)
            return_code = 0
            with _process_lock:
                _processes.pop(job.id, None)
            if return_code != 0:
                tail = _tail(stderr_path)
                raise RuntimeError(f"FFmpeg exited with code {return_code}: {tail[-4000:]}")
            self.session.commit()
            self.queue.heartbeat(job.id, worker, lease, 96, "Checking final MP4 streams, duration, resolution, and codecs with FFprobe.")
            media_metadata = probe_export(ffprobe, output_path, settings_data, duration_ms)
            metadata = {"schema_version": 1, "export_id": export.id, "timeline_id": timeline.id,
                "timeline_revision": timeline.revision, "settings": settings_data, "container": "mp4",
                "video_codec": media_metadata["video_codec"], "ffmpeg_h264_encoder": encoder,
                "quality_crf": settings_data["quality_crf"], "video_bitrate_kbps": settings_data["video_bitrate_kbps"],
                "audio_codec": media_metadata["audio_codec"], "resolution": [width, height], "fps": fps, "duration_ms": media_metadata["duration_ms"],
                "size_bytes": output_path.stat().st_size, "subtitle_format": "srt", "subtitle_cue_count": subtitle_count,
                "source_asset_versions": [version.id for _, version, _ in sources.values()],
                "audio_alignment": [{"clip_id": clip.id, "track_type": track.track_type, "start_ms": clip.start_ms,
                    "source_in_ms": clip.source_in_ms, "duration_ms": clip.duration_ms,
                    "gain": round(track.volume * clip.volume, 4)} for track, clip in audio_sources],
                "scene_renders": [{"clip_id": item["clip_id"], "duration_ms": item["duration_ms"], "size_bytes": item["size_bytes"], "validated": item["validated"]} for item in rendered_scenes],
                "ffmpeg_version": _version(ffmpeg), "ffprobe_version": _version(ffprobe),
                "rendered_at": now_utc().isoformat()}
            metadata_path = job_dir / "export-metadata.json"
            metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
            self.session.commit()
            video_asset = self.storage.import_asset(export.project_id, f"storyforge-export-{export.id[:8]}.mp4", "video/mp4", output_path)
            subtitle_asset = self.storage.import_asset(export.project_id, f"storyforge-export-{export.id[:8]}.srt", "text/plain", srt_path)
            metadata_asset = self.storage.import_asset(export.project_id, f"storyforge-export-{export.id[:8]}-metadata.json", "application/json", metadata_path)
            video_version = self.session.scalar(select(AssetVersion).where(AssetVersion.asset_id == video_asset.id, AssetVersion.version_number == video_asset.current_version))
            subtitle_version = self.session.scalar(select(AssetVersion).where(AssetVersion.asset_id == subtitle_asset.id, AssetVersion.version_number == subtitle_asset.current_version))
            metadata_version = self.session.scalar(select(AssetVersion).where(AssetVersion.asset_id == metadata_asset.id, AssetVersion.version_number == metadata_asset.current_version))
            if not all((video_version, subtitle_version, metadata_version)):
                raise RuntimeError("Export files were written without complete asset metadata.")
            export.output_asset_id, export.output_asset_version_id = video_asset.id, video_version.id
            export.subtitle_asset_id, export.subtitle_asset_version_id = subtitle_asset.id, subtitle_version.id
            export.metadata_asset_id, export.metadata_asset_version_id = metadata_asset.id, metadata_version.id
            export.metadata_json = metadata
            export.status, export.progress, export.error_message = "completed", 100, None
            self.session.commit()
            artifacts = [{"asset_version_id": video_version.id, "artifact_type": "final_video_export"},
                {"asset_version_id": subtitle_version.id, "artifact_type": "export_subtitles"}]
            result = {"export_id": export.id, "video_asset_id": video_asset.id, "video_asset_version_id": video_version.id,
                "subtitle_asset_id": subtitle_asset.id, "subtitle_asset_version_id": subtitle_version.id,
                "metadata_asset_id": metadata_asset.id, "metadata_asset_version_id": metadata_version.id, "metadata": metadata}
            return self.queue.complete(job.id, worker, lease, {"result": result, "artifacts": artifacts})
        except Exception as exc:
            self.session.rollback()
            if process and process.poll() is None:
                process.kill()
                process.wait(timeout=10)
            with _process_lock:
                _processes.pop(job.id, None)
            state = self.session.get(Job, job.id)
            export = self._export(export_id)
            if state and state.status == "cancelled":
                export.status, export.error_message = "cancelled", "Video export was cancelled."
                self.session.commit()
                return {"id": export.id, "job_id": job.id, "status": "cancelled"}
            message = str(exc)[:4000] or type(exc).__name__
            export.status, export.error_message = "failed", message
            self.session.commit()
            try:
                return self.queue.fail(job.id, worker, lease, message, {"exception_type": type(exc).__name__,
                    "working_directory": str(job_dir) if 'job_dir' in locals() else None,
                    "ffmpeg_stderr_tail": _tail(stderr_path) if stderr_path and stderr_path.exists() else None})
            except HTTPException:
                return self.queue.get(job.id)


def hashlib_check(path: Path, expected: str) -> bool:
    import hashlib
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest() == expected


def _tail(path: Path, limit: int = 12000) -> str:
    if not path or not path.is_file():
        return ""
    with path.open("rb") as stream:
        stream.seek(max(0, path.stat().st_size - limit))
        return stream.read(limit).decode("utf-8", errors="replace")


def _h264_arguments(encoder: str, settings_data: dict) -> list[str]:
    bitrate = int(settings_data["video_bitrate_kbps"])
    crf = int(settings_data["quality_crf"])
    if encoder == "libx264":
        return ["-preset", "veryfast", "-crf", str(crf), "-maxrate", f"{bitrate}k", "-bufsize", f"{bitrate * 2}k"]
    if encoder == "h264_mf":
        quality = round((35 - crf) * 100 / 17)
        return ["-rate_control", "pc_vbr", "-quality", str(quality), "-b:v", f"{bitrate}k"]
    if encoder == "h264_amf":
        return ["-rc", "hqvbr", "-qvbr_quality_level", str(crf), "-b:v", f"{bitrate}k"]
    raise RuntimeError(f"Unsupported H.264 encoder selected by export job: {encoder}")


def _version(executable: str) -> str:
    try:
        result = subprocess.run([executable, "-version"], capture_output=True, text=True, timeout=10, check=False, shell=False)
        return (result.stdout or result.stderr).splitlines()[0][:200]
    except (OSError, subprocess.SubprocessError):
        return "unavailable"


def probe_scene(ffprobe: str, path: Path, settings_data: dict, expected_duration_ms: int) -> dict:
    if not path.is_file() or path.stat().st_size <= 0:
        raise RuntimeError("FFmpeg did not produce a scene video file.")
    result = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=format_name,duration:stream=codec_type,codec_name,width,height,avg_frame_rate", "-of", "json", str(path)],
        capture_output=True, text=True, timeout=60, check=False, shell=False)
    if result.returncode != 0:
        raise RuntimeError(f"FFprobe rejected a scene MP4: {(result.stderr or '').strip()[:1000]}")
    try:
        payload = json.loads(result.stdout)
        video = next(row for row in payload["streams"] if row.get("codec_type") == "video")
        duration_ms = round(float(payload["format"]["duration"]) * 1000)
        rate = Fraction(video.get("avg_frame_rate", "0/1"))
    except (json.JSONDecodeError, KeyError, StopIteration, TypeError, ValueError, ZeroDivisionError) as exc:
        raise RuntimeError("FFprobe did not find a valid scene video stream.") from exc
    expected = (int(settings_data["width"]), int(settings_data["height"]))
    actual = (video.get("width"), video.get("height"))
    if "mp4" not in payload.get("format", {}).get("format_name", "").split(",") or video.get("codec_name") != "h264" or actual != expected:
        raise RuntimeError("FFprobe found an invalid scene container, codec, or resolution.")
    if rate != int(settings_data["fps"]):
        raise RuntimeError("FFprobe found a scene frame rate that does not match the export settings.")
    tolerance = max(100, round(2000 / int(settings_data["fps"])))
    if abs(duration_ms - expected_duration_ms) > tolerance:
        raise RuntimeError(f"Scene duration {duration_ms} ms differs from its timeline clip duration {expected_duration_ms} ms.")
    return {"duration_ms": duration_ms, "resolution": list(expected), "fps": float(rate), "codec": video["codec_name"]}


def probe_export(ffprobe: str, path: Path, settings_data: dict, expected_duration_ms: int) -> dict:
    result = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=format_name,duration:stream=codec_type,codec_name,width,height,avg_frame_rate,channels,sample_rate", "-of", "json", str(path)],
        capture_output=True, text=True, timeout=60, check=False, shell=False)
    if result.returncode != 0:
        raise RuntimeError(f"FFprobe rejected the final MP4: {(result.stderr or '').strip()[:1000]}")
    try:
        payload = json.loads(result.stdout)
        video = next(row for row in payload["streams"] if row.get("codec_type") == "video")
        audio = next(row for row in payload["streams"] if row.get("codec_type") == "audio")
        actual_ms = round(float(payload["format"]["duration"]) * 1000)
    except (json.JSONDecodeError, KeyError, StopIteration, TypeError, ValueError) as exc:
        raise RuntimeError("FFprobe did not find a valid MP4 video and audio stream.") from exc
    width, height, fps = int(settings_data["width"]), int(settings_data["height"]), int(settings_data["fps"])
    if "mp4" not in payload.get("format", {}).get("format_name", "").split(","):
        raise RuntimeError("FFprobe did not validate the MP4 container.")
    if video.get("codec_name") != "h264" or (video.get("width"), video.get("height")) != (width, height):
        raise RuntimeError("FFprobe found the wrong video codec or export dimensions.")
    if audio.get("codec_name") != "aac" or int(audio.get("channels", 0)) != 2:
        raise RuntimeError("FFprobe found the wrong audio codec or channel count.")
    rate = Fraction(video.get("avg_frame_rate", "0/1"))
    if rate != fps:
        raise RuntimeError(f"FFprobe found {float(rate):g} fps; expected {fps} fps.")
    tolerance = max(100, round(2000 / fps))
    if abs(actual_ms - expected_duration_ms) > tolerance:
        raise RuntimeError(f"FFprobe duration {actual_ms} ms differs from timeline duration {expected_duration_ms} ms by more than {tolerance} ms.")
    return {"video_codec": video["codec_name"], "audio_codec": audio["codec_name"], "duration_ms": actual_ms,
        "resolution": [width, height], "fps": float(rate), "audio_channels": int(audio["channels"])}
