from __future__ import annotations

import json
import re
import shutil
import subprocess
import wave
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .models import Asset, AssetVersion, AudioTake, Episode, Project, Timeline, TimelineClip, TimelineTrack, now_utc
from .settings import Settings, settings
from .storage import AssetStorageService
from .timeline_schemas import (
    ClipOrderRequest, TimelineClipCreate, TimelineClipUpdate, TimelineCreate, TimelineTrackCreate,
    TimelineTrackUpdate, TimelineUpdate, TrackOrderRequest,
)

TRACK_TYPES = {"video", "dialogue", "narration", "music", "sound_effects", "subtitles"}
TRACK_DEFAULTS = (("video", "Video 1"), ("dialogue", "Dialogue 1"), ("narration", "Narration 1"),
    ("music", "Music"), ("sound_effects", "Sound effects"), ("subtitles", "Subtitles"))
MAX_DURATION_MS = 86_400_000


class MediaProbe:
    """Read duration metadata without decoding or buffering the full media file."""

    _timestamp = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})")

    @classmethod
    def _subtitle_duration(cls, path: Path) -> int:
        try:
            if path.stat().st_size > 8 * 1024 * 1024:
                raise HTTPException(status_code=413, detail="Subtitle file exceeds the 8 MiB timeline parsing limit.")
            content = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            raise HTTPException(status_code=422, detail="Subtitle file is not readable UTF-8 text.") from exc
        if len(content) > 8 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Subtitle file exceeds the 8 MiB timeline parsing limit.")
        matches = list(cls._timestamp.finditer(content))
        if not matches:
            raise HTTPException(status_code=422, detail="Subtitle file contains no recognizable cue timestamps.")
        ends = []
        for match in matches:
            hours, minutes, seconds, fraction = (int(item) for item in match.groups())
            scale = 10 ** len(match.group(4))
            ends.append(((hours * 3600 + minutes * 60 + seconds) * 1000) + round(fraction * 1000 / scale))
        result = max(ends)
        if result < 1 or result > MAX_DURATION_MS:
            raise HTTPException(status_code=422, detail="Subtitle duration must be between 1 millisecond and 24 hours.")
        return result

    @staticmethod
    def duration_ms(path: Path, asset_type: str, extension: str) -> int:
        if asset_type == "subtitle":
            return MediaProbe._subtitle_duration(path)
        if extension == ".wav":
            try:
                with wave.open(str(path), "rb") as source:
                    if source.getframerate() <= 0:
                        raise ValueError("WAV sample rate is invalid.")
                    duration = round(source.getnframes() * 1000 / source.getframerate())
            except (wave.Error, OSError, EOFError, ValueError) as exc:
                raise HTTPException(status_code=422, detail=f"WAV duration could not be read: {exc}") from exc
        else:
            ffprobe = shutil.which("ffprobe")
            if ffprobe is None:
                raise HTTPException(status_code=503, detail="FFprobe is required to read exact duration metadata for this media format; install or add FFmpeg tools to PATH.")
            try:
                result = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                    capture_output=True, text=True, timeout=20, check=False, shell=False)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise HTTPException(status_code=422, detail=f"FFprobe could not inspect the selected media: {exc}") from exc
            if result.returncode != 0:
                raise HTTPException(status_code=422, detail=f"FFprobe rejected this media file: {(result.stderr or '').strip()[:800]}")
            try:
                raw_duration = json.loads(result.stdout)["format"]["duration"]
                duration = int((Decimal(str(raw_duration)) * 1000).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            except (KeyError, TypeError, ValueError, InvalidOperation, json.JSONDecodeError) as exc:
                raise HTTPException(status_code=422, detail="FFprobe did not return a valid media duration.") from exc
        if duration < 1 or duration > MAX_DURATION_MS:
            raise HTTPException(status_code=422, detail="Media duration must be between 1 millisecond and 24 hours.")
        return duration


class TimelineService:
    def __init__(self, session: Session, configuration: Settings = settings):
        self.session = session
        self.configuration = configuration
        self.storage = AssetStorageService(session, configuration)

    def _timeline(self, timeline_id: str) -> Timeline:
        row = self.session.get(Timeline, timeline_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Timeline not found.")
        return row

    def _track(self, track_id: str) -> TimelineTrack:
        row = self.session.get(TimelineTrack, track_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Timeline track not found.")
        return row

    def _clip(self, clip_id: str) -> TimelineClip:
        row = self.session.get(TimelineClip, clip_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Timeline clip not found.")
        return row

    @staticmethod
    def _expect(timeline: Timeline, expected_revision: int | None) -> None:
        if expected_revision is not None and timeline.revision != expected_revision:
            raise HTTPException(status_code=409, detail=f"Timeline changed; reload revision {timeline.revision} before saving.")

    def _touch(self, timeline: Timeline) -> None:
        timeline.revision += 1
        timeline.updated_at = now_utc()

    def _source(self, project_id: str, track_type: str, data: TimelineClipCreate | None = None,
                asset_version_id: str | None = None, audio_take_id: str | None = None) -> tuple[Asset, AssetVersion, AudioTake | None, Path, int]:
        if audio_take_id:
            take = self.session.get(AudioTake, audio_take_id)
            if take is None or take.project_id != project_id:
                raise HTTPException(status_code=422, detail="Generated audio must belong to the selected timeline project.")
            if track_type not in {"dialogue", "narration"} or take.kind != track_type:
                raise HTTPException(status_code=422, detail=f"A {take.kind} audio take can only be used on its matching track type.")
            version = self.session.get(AssetVersion, take.asset_version_id)
            asset = self.session.get(Asset, version.asset_id) if version else None
            if not asset or asset.project_id != project_id:
                raise HTTPException(status_code=409, detail="The generated audio take no longer has a valid project asset.")
            path = self.storage.safe_asset_path(asset, version.relative_path)
            duration = take.duration_ms
        else:
            version = self.session.get(AssetVersion, asset_version_id or "")
            asset = self.session.get(Asset, version.asset_id) if version else None
            take = None
            if not asset or asset.project_id != project_id:
                raise HTTPException(status_code=422, detail="Timeline media must be a registered asset version in this project.")
            expected_asset_type = {"video": "video", "dialogue": "audio", "narration": "audio", "music": "audio", "sound_effects": "audio", "subtitles": "subtitle"}[track_type]
            if asset.asset_type != expected_asset_type or track_type in {"dialogue", "narration"}:
                raise HTTPException(status_code=422, detail=f"The {track_type.replace('_', ' ')} track requires {expected_asset_type} media with a matching generated take where applicable.")
            path = self.storage.safe_asset_path(asset, version.relative_path)
            duration = MediaProbe.duration_ms(path, asset.asset_type, Path(version.original_filename).suffix.lower())
        if not path.is_file():
            raise HTTPException(status_code=409, detail="The selected media file is missing from local storage.")
        if path.stat().st_size != version.size_bytes:
            raise HTTPException(status_code=409, detail="The selected media changed since it was registered; verify or import a new asset version.")
        return asset, version, take, path, duration

    def _clip_read(self, clip: TimelineClip) -> dict:
        version = self.session.get(AssetVersion, clip.asset_version_id) if clip.asset_version_id else None
        take = self.session.get(AudioTake, clip.audio_take_id) if clip.audio_take_id else None
        if take:
            version = self.session.get(AssetVersion, take.asset_version_id)
        asset = self.session.get(Asset, version.asset_id) if version else None
        if asset is None or version is None:
            raise HTTPException(status_code=409, detail="Timeline clip media metadata is no longer available.")
        try:
            path = self.storage.safe_asset_path(asset, version.relative_path)
            if not path.is_file():
                status = "missing"
            elif path.stat().st_size != version.size_bytes:
                status = "changed"
            else:
                status = "available"
        except HTTPException:
            status = "missing"
            path = None
        return {"id": clip.id, "track_id": clip.track_id, "clip_order": clip.clip_order, "title": clip.title,
            "asset_id": asset.id, "asset_version_id": version.id, "audio_take_id": clip.audio_take_id,
            "source_duration_ms": clip.source_duration_ms, "source_in_ms": clip.source_in_ms,
            "start_ms": clip.start_ms, "duration_ms": clip.duration_ms, "end_ms": clip.start_ms + clip.duration_ms,
            "volume": clip.volume, "media_status": status,
            "media_url": f"/api/v1/timeline-media/{version.id}", "mime_type": version.mime_type}

    def _read(self, timeline: Timeline) -> dict:
        tracks = []
        timeline_duration = 0
        for track in self.session.scalars(select(TimelineTrack).where(TimelineTrack.timeline_id == timeline.id).order_by(TimelineTrack.track_order, TimelineTrack.id)):
            clips = [self._clip_read(clip) for clip in self.session.scalars(select(TimelineClip).where(TimelineClip.track_id == track.id).order_by(TimelineClip.clip_order, TimelineClip.start_ms, TimelineClip.id))]
            if clips:
                timeline_duration = max(timeline_duration, max(clip["end_ms"] for clip in clips))
            tracks.append({"id": track.id, "timeline_id": track.timeline_id, "track_order": track.track_order,
                "track_type": track.track_type, "name": track.name, "volume": track.volume, "muted": track.muted, "clips": clips})
        return {"id": timeline.id, "project_id": timeline.project_id, "episode_id": timeline.episode_id,
            "name": timeline.name, "revision": timeline.revision, "duration_ms": timeline_duration,
            "created_at": timeline.created_at, "updated_at": timeline.updated_at, "tracks": tracks}

    def list_timelines(self, project_id: str) -> list[dict]:
        if self.session.get(Project, project_id) is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        return [self._read(row) for row in self.session.scalars(select(Timeline).where(Timeline.project_id == project_id).order_by(Timeline.updated_at.desc()))]

    def get_timeline(self, timeline_id: str) -> dict:
        return self._read(self._timeline(timeline_id))

    def create_timeline(self, project_id: str, data: TimelineCreate) -> dict:
        project = self.session.get(Project, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        if data.episode_id:
            episode = self.session.get(Episode, data.episode_id)
            if episode is None or episode.project_id != project_id:
                raise HTTPException(status_code=422, detail="Episode must belong to the selected project.")
        self.session.commit()
        timeline = Timeline(project_id=project_id, episode_id=data.episode_id, name=data.name)
        self.session.add(timeline)
        self.session.flush()
        self.session.add_all([TimelineTrack(timeline_id=timeline.id, track_order=index, track_type=kind, name=name)
            for index, (kind, name) in enumerate(TRACK_DEFAULTS)])
        self.session.commit()
        return self._read(timeline)

    def update_timeline(self, timeline_id: str, data: TimelineUpdate) -> dict:
        timeline = self._timeline(timeline_id)
        self._expect(timeline, data.expected_revision)
        values = data.model_dump(exclude_unset=True, exclude={"expected_revision"})
        if "episode_id" in values and values["episode_id"]:
            episode = self.session.get(Episode, values["episode_id"])
            if episode is None or episode.project_id != timeline.project_id:
                raise HTTPException(status_code=422, detail="Episode must belong to this timeline project.")
        if "name" in values:
            values["name"] = values["name"].strip()
            if not values["name"]:
                raise HTTPException(status_code=422, detail="Timeline name cannot be blank.")
        for key, value in values.items():
            setattr(timeline, key, value)
        self._touch(timeline)
        self.session.commit()
        return self._read(timeline)

    def add_track(self, timeline_id: str, data: TimelineTrackCreate) -> dict:
        timeline = self._timeline(timeline_id)
        self._expect(timeline, data.expected_revision)
        if not data.name.strip():
            raise HTTPException(status_code=422, detail="Track name cannot be blank.")
        order = self.session.scalar(select(func.max(TimelineTrack.track_order)).where(TimelineTrack.timeline_id == timeline.id))
        track = TimelineTrack(timeline_id=timeline.id, track_order=(order if order is not None else -1) + 1,
            track_type=data.track_type, name=data.name.strip(), volume=data.volume, muted=data.muted)
        self.session.add(track)
        self._touch(timeline)
        self.session.commit()
        return self._read(timeline)

    def update_track(self, track_id: str, data: TimelineTrackUpdate) -> dict:
        track = self._track(track_id)
        timeline = self._timeline(track.timeline_id)
        self._expect(timeline, data.expected_revision)
        values = data.model_dump(exclude_unset=True, exclude={"expected_revision"})
        if "name" in values:
            values["name"] = values["name"].strip()
            if not values["name"]:
                raise HTTPException(status_code=422, detail="Track name cannot be blank.")
        for key, value in values.items():
            setattr(track, key, value)
        self._touch(timeline)
        self.session.commit()
        return self._read(timeline)

    def delete_track(self, track_id: str, expected_revision: int | None = None) -> dict:
        track = self._track(track_id)
        timeline = self._timeline(track.timeline_id)
        self._expect(timeline, expected_revision)
        self.session.delete(track)
        self.session.flush()
        others = list(self.session.scalars(select(TimelineTrack).where(TimelineTrack.timeline_id == timeline.id).order_by(TimelineTrack.track_order)))
        self.session.execute(update(TimelineTrack).where(TimelineTrack.timeline_id == timeline.id).values(track_order=TimelineTrack.track_order + 1000))
        for index, item in enumerate(others):
            item.track_order = index
        self._touch(timeline)
        self.session.commit()
        return self._read(timeline)

    def reorder_tracks(self, timeline_id: str, data: TrackOrderRequest) -> dict:
        timeline = self._timeline(timeline_id)
        self._expect(timeline, data.expected_revision)
        rows = list(self.session.scalars(select(TimelineTrack).where(TimelineTrack.timeline_id == timeline.id)))
        if len(rows) != len(data.track_ids) or set(data.track_ids) != {row.id for row in rows}:
            raise HTTPException(status_code=422, detail="Track order must contain each timeline track exactly once.")
        self.session.execute(update(TimelineTrack).where(TimelineTrack.timeline_id == timeline.id).values(track_order=TimelineTrack.track_order + 1000))
        by_id = {row.id: row for row in rows}
        for index, track_id in enumerate(data.track_ids):
            by_id[track_id].track_order = index
        self._touch(timeline)
        self.session.commit()
        return self._read(timeline)

    def add_clip(self, track_id: str, data: TimelineClipCreate) -> dict:
        track = self._track(track_id)
        timeline = self._timeline(track.timeline_id)
        self._expect(timeline, data.expected_revision)
        asset, version, take, _path, source_duration = self._source(timeline.project_id, track.track_type,
            asset_version_id=data.asset_version_id, audio_take_id=data.audio_take_id)
        duration = data.duration_ms if data.duration_ms is not None else source_duration - data.source_in_ms
        if data.source_in_ms >= source_duration or duration <= 0 or data.source_in_ms + duration > source_duration:
            raise HTTPException(status_code=422, detail=f"Clip trim must fit inside the {source_duration} ms source duration.")
        if data.start_ms + duration > MAX_DURATION_MS:
            raise HTTPException(status_code=422, detail="Timeline clip end cannot exceed 24 hours.")
        order = self.session.scalar(select(func.max(TimelineClip.clip_order)).where(TimelineClip.track_id == track.id))
        title = data.title.strip() if data.title else Path(version.original_filename).stem
        if not title:
            raise HTTPException(status_code=422, detail="Clip title cannot be blank.")
        clip = TimelineClip(track_id=track.id, clip_order=(order if order is not None else -1) + 1, title=title,
            asset_version_id=None if take else version.id, audio_take_id=take.id if take else None,
            source_duration_ms=source_duration, source_in_ms=data.source_in_ms, start_ms=data.start_ms,
            duration_ms=duration, volume=data.volume)
        self.session.add(clip)
        self._touch(timeline)
        self.session.commit()
        return self._read(timeline)

    def update_clip(self, clip_id: str, data: TimelineClipUpdate) -> dict:
        clip = self._clip(clip_id)
        old_track = self._track(clip.track_id)
        timeline = self._timeline(old_track.timeline_id)
        self._expect(timeline, data.expected_revision)
        target_track = self._track(data.track_id) if data.track_id else old_track
        if target_track.timeline_id != timeline.id:
            raise HTTPException(status_code=422, detail="A clip can only move between tracks in the same timeline.")
        if target_track.id != old_track.id:
            source = self._source(timeline.project_id, target_track.track_type, asset_version_id=clip.asset_version_id, audio_take_id=clip.audio_take_id)
            if source[4] != clip.source_duration_ms:
                raise HTTPException(status_code=409, detail="Source duration changed; remove and re-add this clip to refresh its timing.")
            order = self.session.scalar(select(func.max(TimelineClip.clip_order)).where(TimelineClip.track_id == target_track.id))
            clip.clip_order = (order if order is not None else -1) + 1
            clip.track_id = target_track.id
        values = data.model_dump(exclude_unset=True, exclude={"expected_revision", "track_id", "clip_order"})
        for key, value in values.items():
            if key == "title" and value is not None:
                value = value.strip()
                if not value:
                    raise HTTPException(status_code=422, detail="Clip title cannot be blank.")
            setattr(clip, key, value)
        if clip.source_in_ms + clip.duration_ms > clip.source_duration_ms:
            raise HTTPException(status_code=422, detail=f"Clip trim exceeds the {clip.source_duration_ms} ms source duration.")
        if clip.start_ms + clip.duration_ms > MAX_DURATION_MS:
            raise HTTPException(status_code=422, detail="Timeline clip end cannot exceed 24 hours.")
        if data.clip_order is not None:
            siblings = list(self.session.scalars(select(TimelineClip).where(TimelineClip.track_id == target_track.id).order_by(TimelineClip.clip_order)))
            siblings = [row for row in siblings if row.id != clip.id]
            siblings.insert(min(data.clip_order, len(siblings)), clip)
            self.session.execute(update(TimelineClip).where(TimelineClip.track_id == target_track.id).values(clip_order=TimelineClip.clip_order + 1000))
            for index, item in enumerate(siblings):
                item.clip_order = index
        self._touch(timeline)
        self.session.commit()
        return self._read(timeline)

    def delete_clip(self, clip_id: str, expected_revision: int | None = None) -> dict:
        clip = self._clip(clip_id)
        timeline = self._timeline(self._track(clip.track_id).timeline_id)
        self._expect(timeline, expected_revision)
        track_id = clip.track_id
        self.session.delete(clip)
        self.session.flush()
        siblings = list(self.session.scalars(select(TimelineClip).where(TimelineClip.track_id == track_id).order_by(TimelineClip.clip_order)))
        self.session.execute(update(TimelineClip).where(TimelineClip.track_id == track_id).values(clip_order=TimelineClip.clip_order + 1000))
        for index, item in enumerate(siblings):
            item.clip_order = index
        self._touch(timeline)
        self.session.commit()
        return self._read(timeline)

    def reorder_clips(self, track_id: str, data: ClipOrderRequest) -> dict:
        track = self._track(track_id)
        timeline = self._timeline(track.timeline_id)
        self._expect(timeline, data.expected_revision)
        rows = list(self.session.scalars(select(TimelineClip).where(TimelineClip.track_id == track.id)))
        if len(rows) != len(data.clip_ids) or set(data.clip_ids) != {row.id for row in rows}:
            raise HTTPException(status_code=422, detail="Clip order must contain each clip on the selected track exactly once.")
        self.session.execute(update(TimelineClip).where(TimelineClip.track_id == track.id).values(clip_order=TimelineClip.clip_order + 1000))
        by_id = {row.id: row for row in rows}
        for index, clip_id in enumerate(data.clip_ids):
            by_id[clip_id].clip_order = index
        self._touch(timeline)
        self.session.commit()
        return self._read(timeline)

