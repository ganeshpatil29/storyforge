from __future__ import annotations

import json
import re
import subprocess
import tempfile
import uuid
import wave
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from .jobs import JobQueueService
from .models import (Asset, AssetVersion, AudioTake, Character, Episode, Job, Project,
    VoiceProfile)
from .providers import PiperAdapter, provider_registry
from .schemas import JobCreate
from .settings import Settings, settings
from .storage import AssetStorageService
from .voice_schemas import (AudioGenerateRequest, AudioTakeRead, VoiceProfileCreate,
    VoiceProfileRead)


class VoiceStudioService:
    def __init__(self, session: Session, configuration: Settings = settings):
        self.session = session
        self.configuration = configuration
        self.queue = JobQueueService(session)

    @staticmethod
    def _validated_model_files(model_path: str, config_path: str) -> tuple[Path, Path]:
        try:
            model = Path(model_path).expanduser().resolve(strict=True)
            config = Path(config_path).expanduser().resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise HTTPException(status_code=422, detail="Piper model and JSON configuration files must already exist on this computer.") from exc
        if model.suffix.casefold() != ".onnx" or config.suffix.casefold() != ".json" or not model.is_file() or not config.is_file():
            raise HTTPException(status_code=422, detail="Piper profile requires an existing .onnx model and its .onnx.json configuration.")
        try:
            metadata = json.loads(config.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=422, detail="Piper model configuration is not valid readable JSON.") from exc
        language = metadata.get("language", {}).get("code") if isinstance(metadata, dict) else None
        if language not in {"hi_IN", "hi-IN"}:
            raise HTTPException(status_code=422, detail="The selected Piper model configuration does not identify a Hindi hi-IN voice.")
        return model, config

    def _profile_read(self, profile: VoiceProfile) -> VoiceProfileRead:
        try:
            self._validated_model_files(profile.model_path, profile.config_path)
            available = True
        except (OSError, HTTPException):
            available = False
        return VoiceProfileRead.model_validate({
            "id": profile.id, "project_id": profile.project_id, "name": profile.name,
            "provider_key": profile.provider_key, "language": profile.language,
            "model_path": profile.model_path, "config_path": profile.config_path,
            "license_label": profile.license_label, "model_card_path": profile.model_card_path,
            "license_reviewed": profile.license_reviewed, "available": available,
            "created_at": profile.created_at, "updated_at": profile.updated_at,
        })

    def list_profiles(self, project_id: str) -> list[VoiceProfileRead]:
        if self.session.get(Project, project_id) is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        profiles = self.session.scalars(select(VoiceProfile).where(VoiceProfile.project_id == project_id).order_by(VoiceProfile.name))
        return [self._profile_read(profile) for profile in profiles]

    def create_profile(self, project_id: str, data: VoiceProfileCreate) -> VoiceProfileRead:
        if self.session.get(Project, project_id) is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        model, config = self._validated_model_files(data.model_path, data.config_path)
        model_card = None
        if data.model_card_path:
            try:
                card = Path(data.model_card_path).expanduser().resolve(strict=True)
            except (OSError, RuntimeError) as exc:
                raise HTTPException(status_code=422, detail="Model card path must refer to an existing local file.") from exc
            if not card.is_file():
                raise HTTPException(status_code=422, detail="Model card path must refer to a local file.")
            model_card = str(card)
        profile = VoiceProfile(project_id=project_id, name=data.name, provider_key="piper", language="hi-IN",
            model_path=str(model), config_path=str(config), license_label=data.license_label,
            model_card_path=model_card, license_reviewed=data.license_reviewed)
        self.session.add(profile)
        try:
            self.session.commit()
        except Exception as exc:
            self.session.rollback()
            from sqlalchemy.exc import IntegrityError
            if isinstance(exc, IntegrityError):
                raise HTTPException(status_code=409, detail="A voice profile with this name already exists in the project.") from exc
            raise
        self.session.refresh(profile)
        return self._profile_read(profile)

    @staticmethod
    def _sentence_timings(text: str, duration_ms: int) -> dict:
        segments = [part.strip() for part in re.split(r"(?<=[.!?।॥])\s+|[\r\n]+", text) if part.strip()]
        if not segments:
            segments = [text.strip()]
        weights = [max(1, len(part.replace(" ", ""))) for part in segments]
        total_weight = sum(weights)
        cursor = 0
        rows = []
        cumulative = 0
        for index, (segment, weight) in enumerate(zip(segments, weights)):
            cumulative += weight
            end = duration_ms if index == len(segments) - 1 else round(duration_ms * cumulative / total_weight)
            rows.append({"text": segment, "start_ms": cursor, "end_ms": max(cursor, end), "timing_source": "estimated_by_text_length"})
            cursor = end
        return {"method": "sentence_duration_estimate", "accuracy": "estimated; not phoneme-aligned", "duration_ms": duration_ms, "segments": rows}

    @staticmethod
    def _srt_timestamp(milliseconds: int) -> str:
        hours, remaining = divmod(max(0, milliseconds), 3_600_000)
        minutes, remaining = divmod(remaining, 60_000)
        seconds, millis = divmod(remaining, 1_000)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"

    @classmethod
    def _subtitle_text(cls, timings: dict) -> str:
        cues = []
        for index, segment in enumerate(timings["segments"], start=1):
            cues.append(f"{index}\n{cls._srt_timestamp(segment['start_ms'])} --> {cls._srt_timestamp(segment['end_ms'])}\n{segment['text']}")
        return "\n\n".join(cues) + "\n"

    def _take_read(self, take: AudioTake) -> AudioTakeRead:
        version = self.session.get(AssetVersion, take.asset_version_id)
        subtitle_version = self.session.get(AssetVersion, take.subtitle_asset_version_id) if take.subtitle_asset_version_id else None
        if version is None:
            raise HTTPException(status_code=409, detail="Audio take references a missing asset version.")
        audio_url = f"/api/v1/assets/{version.asset_id}/versions/{version.version_number}/download"
        subtitle_url = None if subtitle_version is None else f"/api/v1/assets/{subtitle_version.asset_id}/versions/{subtitle_version.version_number}/download"
        return AudioTakeRead.model_validate({**{column.name: getattr(take, column.name) for column in AudioTake.__table__.columns},
            "audio_url": audio_url, "subtitle_url": subtitle_url})

    def list_takes(self, project_id: str, limit: int = 50) -> list[AudioTakeRead]:
        if self.session.get(Project, project_id) is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        rows = self.session.scalars(select(AudioTake).where(AudioTake.project_id == project_id).order_by(desc(AudioTake.created_at)).limit(max(1, min(limit, 100))))
        return [self._take_read(row) for row in rows]

    def generate(self, project_id: str, request: AudioGenerateRequest) -> tuple[Job, AudioTake | None]:
        project = self.session.get(Project, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        health = provider_registry.require_available(self.session, "piper")
        executable = PiperAdapter.discover(health.get("executable_path"))
        if executable is None:
            raise HTTPException(status_code=503, detail="Piper is no longer available at the detected executable path.")
        profile = self.session.get(VoiceProfile, request.voice_profile_id)
        if profile is None or profile.project_id != project_id:
            raise HTTPException(status_code=422, detail="Voice profile must belong to the selected project.")
        if not profile.license_reviewed:
            raise HTTPException(status_code=409, detail="Review and confirm the voice model's license before generating audio.")
        model_path, _config_path = self._validated_model_files(profile.model_path, profile.config_path)
        episode = self.session.get(Episode, request.episode_id) if request.episode_id else None
        if request.episode_id and (episode is None or episode.project_id != project_id):
            raise HTTPException(status_code=422, detail="Episode must belong to the selected project.")
        character = self.session.get(Character, request.character_id) if request.character_id else None
        if request.character_id and (character is None or character.project_id != project_id):
            raise HTTPException(status_code=422, detail="Character must belong to the selected project.")
        if request.kind == "dialogue" and character is None:
            raise HTTPException(status_code=422, detail="Dialogue audio must be assigned to a project character.")

        line_id = request.line_id or str(uuid.uuid4())
        previous = self.session.scalar(select(AudioTake).where(AudioTake.line_id == line_id).order_by(desc(AudioTake.version_number)).limit(1))
        if previous is not None and previous.project_id != project_id:
            raise HTTPException(status_code=422, detail="An audio line can only be regenerated within its original project.")
        if previous is not None and previous.kind != request.kind:
            raise HTTPException(status_code=409, detail="An audio line cannot change its kind when creating a new version.")
        version_number = previous.version_number + 1 if previous else 1
        self.session.commit()
        job_id = str(uuid.uuid4())
        job, created = self.queue.create(JobCreate(project_id=project_id, episode_id=request.episode_id,
            kind="audio_generation", provider_key="piper", input_data={"line_id": line_id, "version_number": version_number,
            "kind": request.kind, "voice_profile_id": profile.id, "character_id": request.character_id,
            "text": request.text, "test_category": request.test_category}, idempotency_key=f"audio:{job_id}",
            max_attempts=1, timeout_seconds=request.timeout_seconds, retry_delay_seconds=0))
        if not created:
            raise HTTPException(status_code=409, detail="Audio generation job unexpectedly matched an existing request.")
        worker_id = f"piper-audio:{job.id}"
        job = self.queue.claim_specific(job.id, worker_id)
        lease = job.lease_token
        if not lease:
            raise RuntimeError("Claimed audio job has no lease token.")
        self.queue.heartbeat(job.id, worker_id, lease, 5, "Preparing the installed Piper model for local synthesis.")
        temporary_root = self.configuration.temporary_directory
        temporary_root.mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.TemporaryDirectory(prefix="storyforge-audio-", dir=temporary_root) as raw_temp:
                temp_dir = Path(raw_temp)
                wav_path = temp_dir / "take.wav"
                command = [str(executable), "-m", str(model_path), "-f", str(wav_path), "--", request.text]
                try:
                    result = subprocess.run(command, capture_output=True, text=True, timeout=request.timeout_seconds,
                        check=False, shell=False, stdin=subprocess.DEVNULL, cwd=str(temp_dir))
                except subprocess.TimeoutExpired as exc:
                    raise TimeoutError(f"Piper synthesis exceeded the {request.timeout_seconds}-second timeout.") from exc
                stdout = (result.stdout or "")[-4000:]
                stderr = (result.stderr or "")[-8000:]
                if result.returncode != 0:
                    raise RuntimeError(f"Piper exited with code {result.returncode}. {stderr or stdout}")
                if not wav_path.is_file() or wav_path.stat().st_size < 44:
                    raise RuntimeError("Piper reported success but did not create a valid WAV output file.")
                try:
                    with wave.open(str(wav_path), "rb") as wav:
                        frames, sample_rate, channels, sample_width = wav.getnframes(), wav.getframerate(), wav.getnchannels(), wav.getsampwidth()
                        if frames <= 0 or sample_rate <= 0 or channels <= 0 or sample_width <= 0:
                            raise wave.Error("WAV stream has invalid audio parameters.")
                        duration_ms = round(frames * 1000 / sample_rate)
                except (wave.Error, EOFError) as exc:
                    raise RuntimeError("Piper output is not a readable PCM WAV file.") from exc
                self.queue.heartbeat(job.id, worker_id, lease, 70, "Measured WAV duration and preparing subtitles.")
                timings = self._sentence_timings(request.text, duration_ms)
                storage = AssetStorageService(self.session, self.configuration)
                audio_filename = f"voice-{line_id[:8]}.wav"
                if previous is None:
                    audio_asset = storage.import_asset(project_id, audio_filename, "audio/wav", wav_path)
                else:
                    audio_asset = storage.add_version(previous.asset_id, audio_filename, "audio/wav", wav_path)
                audio_version = self.session.scalar(select(AssetVersion).where(AssetVersion.asset_id == audio_asset.id, AssetVersion.version_number == audio_asset.current_version))
                if audio_version is None:
                    raise RuntimeError("Generated audio file was stored without asset version metadata.")
                self.session.commit()
                subtitle_version = None
                subtitle_asset = None
                if request.create_subtitles:
                    subtitle_path = temp_dir / "subtitles.srt"
                    subtitle_path.write_text(self._subtitle_text(timings), encoding="utf-8")
                    if previous and previous.subtitle_asset_version_id:
                        previous_subtitle_version = self.session.get(AssetVersion, previous.subtitle_asset_version_id)
                        if previous_subtitle_version:
                            self.session.commit()
                            subtitle_asset = storage.add_version(previous_subtitle_version.asset_id,
                                f"voice-{line_id[:8]}.srt", "text/plain", subtitle_path)
                    if subtitle_asset is None:
                        subtitle_asset = storage.import_asset(project_id, f"voice-{line_id[:8]}.srt", "text/plain", subtitle_path)
                    subtitle_version = self.session.scalar(select(AssetVersion).where(AssetVersion.asset_id == subtitle_asset.id,
                        AssetVersion.version_number == subtitle_asset.current_version))
                if subtitle_asset and subtitle_version is None:
                    raise RuntimeError("Generated subtitle was stored without asset version metadata.")
                take = AudioTake(project_id=project_id, episode_id=request.episode_id, character_id=request.character_id,
                    voice_profile_id=profile.id, asset_id=audio_asset.id, asset_version_id=audio_version.id,
                    subtitle_asset_version_id=subtitle_version.id if subtitle_version else None, job_id=job.id,
                    line_id=line_id, version_number=version_number, kind=request.kind, test_category=request.test_category,
                    title=request.title, source_text=request.text, duration_ms=duration_ms, sample_rate=sample_rate,
                    timings=timings, provider_version=health["version"] or "Piper version unavailable", voice_license=profile.license_label)
                self.session.add(take)
                self.session.commit()
                artifacts = [{"asset_version_id": audio_version.id, "artifact_type": "voice_audio"}]
                if subtitle_version:
                    artifacts.append({"asset_version_id": subtitle_version.id, "artifact_type": "voice_subtitles"})
                output = {"result": {"line_id": line_id, "audio_take_id": take.id, "version_number": version_number,
                    "duration_ms": duration_ms, "sample_rate": sample_rate, "channels": channels, "sample_width_bytes": sample_width,
                    "timing_accuracy": timings["accuracy"], "voice_profile_id": profile.id, "test_category": request.test_category,
                    "provider_stdout": stdout, "provider_stderr": stderr}, "artifacts": artifacts}
                self.queue.heartbeat(job.id, worker_id, lease, 90, "Audio and subtitle assets stored; creating exact-version review records.")
                job = self.queue.complete(job.id, worker_id, lease, output)
                return job, take if job.status == "needs_review" else None
        except (HTTPException, OSError, RuntimeError, TimeoutError, subprocess.SubprocessError, ValueError) as exc:
            self.session.rollback()
            error = (str(exc.detail) if isinstance(exc, HTTPException) else str(exc))[:8000] or type(exc).__name__
            try:
                job = self.queue.fail(job.id, worker_id, lease, error, {"exception_type": type(exc).__name__, "provider": "piper"})
            except HTTPException:
                job = self.queue.get(job.id)
            return job, None

