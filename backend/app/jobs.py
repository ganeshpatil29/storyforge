from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from .models import (Approval, Asset, AssetVersion, Character, CharacterVersion, CharacterCostume, CostumeVersion,
    Episode, Job, JobEvent, Location, LocationVersion, Project, Story, StoryVersion, Storyboard, StoryboardVersion, now_utc)
from .schemas import ApprovalCreate, ApprovalDecisionRequest, JobCreate, JobOutputPayload


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def _active_key(project_id: str | None, episode_id: str | None, kind: str, request_hash: str) -> str:
    scope = f"episode:{episode_id}" if episode_id else f"project:{project_id}" if project_id else "global"
    return hashlib.sha256(f"{scope}|{kind}|{request_hash}".encode("utf-8")).hexdigest()


class JobQueueService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def _event(self, job: Job, event_type: str, message: str, details: dict[str, Any] | None = None) -> None:
        self.session.add(JobEvent(job_id=job.id, event_type=event_type, message=message, details=details or {}))

    def create(self, data: JobCreate) -> tuple[Job, bool]:
        job_project_id = data.project_id
        request_payload = {
            "project_id": job_project_id,
            "episode_id": data.episode_id,
            "kind": data.kind,
            "input_data": data.input_data,
            "max_attempts": data.max_attempts,
            "timeout_seconds": data.timeout_seconds,
            "retry_delay_seconds": data.retry_delay_seconds,
        }
        request_hash = hashlib.sha256(json.dumps(request_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()
        try:
            with self.session.begin():
                existing = self.session.scalar(select(Job).where(Job.idempotency_key == data.idempotency_key))
                if existing:
                    if existing.request_hash != request_hash:
                        raise HTTPException(status_code=409, detail="Idempotency key was already used for a different job request.")
                    return existing, False
                if data.project_id and self.session.get(Project, data.project_id) is None:
                    raise HTTPException(status_code=404, detail="Project not found.")
                if data.episode_id:
                    episode = self.session.get(Episode, data.episode_id)
                    if episode is None or (job_project_id and episode.project_id != job_project_id):
                        raise HTTPException(status_code=404, detail="Episode not found in the requested project.")
                    if not job_project_id:
                        job_project_id = episode.project_id
                job = Job(
                    project_id=job_project_id,
                    episode_id=data.episode_id,
                    kind=data.kind,
                    status="queued",
                    progress=0,
                    input_data=data.input_data,
                    idempotency_key=data.idempotency_key,
                    request_hash=request_hash,
                    active_key=_active_key(job_project_id, data.episode_id, data.kind, request_hash),
                    max_attempts=data.max_attempts,
                    timeout_seconds=data.timeout_seconds,
                    retry_delay_seconds=data.retry_delay_seconds,
                    available_at=now_utc(),
                )
                self.session.add(job)
                self.session.flush()
                self._event(job, "queued", "Job queued.", {"kind": job.kind})
                self.session.flush()
            return job, True
        except IntegrityError as exc:
            raise HTTPException(status_code=409, detail="An active job of this kind already exists for this project or episode.") from exc

    def get(self, job_id: str) -> Job:
        job = self.session.get(Job, job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found.")
        return job

    def list(self, status: str | None = None, limit: int = 50) -> list[Job]:
        query = select(Job).order_by(Job.created_at.desc()).limit(limit)
        if status:
            query = query.where(Job.status == status)
        return list(self.session.scalars(query))

    def events(self, job_id: str) -> list[JobEvent]:
        self.get(job_id)
        return list(self.session.scalars(select(JobEvent).where(JobEvent.job_id == job_id).order_by(JobEvent.created_at, JobEvent.id)))

    def _fail(self, job: Job, message: str, details: dict[str, Any] | None, *, now: datetime, event_type: str = "failed") -> None:
        job.error_message = message[:10000]
        job.error_details = details or {}
        job.worker_id = None
        job.lease_token = None
        job.heartbeat_at = None
        if job.attempt_count < job.max_attempts:
            delay = job.retry_delay_seconds * (2 ** max(job.attempt_count - 1, 0))
            job.status = "queued"
            job.available_at = now + timedelta(seconds=delay)
            job.finished_at = None
            self._event(job, "retry_scheduled", f"Attempt {job.attempt_count} {event_type}; retry scheduled.", {"error": message[:10000], "failure_event_type": event_type, "retry_after_seconds": delay, "attempt": job.attempt_count})
        else:
            job.status = "failed"
            job.finished_at = now
            job.active_key = None
            self._event(job, event_type, message[:10000], details or {})

    def claim_next(self, worker_id: str) -> Job | None:
        worker = worker_id.strip()
        if not worker or len(worker) > 120:
            raise HTTPException(status_code=422, detail="A valid worker identifier is required.")
        self.expire_timeouts()
        token = str(uuid.uuid4())
        now = now_utc()
        try:
            with self.session.begin():
                candidate = select(Job.id).where(
                    Job.status.in_(("queued", "interrupted")),
                    Job.available_at <= now,
                    Job.attempt_count < Job.max_attempts,
                ).order_by(Job.available_at, Job.created_at, Job.id).limit(1).scalar_subquery()
                claimed_id = self.session.execute(
                    update(Job)
                    .where(
                        Job.id == candidate,
                        Job.status.in_(("queued", "interrupted")),
                        Job.available_at <= now,
                        Job.attempt_count < Job.max_attempts,
                    )
                    .values(
                        status="running",
                        worker_id=worker,
                        lease_token=token,
                        heartbeat_at=now,
                        started_at=now,
                        finished_at=None,
                        attempt_count=Job.attempt_count + 1,
                        error_message=None,
                        error_details=None,
                    )
                    .returning(Job.id)
                ).scalar_one_or_none()
                if claimed_id is None:
                    return None
                job = self.session.get(Job, claimed_id)
                self._event(job, "claimed", f"Job claimed by {worker}.", {"worker_id": worker, "attempt": job.attempt_count})
                self.session.flush()
            return job
        except OperationalError as exc:
            if "locked" in str(exc).lower() or "busy" in str(exc).lower():
                return None
            raise

    def claim_specific(self, job_id: str, worker_id: str) -> Job:
        worker = worker_id.strip()
        if not worker or len(worker) > 120:
            raise HTTPException(status_code=422, detail="A valid worker identifier is required.")
        token = str(uuid.uuid4())
        now = now_utc()
        with self.session.begin():
            job = self.session.get(Job, job_id)
            if job is None:
                raise HTTPException(status_code=404, detail="Job not found.")
            attempt = job.attempt_count + 1
            claimed_id = self.session.execute(
                update(Job).where(Job.id == job_id, Job.status == "queued", Job.available_at <= now, Job.attempt_count < Job.max_attempts)
                .values(status="running", worker_id=worker, lease_token=token, heartbeat_at=now, started_at=now,
                    finished_at=None, attempt_count=Job.attempt_count + 1, error_message=None, error_details=None)
                .execution_options(synchronize_session=False)
                .returning(Job.id)
            ).scalar_one_or_none()
            if claimed_id is None:
                raise HTTPException(status_code=409, detail="Blender job could not be claimed; inspect its current state before retrying.")
            # Core UPDATE may leave an already-loaded Job instance unchanged.
            # Apply the known lease values so the worker gets its token without
            # issuing a refresh query that would open a transaction.
            job.status = "running"
            job.worker_id = worker
            job.lease_token = token
            job.heartbeat_at = now
            job.started_at = now
            job.finished_at = None
            job.attempt_count = attempt
            job.error_message = None
            job.error_details = None
            self._event(job, "claimed", f"Job claimed by {worker}.", {"worker_id": worker, "attempt": job.attempt_count})
            self.session.flush()
        return job

    def _leased_job(self, job_id: str, worker_id: str, lease_token: str) -> Job:
        job = self.get(job_id)
        if job.status != "running" or job.worker_id != worker_id or not job.lease_token or not secrets_equal(job.lease_token, lease_token):
            raise HTTPException(status_code=409, detail="Job lease is stale or belongs to another worker.")
        return job

    def heartbeat(self, job_id: str, worker_id: str, lease_token: str, progress: int, message: str | None = None) -> Job:
        with self.session.begin():
            job = self._leased_job(job_id, worker_id, lease_token)
            if progress < job.progress:
                raise HTTPException(status_code=409, detail="Job progress cannot move backwards.")
            job.progress = progress
            job.heartbeat_at = now_utc()
            if message:
                self._event(job, "progress", message, {"progress": progress})
            self.session.flush()
        return job

    def complete(self, job_id: str, worker_id: str, lease_token: str, raw_output: dict[str, Any]) -> Job:
        now = now_utc()
        with self.session.begin():
            job = self._leased_job(job_id, worker_id, lease_token)
            started = _aware(job.started_at)
            if started and (now - started).total_seconds() >= job.timeout_seconds:
                self._fail(job, f"Job exceeded its {job.timeout_seconds}-second timeout.", {"timeout_seconds": job.timeout_seconds}, now=now, event_type="timed_out")
                self.session.flush()
                return job
            try:
                output = JobOutputPayload.model_validate(raw_output)
            except ValidationError as exc:
                self._fail(job, "Job output failed validation.", {"validation_errors": exc.errors(include_context=False, include_input=False)}, now=now)
                self.session.flush()
                return job
            approvals: list[Approval] = []
            for artifact in output.artifacts:
                version = self.session.get(AssetVersion, artifact.asset_version_id)
                if version is None:
                    self._fail(job, "Job output referenced an unknown asset version.", {"asset_version_id": artifact.asset_version_id}, now=now)
                    self.session.flush()
                    return job
                asset = self.session.get(Asset, version.asset_id)
                if asset.current_version != version.version_number:
                    self._fail(job, "Job output referenced a stale asset version.", {"asset_version_id": artifact.asset_version_id}, now=now)
                    self.session.flush()
                    return job
                if job.project_id and asset.project_id != job.project_id:
                    self._fail(job, "Job output referenced an asset outside its project.", {"asset_version_id": artifact.asset_version_id}, now=now)
                    self.session.flush()
                    return job
                if job.episode_id:
                    episode = self.session.get(Episode, job.episode_id)
                    if episode is None or episode.project_id != asset.project_id:
                        self._fail(job, "Job output asset does not belong to its episode project.", {"asset_version_id": artifact.asset_version_id}, now=now)
                        self.session.flush()
                        return job
                approval = Approval(
                    project_id=asset.project_id,
                    episode_id=job.episode_id,
                    job_id=job.id,
                    asset_version_id=version.id,
                    artifact_type=artifact.artifact_type,
                    artifact_version=f"v{version.version_number}",
                    decision="pending",
                )
                approvals.append(approval)
            job.output_data = output.model_dump(mode="json")
            job.progress = 100
            job.status = "needs_review" if approvals else "completed"
            job.finished_at = now
            job.worker_id = None
            job.lease_token = None
            job.heartbeat_at = None
            job.active_key = None
            job.error_message = None
            job.error_details = None
            self.session.add_all(approvals)
            self._event(job, "needs_review" if approvals else "completed", "Job completed and is awaiting human review." if approvals else "Job completed.", {"approval_count": len(approvals), "output_keys": sorted(output.result)})
            self.session.flush()
        return job

    def fail(self, job_id: str, worker_id: str, lease_token: str, error_message: str, error_details: dict[str, Any] | None = None) -> Job:
        with self.session.begin():
            job = self._leased_job(job_id, worker_id, lease_token)
            self._fail(job, error_message, error_details, now=now_utc())
            self.session.flush()
        return job

    def cancel(self, job_id: str, reason: str | None = None) -> Job:
        with self.session.begin():
            job = self.get(job_id)
            if job.status not in {"queued", "running", "interrupted"}:
                raise HTTPException(status_code=409, detail="Only queued, running, or interrupted jobs can be cancelled.")
            job.status = "cancelled"
            job.finished_at = now_utc()
            job.worker_id = None
            job.lease_token = None
            job.heartbeat_at = None
            job.active_key = None
            self._event(job, "cancelled", reason or "Job cancelled by a user.", {})
            self.session.flush()
        return job

    def retry(self, job_id: str, reason: str | None = None) -> Job:
        try:
            with self.session.begin():
                job = self.get(job_id)
                if job.status not in {"failed", "interrupted"}:
                    raise HTTPException(status_code=409, detail="Only failed or interrupted jobs can be manually retried.")
                job.status = "queued"
                job.progress = 0
                job.attempt_count = 0
                job.available_at = now_utc()
                job.started_at = None
                job.finished_at = None
                job.worker_id = None
                job.lease_token = None
                job.heartbeat_at = None
                job.active_key = _active_key(job.project_id, job.episode_id, job.kind, job.request_hash)
                self._event(job, "retry_requested", reason or "Job retry requested.", {})
                self.session.flush()
            return job
        except IntegrityError as exc:
            raise HTTPException(status_code=409, detail="Another active job already exists for this project or episode.") from exc

    def expire_timeouts(self, *, now: datetime | None = None) -> int:
        current = now or now_utc()
        expired = 0
        with self.session.begin():
            jobs = list(self.session.scalars(select(Job).where(Job.status == "running")))
            for job in jobs:
                started = _aware(job.started_at)
                if started and (current - started).total_seconds() >= job.timeout_seconds:
                    self._fail(job, f"Job exceeded its {job.timeout_seconds}-second timeout.", {"timeout_seconds": job.timeout_seconds}, now=current, event_type="timed_out")
                    expired += 1
        return expired

    def recover_interrupted_jobs(self) -> int:
        recovered = 0
        now = now_utc()
        with self.session.begin():
            running = list(self.session.scalars(select(Job).where(Job.status == "running")))
            for job in running:
                previous_worker = job.worker_id
                job.status = "interrupted"
                job.worker_id = None
                job.lease_token = None
                job.heartbeat_at = None
                job.available_at = now
                job.finished_at = now if job.attempt_count >= job.max_attempts else None
                if job.attempt_count >= job.max_attempts:
                    job.active_key = None
                job.error_message = "Worker stopped before the job completed."
                job.error_details = {"recovered_at": now.isoformat(), "worker_id": previous_worker}
                self._event(job, "interrupted", "Running job was recovered after application restart.", job.error_details)
                recovered += 1
        return recovered


def secrets_equal(left: str, right: str) -> bool:
    import hmac

    return hmac.compare_digest(left, right)


class JobExecutor:
    """Execute registered local handlers without invoking a shell or external code."""

    def __init__(self, queue: JobQueueService) -> None:
        self.queue = queue
        self.handlers: dict[str, Callable[[dict[str, Any], Callable[[int, str | None], None]], dict[str, Any]]] = {}

    def register(self, kind: str, handler: Callable[[dict[str, Any], Callable[[int, str | None], None]], dict[str, Any]]) -> None:
        if not kind.strip() or kind in self.handlers:
            raise ValueError("Handler kind must be non-empty and unique.")
        self.handlers[kind] = handler

    def execute_one(self, worker_id: str) -> Job | None:
        job = self.queue.claim_next(worker_id)
        if job is None:
            return None
        job_id = job.id
        token = job.lease_token
        kind = job.kind
        input_data = job.input_data
        self.queue.session.rollback()
        handler = self.handlers.get(kind)
        if handler is None:
            return self.queue.fail(job_id, worker_id, token, f"No local handler is registered for job kind '{kind}'.", {"kind": kind})

        def report_progress(progress: int, message: str | None = None) -> None:
            self.queue.heartbeat(job_id, worker_id, token, progress, message)

        try:
            output = handler(input_data, report_progress)
            if not isinstance(output, dict):
                raise TypeError("Job handler must return a JSON object.")
            self.queue.session.rollback()
            return self.queue.complete(job_id, worker_id, token, output)
        except Exception as exc:
            try:
                self.queue.session.rollback()
                return self.queue.fail(job_id, worker_id, token, str(exc) or type(exc).__name__, {"exception_type": type(exc).__name__})
            except HTTPException:
                raise


class ApprovalService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(self, data: ApprovalCreate) -> Approval:
        with self.session.begin():
            selected = [(key, getattr(data, key)) for key in ("asset_version_id", "story_version_id", "character_version_id", "location_version_id", "costume_version_id", "storyboard_version_id") if getattr(data, key)]
            field, version_id = selected[0]
            if field == "asset_version_id":
                version = self.session.get(AssetVersion, version_id)
                parent = self.session.get(Asset, version.asset_id) if version else None
                project_id = parent.project_id if parent else None
                current = bool(parent and parent.current_version == version.version_number)
                label = "asset"
            else:
                version_model, parent_model, foreign_key, label = {
                    "story_version_id": (StoryVersion, Story, "story_id", "story"),
                    "character_version_id": (CharacterVersion, Character, "character_id", "character"),
                    "location_version_id": (LocationVersion, Location, "location_id", "location"),
                    "costume_version_id": (CostumeVersion, CharacterCostume, "costume_id", "costume"),
                    "storyboard_version_id": (StoryboardVersion, Storyboard, "storyboard_id", "storyboard"),
                }[field]
                version = self.session.get(version_model, version_id)
                parent = self.session.get(parent_model, getattr(version, foreign_key)) if version else None
                if field == "costume_version_id" and parent:
                    character = self.session.get(Character, parent.character_id)
                    project_id = character.project_id if character else None
                elif field == "storyboard_version_id" and parent:
                    episode = self.session.get(Episode, parent.episode_id)
                    project_id = episode.project_id if episode else None
                else:
                    project_id = parent.project_id if parent else None
                current = bool(parent and parent.current_version == version.version_number)
            if not version or not parent or not current or not project_id:
                raise HTTPException(status_code=404 if not version or not parent else 409, detail=f"A new approval must reference the {label}'s current version.")
            artifact_version = f"{label}-v{version.version_number}"
            if data.episode_id:
                episode = self.session.get(Episode, data.episode_id)
                if episode is None or episode.project_id != project_id:
                    raise HTTPException(status_code=404, detail="Episode not found in the artifact's project.")
            if data.job_id:
                job = self.session.get(Job, data.job_id)
                if job is None or (job.project_id and job.project_id != project_id):
                    raise HTTPException(status_code=404, detail="Job not found in the artifact's project.")
            approval = Approval(
                project_id=project_id,
                episode_id=data.episode_id,
                job_id=data.job_id,
                asset_version_id=data.asset_version_id,
                story_version_id=data.story_version_id,
                character_version_id=data.character_version_id,
                location_version_id=data.location_version_id,
                costume_version_id=data.costume_version_id,
                storyboard_version_id=data.storyboard_version_id,
                artifact_type=data.artifact_type,
                artifact_version=artifact_version,
                decision="pending",
            )
            self.session.add(approval)
            self.session.flush()
        return approval

    def get(self, approval_id: str) -> Approval:
        approval = self.session.get(Approval, approval_id)
        if approval is None:
            raise HTTPException(status_code=404, detail="Approval not found.")
        return approval

    def list(self, status: str | None = None, project_id: str | None = None, limit: int = 100) -> list[Approval]:
        query = select(Approval).order_by(Approval.created_at.desc()).limit(limit)
        if status:
            query = query.where(Approval.decision == status)
        if project_id:
            query = query.where(Approval.project_id == project_id)
        return list(self.session.scalars(query))

    def decide(self, approval_id: str, data: ApprovalDecisionRequest) -> Approval:
        became_stale = False
        with self.session.begin():
            approval = self.get(approval_id)
            if approval.decision != "pending":
                raise HTTPException(status_code=409, detail="Only pending approvals can receive a decision.")
            links = (("asset_version_id", AssetVersion, Asset, "asset_id"), ("story_version_id", StoryVersion, Story, "story_id"), ("character_version_id", CharacterVersion, Character, "character_id"), ("location_version_id", LocationVersion, Location, "location_id"), ("costume_version_id", CostumeVersion, CharacterCostume, "costume_id"), ("storyboard_version_id", StoryboardVersion, Storyboard, "storyboard_id"))
            link = next((item for item in links if getattr(approval, item[0])), None)
            version_is_current = False
            version = asset = None
            if link:
                key, version_model, parent_model, foreign_key = link
                version = self.session.get(version_model, getattr(approval, key))
                asset = self.session.get(Asset, version.asset_id) if key == "asset_version_id" and version else None
                parent = asset if asset else self.session.get(parent_model, getattr(version, foreign_key)) if version else None
                version_is_current = bool(version and parent and parent.current_version == version.version_number)
                if key == "storyboard_version_id" and version and version.source_story_version_id:
                    source = self.session.get(StoryVersion, version.source_story_version_id)
                    story = self.session.get(Story, source.story_id) if source else None
                    version_is_current = version_is_current and bool(source and story and story.current_version == source.version_number)
            if not version_is_current:
                approval.decision = "stale"
                approval.updated_at = now_utc()
                became_stale = True
            else:
                approval.decision = data.decision
                approval.feedback = data.feedback
                if data.decision == "approved" and version and asset:
                    version.asset.is_approved = True
                    version.asset.approved_at = now_utc()
                    if approval.job_id:
                        job = self.session.get(Job, approval.job_id)
                        self.session.flush()
                        unapproved = self.session.scalar(select(func.count()).select_from(Approval).where(Approval.job_id == job.id, Approval.decision != "approved")) if job else 1
                        if job and unapproved == 0 and job.status == "needs_review":
                            job.status = "completed"
                            job.updated_at = now_utc()
                            JobQueueService(self.session)._event(job, "approved", "All job artifacts were explicitly approved.", {"approval_id": approval.id})
                self.session.flush()
        if became_stale:
            raise HTTPException(status_code=409, detail="Approval became stale because the asset changed version.")
        return approval
