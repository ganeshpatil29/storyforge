import logging
import hmac
import os
import shutil
import sqlite3
import uuid
import zipfile
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from fastapi.exceptions import RequestValidationError

from .db import SessionLocal, engine, get_session
from .errors import integrity_error_handler
from .jobs import ApprovalService, JobQueueService
from .backup_restore import BackupRestoreService
from .models import Approval, Asset, AssetVersion, CostumeVersion, Job, Project, Story, VideoExport
from .creative_schemas import (AssetAssignmentCreate, CharacterCreate, CharacterRead, CharacterUpdate, CharacterVersionRead,
    CreativeAssetAssignmentRead, CreativeDependencyCreate, CreativeDependencyRead, CostumeCreate, CostumeRead,
    CostumeUpdate, CostumeVersionRead, LocationCreate, LocationRead, LocationUpdate, LocationVersionRead)
from .creative_service import CreativeStudioService
from .providers import provider_registry
from .schemas import ApiResponse, ApprovalCreate, ApprovalDecisionRequest, ApprovalRead, AssetIntegrityRead, AssetRead, AssetVersionRead, BackupRead, EpisodeCreate, EpisodeRead, EpisodeUpdate, ErrorResponse, HealthData, JobClaimRead, JobClaimRequest, JobCompleteRequest, JobCreate, JobEventRead, JobFailureRequest, JobLeaseRequest, JobProgressRequest, JobRead, JobRetryRequest, ProjectCreate, ProjectRead, ProjectStatusUpdate, ProjectUpdate, ProviderRead, ProviderUpdate, RestoreRead, RestoreRequest, StorageStatus, SystemStatus
from .storage import AssetStorageService, AssetVersionService, FileMetadataService, StorageMonitor, TemporaryFileManager
from .services import EpisodeService, ProjectService
from .settings import settings
from .story_export import story_html, story_markdown
from .story_schemas import StoryDetailRead, StoryEditRequest, StoryGenerateRequest, StoryRead, StoryRegenerateRequest, StoryVersionRead
from .story_service import StoryService
from .storyboard_service import StoryboardService
from .storyboard_schemas import GenerateStoryboardRequest, ReorderRequest, SceneCreate, SceneRead, SceneUpdate, ShotCreate, ShotRead, ShotUpdate, StoryboardRead, StoryboardVersionRead
from .blender_schemas import BlenderTestSceneRequest
from .blender_service import BlenderIntegrationService
from .voice_schemas import AudioGenerateRequest, AudioGenerationRead, AudioTakeRead, CharacterVoiceAssignment, VoiceProfileCreate, VoiceProfileRead
from .voice_service import VoiceStudioService
from .animation_schemas import AnimationSceneRead, AnimationSceneVersionRead, AnimationSceneWrite, AnimationRenderRequest
from .animation_service import AnimationService
from .timeline_schemas import (ClipOrderRequest, TimelineClipCreate, TimelineClipUpdate, TimelineCreate,
    TimelineRead, TimelineTrackCreate, TimelineTrackUpdate, TimelineUpdate, TrackOrderRequest)
from .timeline_service import TimelineService
from .export_schemas import VideoExportCreate, VideoExportRead
from .export_service import VideoExportService

@asynccontextmanager
async def lifespan(application: FastAPI):
    if not getattr(application.state, "skip_job_startup_recovery", False):
        with SessionLocal() as session:
            JobQueueService(session).recover_interrupted_jobs()
    yield


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("storyforge.api")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:1420", "http://localhost:1420", "http://tauri.localhost"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)
app.add_exception_handler(IntegrityError, integrity_error_handler)  # type: ignore[arg-type]


@app.middleware("http")
async def request_logging(request: Request, call_next):  # type: ignore[no-untyped-def]
    request_id = request.headers.get("x-request-id", str(uuid.uuid4()))
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    logger.info("request_id=%s method=%s path=%s status=%s", request_id, request.method, request.url.path, response.status_code)
    return response


@app.get("/api/v1/health", response_model=ApiResponse[HealthData])
def health(session: Session = Depends(get_session)) -> ApiResponse[HealthData]:
    session.execute(text("SELECT 1"))
    return ApiResponse(data=HealthData(status="ok", service=settings.app_name, api_version=app.version, database="ok"))


@app.post("/api/v1/desktop/shutdown", response_model=ApiResponse[dict[str, bool]])
def desktop_shutdown(request: Request) -> ApiResponse[dict[str, bool]]:
    expected = os.getenv("STORYFORGE_SHUTDOWN_TOKEN", "")
    provided = request.headers.get("x-storyforge-shutdown-token", "")
    if not expected or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=403, detail="Desktop shutdown is not authorized.")
    server = getattr(app.state, "uvicorn_server", None)
    if server is None:
        raise HTTPException(status_code=503, detail="The desktop-managed server is unavailable.")
    server.should_exit = True
    return ApiResponse(data={"shutting_down": True})


@app.get("/api/v1/system/status", response_model=ApiResponse[SystemStatus])
def system_status(session: Session = Depends(get_session)) -> ApiResponse[SystemStatus]:
    session.execute(text("SELECT 1"))
    size = settings.database_path.stat().st_size if settings.database_path.exists() else None
    disk = shutil.disk_usage(settings.database_path.parent)
    return ApiResponse(data=SystemStatus(status="ok", database="ok", database_path=str(settings.database_path), database_bytes=size, sqlite_version=sqlite3.sqlite_version, entities=["projects", "episodes", "settings", "providers", "jobs", "job_events", "approvals", "assets", "asset_versions", "stories", "story_versions", "characters", "character_versions", "character_costumes", "costume_versions", "locations", "location_versions", "creative_asset_assignments", "creative_dependencies", "timelines", "timeline_tracks", "timeline_clips", "video_exports"], storage_total_bytes=disk.total, storage_free_bytes=disk.free))


@app.get("/api/v1/storage/status", response_model=ApiResponse[StorageStatus])
def storage_status(session: Session = Depends(get_session)) -> ApiResponse[StorageStatus]:
    return ApiResponse(data=StorageStatus(**StorageMonitor(session).status()))


@app.post("/api/v1/storage/temp/cleanup", response_model=ApiResponse[dict[str, int]])
def cleanup_temporary_files(older_than_hours: int = Query(default=24, ge=1, le=720)) -> ApiResponse[dict[str, int]]:
    removed = TemporaryFileManager().cleanup(older_than_seconds=older_than_hours * 60 * 60)
    return ApiResponse(data={"removed_files": removed})


async def _stage_request_body(request: Request, filename: str) -> Path:
    manager = TemporaryFileManager()
    suffix = Path(filename).suffix[:20] or ".upload"
    path_context = manager.create(suffix=suffix)
    path = path_context.__enter__()
    total = 0
    try:
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > settings.max_asset_size_bytes:
                    raise HTTPException(status_code=413, detail="Asset exceeds the configured maximum file size.")
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="Invalid Content-Length header.") from exc
        with path.open("wb") as output:
            async for chunk in request.stream():
                total += len(chunk)
                if total > settings.max_asset_size_bytes:
                    raise HTTPException(status_code=413, detail="Asset exceeds the configured maximum file size.")
                output.write(chunk)
        request.state.storage_temp_context = path_context
        return path
    except Exception:
        path_context.__exit__(None, None, None)
        raise


def _finish_staged_request(request: Request) -> None:
    context = getattr(request.state, "storage_temp_context", None)
    if context:
        context.__exit__(None, None, None)


@app.get("/api/v1/projects/{project_id}/assets", response_model=ApiResponse[list[AssetRead]])
def list_project_assets(project_id: str, session: Session = Depends(get_session)) -> ApiResponse[list[AssetRead]]:
    if session.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    assets = FileMetadataService(session).list_for_project(project_id)
    return ApiResponse(data=[AssetRead.model_validate(asset) for asset in assets])


@app.post("/api/v1/projects/{project_id}/assets", response_model=ApiResponse[AssetRead], status_code=201)
async def import_project_asset(project_id: str, request: Request, filename: str = Query(min_length=1, max_length=255), session: Session = Depends(get_session)) -> ApiResponse[AssetRead]:
    staged = await _stage_request_body(request, filename)
    try:
        asset = AssetStorageService(session).import_asset(project_id, filename, request.headers.get("content-type"), staged)
        return ApiResponse(data=AssetRead.model_validate(asset))
    finally:
        _finish_staged_request(request)


@app.get("/api/v1/assets/{asset_id}", response_model=ApiResponse[AssetRead])
def get_asset(asset_id: str, session: Session = Depends(get_session)) -> ApiResponse[AssetRead]:
    asset = FileMetadataService(session).get(asset_id)
    return ApiResponse(data=AssetRead.model_validate(asset))


@app.get("/api/v1/assets/{asset_id}/download")
def download_asset(asset_id: str, session: Session = Depends(get_session)) -> FileResponse:
    metadata = FileMetadataService(session)
    asset = metadata.get(asset_id)
    path = metadata.safe_asset_path(asset, asset.relative_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Asset file is missing from local storage.")
    return FileResponse(path, media_type=asset.mime_type, filename=asset.original_filename)


@app.post("/api/v1/assets/{asset_id}/versions", response_model=ApiResponse[AssetRead], status_code=201)
async def add_asset_version(asset_id: str, request: Request, filename: str = Query(min_length=1, max_length=255), session: Session = Depends(get_session)) -> ApiResponse[AssetRead]:
    staged = await _stage_request_body(request, filename)
    try:
        asset = AssetVersionService(session).create(asset_id, filename, request.headers.get("content-type"), staged)
        return ApiResponse(data=AssetRead.model_validate(asset))
    finally:
        _finish_staged_request(request)


@app.get("/api/v1/assets/{asset_id}/versions", response_model=ApiResponse[list[AssetVersionRead]])
def list_asset_versions(asset_id: str, session: Session = Depends(get_session)) -> ApiResponse[list[AssetVersionRead]]:
    versions = AssetVersionService(session).list(asset_id)
    return ApiResponse(data=[AssetVersionRead.model_validate(version) for version in versions])


@app.get("/api/v1/assets/{asset_id}/versions/{version_number}/download")
def download_asset_version(asset_id: str, version_number: int, session: Session = Depends(get_session)) -> FileResponse:
    metadata = FileMetadataService(session)
    asset = metadata.get(asset_id)
    version = session.scalar(select(AssetVersion).where(AssetVersion.asset_id == asset.id, AssetVersion.version_number == version_number))
    if version is None:
        raise HTTPException(status_code=404, detail="Asset version not found.")
    path = metadata.safe_asset_path(asset, version.relative_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Asset version file is missing from local storage.")
    original = Path(version.original_filename)
    version_filename = f"{original.stem}.v{version_number:04d}{original.suffix}"
    return FileResponse(path, media_type=version.mime_type, filename=version_filename)


@app.get("/api/v1/timeline-media/{asset_version_id}")
def stream_timeline_media(asset_version_id: str, session: Session = Depends(get_session)) -> FileResponse:
    version = session.get(AssetVersion, asset_version_id)
    asset = session.get(Asset, version.asset_id) if version else None
    if version is None or asset is None:
        raise HTTPException(status_code=404, detail="Timeline media version not found.")
    path = FileMetadataService(session).safe_asset_path(asset, version.relative_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Timeline media is missing from local storage.")
    if path.stat().st_size != version.size_bytes:
        raise HTTPException(status_code=409, detail="Timeline media changed after registration.")
    return FileResponse(path, media_type=version.mime_type)


@app.post("/api/v1/assets/{asset_id}/verify", response_model=ApiResponse[AssetIntegrityRead])
def verify_asset(asset_id: str, version: int | None = Query(default=None, ge=1), session: Session = Depends(get_session)) -> ApiResponse[AssetIntegrityRead]:
    metadata = FileMetadataService(session)
    result = metadata.verify(metadata.get(asset_id), version)
    return ApiResponse(data=AssetIntegrityRead(**result))


@app.post("/api/v1/assets/{asset_id}/approve", response_model=ApiResponse[AssetRead])
def approve_asset(asset_id: str, session: Session = Depends(get_session)) -> ApiResponse[AssetRead]:
    asset = AssetStorageService(session).set_approved(asset_id)
    return ApiResponse(data=AssetRead.model_validate(asset))


@app.post("/api/v1/assets/{asset_id}/unapprove", response_model=ApiResponse[AssetRead])
def unapprove_asset(asset_id: str, session: Session = Depends(get_session)) -> ApiResponse[AssetRead]:
    asset = AssetStorageService(session).set_approved(asset_id, False)
    return ApiResponse(data=AssetRead.model_validate(asset))


@app.delete("/api/v1/assets/{asset_id}", status_code=204)
def delete_asset(asset_id: str, session: Session = Depends(get_session)) -> Response:
    AssetStorageService(session).delete(asset_id)
    return Response(status_code=204)


@app.get("/api/v1/storage/backups", response_model=ApiResponse[list[BackupRead]])
def list_storage_backups() -> ApiResponse[list[BackupRead]]:
    directory = settings.backups_directory
    directory.mkdir(parents=True, exist_ok=True)
    backups = [BackupRead(filename=path.name, size_bytes=path.stat().st_size, created_at=datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)) for path in sorted(directory.glob("storyforge-*.zip"), key=lambda item: item.stat().st_mtime, reverse=True)]
    return ApiResponse(data=backups)


@app.post("/api/v1/storage/backups", response_model=ApiResponse[BackupRead], status_code=201)
def create_storage_backup() -> ApiResponse[BackupRead]:
    backup = BackupRestoreService(engine, settings.database_path, settings.assets_directory, settings.backups_directory, settings.temporary_directory).create_backup()
    return ApiResponse(data=BackupRead(filename=backup.name, size_bytes=backup.stat().st_size, created_at=datetime.now(timezone.utc)))


@app.post("/api/v1/storage/restore", response_model=ApiResponse[RestoreRead])
def restore_storage_backup(data: RestoreRequest) -> ApiResponse[RestoreRead]:
    if Path(data.filename).name != data.filename or not data.filename.startswith("storyforge-") or not data.filename.endswith(".zip"):
        raise HTTPException(status_code=422, detail="A backup filename from the StoryForge backup directory is required.")
    archive_path = settings.backups_directory / data.filename
    engine.dispose()
    try:
        BackupRestoreService(engine, settings.database_path, settings.assets_directory, settings.backups_directory, settings.temporary_directory).restore_backup(archive_path)
    except (ValueError, OSError, sqlite3.DatabaseError, zipfile.BadZipFile) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ApiResponse(data=RestoreRead(restored=True, restart_required=True))


@app.get("/api/v1/projects", response_model=ApiResponse[list[ProjectRead]])
def list_projects(search: str | None = Query(default=None, max_length=160), status: str = Query(default="active", pattern="^(active|archived|all)$"), session: Session = Depends(get_session)) -> ApiResponse[list[ProjectRead]]:
    projects = ProjectService(session).list_projects(search, None if status == "all" else status)
    return ApiResponse(data=[ProjectRead.model_validate(item) for item in projects])


@app.post("/api/v1/projects", response_model=ApiResponse[ProjectRead], status_code=201)
def create_project(data: ProjectCreate, session: Session = Depends(get_session)) -> ApiResponse[ProjectRead]:
    project = ProjectService(session).create_project(data)
    return ApiResponse(data=ProjectRead.model_validate(project))


@app.get("/api/v1/projects/{project_id}", response_model=ApiResponse[ProjectRead])
def get_project(project_id: str, session: Session = Depends(get_session)) -> ApiResponse[ProjectRead]:
    return ApiResponse(data=ProjectRead.model_validate(ProjectService(session).get_project(project_id)))


@app.patch("/api/v1/projects/{project_id}", response_model=ApiResponse[ProjectRead])
def update_project(project_id: str, data: ProjectUpdate, session: Session = Depends(get_session)) -> ApiResponse[ProjectRead]:
    project = ProjectService(session).update_project(project_id, data)
    return ApiResponse(data=ProjectRead.model_validate(project))


@app.post("/api/v1/projects/{project_id}/archive", response_model=ApiResponse[ProjectRead])
def archive_project(project_id: str, session: Session = Depends(get_session)) -> ApiResponse[ProjectRead]:
    project = ProjectService(session).set_project_status(project_id, "archived")
    return ApiResponse(data=ProjectRead.model_validate(project))


@app.post("/api/v1/projects/{project_id}/restore", response_model=ApiResponse[ProjectRead])
def restore_project(project_id: str, session: Session = Depends(get_session)) -> ApiResponse[ProjectRead]:
    project = ProjectService(session).set_project_status(project_id, "active")
    return ApiResponse(data=ProjectRead.model_validate(project))


@app.delete("/api/v1/projects/{project_id}", status_code=204)
def delete_project(project_id: str, session: Session = Depends(get_session)) -> Response:
    ProjectService(session).delete_project(project_id)
    return Response(status_code=204)


@app.get("/api/v1/projects/{project_id}/episodes", response_model=ApiResponse[list[EpisodeRead]])
def list_episodes(project_id: str, session: Session = Depends(get_session)) -> ApiResponse[list[EpisodeRead]]:
    episodes = EpisodeService(session).list_episodes(project_id)
    return ApiResponse(data=[EpisodeRead.model_validate(episode).model_copy(update={"progress": progress}) for episode, progress in episodes])


@app.post("/api/v1/projects/{project_id}/episodes", response_model=ApiResponse[EpisodeRead], status_code=201)
def create_episode(project_id: str, data: EpisodeCreate, session: Session = Depends(get_session)) -> ApiResponse[EpisodeRead]:
    episode, progress = EpisodeService(session).create_episode(project_id, data)
    return ApiResponse(data=EpisodeRead.model_validate(episode).model_copy(update={"progress": progress}))


@app.get("/api/v1/projects/{project_id}/episodes/{episode_id}", response_model=ApiResponse[EpisodeRead])
def get_episode(project_id: str, episode_id: str, session: Session = Depends(get_session)) -> ApiResponse[EpisodeRead]:
    episode, progress = EpisodeService(session).get_episode(project_id, episode_id)
    return ApiResponse(data=EpisodeRead.model_validate(episode).model_copy(update={"progress": progress}))


@app.patch("/api/v1/projects/{project_id}/episodes/{episode_id}", response_model=ApiResponse[EpisodeRead])
def update_episode(project_id: str, episode_id: str, data: EpisodeUpdate, session: Session = Depends(get_session)) -> ApiResponse[EpisodeRead]:
    episode, progress = EpisodeService(session).update_episode(project_id, episode_id, data)
    return ApiResponse(data=EpisodeRead.model_validate(episode).model_copy(update={"progress": progress}))


@app.delete("/api/v1/projects/{project_id}/episodes/{episode_id}", status_code=204)
def delete_episode(project_id: str, episode_id: str, session: Session = Depends(get_session)) -> Response:
    EpisodeService(session).delete_episode(project_id, episode_id)
    return Response(status_code=204)


@app.get("/api/v1/providers", response_model=ApiResponse[list[ProviderRead]])
def list_providers(session: Session = Depends(get_session)) -> ApiResponse[list[ProviderRead]]:
    return ApiResponse(data=[ProviderRead(**item) for item in provider_registry.list_status(session)])


@app.post("/api/v1/providers/{provider_key}/check", response_model=ApiResponse[ProviderRead])
def check_provider(provider_key: str, session: Session = Depends(get_session)) -> ApiResponse[ProviderRead]:
    return ApiResponse(data=ProviderRead(**provider_registry.check(session, provider_key)))


@app.get("/api/v1/blender/status", response_model=ApiResponse[ProviderRead])
def blender_status(session: Session = Depends(get_session)) -> ApiResponse[ProviderRead]:
    return ApiResponse(data=ProviderRead(**BlenderIntegrationService(session).health()))


def _run_animation_render(job_id: str) -> None:
    with SessionLocal() as session:
        AnimationService(session).run_render(job_id)


def _run_video_export(job_id: str) -> None:
    with SessionLocal() as session:
        VideoExportService(session).run(job_id)


@app.get("/api/v1/projects/{project_id}/animation/scenes", response_model=ApiResponse[list[AnimationSceneRead]])
def list_animation_scenes(project_id: str, session: Session = Depends(get_session)) -> ApiResponse[list[AnimationSceneRead]]:
    return ApiResponse(data=AnimationService(session).list_scenes(project_id))


@app.post("/api/v1/projects/{project_id}/animation/scenes", response_model=ApiResponse[AnimationSceneRead], status_code=201)
def create_animation_scene(project_id: str, data: AnimationSceneWrite, session: Session = Depends(get_session)) -> ApiResponse[AnimationSceneRead]:
    return ApiResponse(data=AnimationService(session).create_scene(project_id, data))


@app.get("/api/v1/animation/scenes/{scene_id}", response_model=ApiResponse[AnimationSceneRead])
def get_animation_scene(scene_id: str, session: Session = Depends(get_session)) -> ApiResponse[AnimationSceneRead]:
    service = AnimationService(session)
    return ApiResponse(data=service._read(service.get_scene(scene_id)))


@app.put("/api/v1/animation/scenes/{scene_id}", response_model=ApiResponse[AnimationSceneRead])
def update_animation_scene(scene_id: str, data: AnimationSceneWrite, session: Session = Depends(get_session)) -> ApiResponse[AnimationSceneRead]:
    return ApiResponse(data=AnimationService(session).update_scene(scene_id, data))


@app.get("/api/v1/animation/scenes/{scene_id}/versions", response_model=ApiResponse[list[AnimationSceneVersionRead]])
def list_animation_scene_versions(scene_id: str, session: Session = Depends(get_session)) -> ApiResponse[list[AnimationSceneVersionRead]]:
    return ApiResponse(data=AnimationService(session).versions(scene_id))


@app.get("/api/v1/animation/scenes/{scene_id}/renders", response_model=ApiResponse[list[JobRead]])
def list_animation_renders(scene_id: str, session: Session = Depends(get_session)) -> ApiResponse[list[JobRead]]:
    service = AnimationService(session)
    service.get_scene(scene_id)
    rows = session.scalars(select(Job).where(Job.kind == "blender_animation_render").order_by(Job.created_at.desc()).limit(100))
    jobs = [job for job in rows if (job.input_data or {}).get("animation_scene_id") == scene_id]
    return ApiResponse(data=[JobRead.model_validate(job) for job in jobs])


@app.post("/api/v1/animation/scenes/{scene_id}/render", response_model=ApiResponse[JobRead], status_code=202)
def render_animation_scene(scene_id: str, background_tasks: BackgroundTasks, data: AnimationRenderRequest, session: Session = Depends(get_session)) -> ApiResponse[JobRead]:
    job = AnimationService(session).queue_render(scene_id, data.timeout_seconds)
    background_tasks.add_task(_run_animation_render, job.id)
    return ApiResponse(data=JobRead.model_validate(job))


@app.post("/api/v1/timelines/{timeline_id}/exports", response_model=ApiResponse[VideoExportRead], status_code=202)
def create_video_export(timeline_id: str, background_tasks: BackgroundTasks, data: VideoExportCreate, session: Session = Depends(get_session)) -> ApiResponse[VideoExportRead]:
    row = VideoExportService(session).queue_export(timeline_id, data)
    background_tasks.add_task(_run_video_export, row.job_id)
    return ApiResponse(data=VideoExportRead.model_validate(VideoExportService(session).get(row.id)))


@app.get("/api/v1/timelines/{timeline_id}/exports", response_model=ApiResponse[list[VideoExportRead]])
def list_video_exports(timeline_id: str, session: Session = Depends(get_session)) -> ApiResponse[list[VideoExportRead]]:
    return ApiResponse(data=[VideoExportRead.model_validate(item) for item in VideoExportService(session).list(timeline_id)])


@app.get("/api/v1/video-exports/{export_id}", response_model=ApiResponse[VideoExportRead])
def get_video_export(export_id: str, session: Session = Depends(get_session)) -> ApiResponse[VideoExportRead]:
    return ApiResponse(data=VideoExportRead.model_validate(VideoExportService(session).get(export_id)))


@app.post("/api/v1/video-exports/{export_id}/cancel", response_model=ApiResponse[VideoExportRead])
def cancel_video_export(export_id: str, session: Session = Depends(get_session)) -> ApiResponse[VideoExportRead]:
    return ApiResponse(data=VideoExportRead.model_validate(VideoExportService(session).cancel(export_id)))


@app.post("/api/v1/video-exports/{export_id}/retry", response_model=ApiResponse[VideoExportRead], status_code=202)
def retry_video_export(export_id: str, background_tasks: BackgroundTasks, session: Session = Depends(get_session)) -> ApiResponse[VideoExportRead]:
    result = VideoExportService(session).retry(export_id)
    background_tasks.add_task(_run_video_export, result["job_id"])
    return ApiResponse(data=VideoExportRead.model_validate(result))


@app.get("/api/v1/projects/{project_id}/timelines", response_model=ApiResponse[list[TimelineRead]])
def list_project_timelines(project_id: str, session: Session = Depends(get_session)) -> ApiResponse[list[TimelineRead]]:
    return ApiResponse(data=[TimelineRead.model_validate(item) for item in TimelineService(session).list_timelines(project_id)])


@app.post("/api/v1/projects/{project_id}/timelines", response_model=ApiResponse[TimelineRead], status_code=201)
def create_project_timeline(project_id: str, data: TimelineCreate, session: Session = Depends(get_session)) -> ApiResponse[TimelineRead]:
    return ApiResponse(data=TimelineRead.model_validate(TimelineService(session).create_timeline(project_id, data)))


@app.get("/api/v1/timelines/{timeline_id}", response_model=ApiResponse[TimelineRead])
def get_timeline(timeline_id: str, session: Session = Depends(get_session)) -> ApiResponse[TimelineRead]:
    return ApiResponse(data=TimelineRead.model_validate(TimelineService(session).get_timeline(timeline_id)))


@app.patch("/api/v1/timelines/{timeline_id}", response_model=ApiResponse[TimelineRead])
def update_timeline(timeline_id: str, data: TimelineUpdate, session: Session = Depends(get_session)) -> ApiResponse[TimelineRead]:
    return ApiResponse(data=TimelineRead.model_validate(TimelineService(session).update_timeline(timeline_id, data)))


@app.post("/api/v1/timelines/{timeline_id}/tracks", response_model=ApiResponse[TimelineRead], status_code=201)
def add_timeline_track(timeline_id: str, data: TimelineTrackCreate, session: Session = Depends(get_session)) -> ApiResponse[TimelineRead]:
    return ApiResponse(data=TimelineRead.model_validate(TimelineService(session).add_track(timeline_id, data)))


@app.put("/api/v1/timelines/{timeline_id}/tracks/order", response_model=ApiResponse[TimelineRead])
def reorder_timeline_tracks(timeline_id: str, data: TrackOrderRequest, session: Session = Depends(get_session)) -> ApiResponse[TimelineRead]:
    return ApiResponse(data=TimelineRead.model_validate(TimelineService(session).reorder_tracks(timeline_id, data)))


@app.patch("/api/v1/timeline-tracks/{track_id}", response_model=ApiResponse[TimelineRead])
def update_timeline_track(track_id: str, data: TimelineTrackUpdate, session: Session = Depends(get_session)) -> ApiResponse[TimelineRead]:
    return ApiResponse(data=TimelineRead.model_validate(TimelineService(session).update_track(track_id, data)))


@app.delete("/api/v1/timeline-tracks/{track_id}", response_model=ApiResponse[TimelineRead])
def delete_timeline_track(track_id: str, expected_revision: int | None = Query(default=None, ge=1), session: Session = Depends(get_session)) -> ApiResponse[TimelineRead]:
    return ApiResponse(data=TimelineRead.model_validate(TimelineService(session).delete_track(track_id, expected_revision)))


@app.post("/api/v1/timeline-tracks/{track_id}/clips", response_model=ApiResponse[TimelineRead], status_code=201)
def add_timeline_clip(track_id: str, data: TimelineClipCreate, session: Session = Depends(get_session)) -> ApiResponse[TimelineRead]:
    return ApiResponse(data=TimelineRead.model_validate(TimelineService(session).add_clip(track_id, data)))


@app.put("/api/v1/timeline-tracks/{track_id}/clips/order", response_model=ApiResponse[TimelineRead])
def reorder_timeline_clips(track_id: str, data: ClipOrderRequest, session: Session = Depends(get_session)) -> ApiResponse[TimelineRead]:
    return ApiResponse(data=TimelineRead.model_validate(TimelineService(session).reorder_clips(track_id, data)))


@app.patch("/api/v1/timeline-clips/{clip_id}", response_model=ApiResponse[TimelineRead])
def update_timeline_clip(clip_id: str, data: TimelineClipUpdate, session: Session = Depends(get_session)) -> ApiResponse[TimelineRead]:
    return ApiResponse(data=TimelineRead.model_validate(TimelineService(session).update_clip(clip_id, data)))


@app.delete("/api/v1/timeline-clips/{clip_id}", response_model=ApiResponse[TimelineRead])
def delete_timeline_clip(clip_id: str, expected_revision: int | None = Query(default=None, ge=1), session: Session = Depends(get_session)) -> ApiResponse[TimelineRead]:
    return ApiResponse(data=TimelineRead.model_validate(TimelineService(session).delete_clip(clip_id, expected_revision)))


@app.post("/api/v1/projects/{project_id}/blender/test-scene", response_model=ApiResponse[JobRead], status_code=201)
def create_blender_test_scene(project_id: str, data: BlenderTestSceneRequest, session: Session = Depends(get_session)) -> ApiResponse[JobRead]:
    job = BlenderIntegrationService(session).run_test_scene(project_id, data)
    return ApiResponse(data=JobRead.model_validate(job))


@app.get("/api/v1/blender/jobs/{job_id}/logs", response_model=ApiResponse[dict[str, str | None]])
def get_blender_job_logs(job_id: str, session: Session = Depends(get_session)) -> ApiResponse[dict[str, str | None]]:
    return ApiResponse(data=BlenderIntegrationService(session).job_logs(job_id))


@app.put("/api/v1/providers/{provider_key}", response_model=ApiResponse[ProviderRead])
def configure_provider(provider_key: str, data: ProviderUpdate, session: Session = Depends(get_session)) -> ApiResponse[ProviderRead]:
    configured = provider_registry.configure(session, provider_key, data.enabled, data.base_url, data.timeout_seconds, data.executable_path)
    return ApiResponse(data=ProviderRead(**configured))


def _story_detail(story: Story, version) -> StoryDetailRead:
    return StoryDetailRead(id=story.id, project_id=story.project_id, episode_id=story.episode_id, title=story.title, current_version=story.current_version, created_at=story.created_at, updated_at=story.updated_at, version=StoryVersionRead.model_validate(version))


@app.get("/api/v1/projects/{project_id}/stories", response_model=ApiResponse[list[StoryRead]])
def list_stories(project_id: str, session: Session = Depends(get_session)) -> ApiResponse[list[StoryRead]]:
    return ApiResponse(data=[StoryRead.model_validate(item) for item in StoryService(session).list(project_id)])


@app.post("/api/v1/projects/{project_id}/stories/generate", response_model=ApiResponse[StoryDetailRead], status_code=201)
def generate_story(project_id: str, data: StoryGenerateRequest, session: Session = Depends(get_session)) -> ApiResponse[StoryDetailRead]:
    story, version = StoryService(session).generate(project_id, data)
    return ApiResponse(data=_story_detail(story, version))


@app.get("/api/v1/stories/{story_id}", response_model=ApiResponse[StoryDetailRead])
def get_story(story_id: str, session: Session = Depends(get_session)) -> ApiResponse[StoryDetailRead]:
    story, version = StoryService(session).get(story_id)
    return ApiResponse(data=_story_detail(story, version))


@app.get("/api/v1/stories/{story_id}/versions", response_model=ApiResponse[list[StoryVersionRead]])
def list_story_versions(story_id: str, session: Session = Depends(get_session)) -> ApiResponse[list[StoryVersionRead]]:
    return ApiResponse(data=[StoryVersionRead.model_validate(item) for item in StoryService(session).versions(story_id)])


@app.get("/api/v1/stories/{story_id}/versions/{version_id}", response_model=ApiResponse[StoryVersionRead])
def get_story_version(story_id: str, version_id: str, session: Session = Depends(get_session)) -> ApiResponse[StoryVersionRead]:
    _story, version = StoryService(session).get_version(story_id, version_id)
    return ApiResponse(data=StoryVersionRead.model_validate(version))


@app.patch("/api/v1/stories/{story_id}/sections", response_model=ApiResponse[StoryDetailRead])
def edit_story_section(story_id: str, data: StoryEditRequest, session: Session = Depends(get_session)) -> ApiResponse[StoryDetailRead]:
    story, version = StoryService(session).edit(story_id, data)
    return ApiResponse(data=_story_detail(story, version))


@app.post("/api/v1/stories/{story_id}/sections/{section}/regenerate", response_model=ApiResponse[StoryDetailRead])
def regenerate_story_section(story_id: str, section: str, data: StoryRegenerateRequest, session: Session = Depends(get_session)) -> ApiResponse[StoryDetailRead]:
    story, version = StoryService(session).regenerate(story_id, section, data.model, data.timeout_seconds)
    return ApiResponse(data=_story_detail(story, version))


@app.post("/api/v1/stories/{story_id}/versions/{version_id}/approval", response_model=ApiResponse[ApprovalRead], status_code=201)
def request_story_approval(story_id: str, version_id: str, session: Session = Depends(get_session)) -> ApiResponse[ApprovalRead]:
    story, version = StoryService(session).get_version(story_id, version_id)
    session.commit()
    approval = ApprovalService(session).create(ApprovalCreate(story_version_id=version.id, artifact_type="story_package", episode_id=story.episode_id))
    return ApiResponse(data=ApprovalRead.model_validate(approval))


@app.get("/api/v1/stories/{story_id}/versions/{version_id}/export")
def export_story_version(story_id: str, version_id: str, format: str = Query(default="markdown", pattern="^(markdown|html)$"), session: Session = Depends(get_session)) -> Response:
    story, version = StoryService(session).get_version(story_id, version_id)
    approved = session.scalar(select(Approval.id).where(Approval.story_version_id == version.id, Approval.decision == "approved"))
    if not approved:
        raise HTTPException(status_code=409, detail="Request and receive approval for this exact story version before exporting it.")
    if format == "html":
        body = story_html(story.title, version.content, version.version_number, str(version.input_data.get("language", "und")))
        extension, media_type = "html", "text/html"
    else:
        body = story_markdown(story.title, version.content, version.version_number)
        extension, media_type = "md", "text/markdown"
    return Response(content=body, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="storyforge-story-v{version.version_number}.{extension}"'})


@app.get("/api/v1/episodes/{episode_id}/storyboard", response_model=ApiResponse[StoryboardRead])
def get_episode_storyboard(episode_id: str, session: Session = Depends(get_session)) -> ApiResponse[StoryboardRead]:
    return ApiResponse(data=StoryboardService(session).get(episode_id))


@app.post("/api/v1/episodes/{episode_id}/storyboard/generate", response_model=ApiResponse[StoryboardRead])
def generate_episode_storyboard(episode_id: str, data: GenerateStoryboardRequest, session: Session = Depends(get_session)) -> ApiResponse[StoryboardRead]:
    return ApiResponse(data=StoryboardService(session).generate(episode_id, data))


@app.get("/api/v1/storyboards/{storyboard_id}/versions", response_model=ApiResponse[list[StoryboardVersionRead]])
def list_storyboard_versions(storyboard_id: str, session: Session = Depends(get_session)) -> ApiResponse[list[StoryboardVersionRead]]:
    return ApiResponse(data=StoryboardService(session).versions(storyboard_id))


@app.get("/api/v1/storyboards/{storyboard_id}/versions/{version_id}", response_model=ApiResponse[StoryboardVersionRead])
def get_storyboard_version(storyboard_id: str, version_id: str, session: Session = Depends(get_session)) -> ApiResponse[StoryboardVersionRead]:
    return ApiResponse(data=StoryboardService(session).version(storyboard_id, version_id))


@app.post("/api/v1/episodes/{episode_id}/scenes", response_model=ApiResponse[StoryboardRead], status_code=201)
def create_storyboard_scene(episode_id: str, data: SceneCreate, session: Session = Depends(get_session)) -> ApiResponse[StoryboardRead]:
    return ApiResponse(data=StoryboardService(session).create_scene(episode_id, data))


@app.post("/api/v1/episodes/{episode_id}/scenes/reorder", response_model=ApiResponse[StoryboardRead])
def reorder_storyboard_scenes(episode_id: str, data: ReorderRequest, session: Session = Depends(get_session)) -> ApiResponse[StoryboardRead]:
    return ApiResponse(data=StoryboardService(session).reorder_scenes(episode_id, data.ordered_ids))


@app.patch("/api/v1/scenes/{scene_id}", response_model=ApiResponse[StoryboardRead])
def update_storyboard_scene(scene_id: str, data: SceneUpdate, session: Session = Depends(get_session)) -> ApiResponse[StoryboardRead]:
    return ApiResponse(data=StoryboardService(session).update_scene(scene_id, data))


@app.delete("/api/v1/scenes/{scene_id}", response_model=ApiResponse[StoryboardRead])
def delete_storyboard_scene(scene_id: str, session: Session = Depends(get_session)) -> ApiResponse[StoryboardRead]:
    return ApiResponse(data=StoryboardService(session).delete_scene(scene_id))


@app.post("/api/v1/scenes/{scene_id}/shots", response_model=ApiResponse[StoryboardRead], status_code=201)
def create_storyboard_shot(scene_id: str, data: ShotCreate, session: Session = Depends(get_session)) -> ApiResponse[StoryboardRead]:
    return ApiResponse(data=StoryboardService(session).create_shot(scene_id, data))


@app.post("/api/v1/scenes/{scene_id}/shots/reorder", response_model=ApiResponse[StoryboardRead])
def reorder_storyboard_shots(scene_id: str, data: ReorderRequest, session: Session = Depends(get_session)) -> ApiResponse[StoryboardRead]:
    return ApiResponse(data=StoryboardService(session).reorder_shots(scene_id, data.ordered_ids))


@app.patch("/api/v1/shots/{shot_id}", response_model=ApiResponse[StoryboardRead])
def update_storyboard_shot(shot_id: str, data: ShotUpdate, session: Session = Depends(get_session)) -> ApiResponse[StoryboardRead]:
    return ApiResponse(data=StoryboardService(session).update_shot(shot_id, data))


@app.delete("/api/v1/shots/{shot_id}", response_model=ApiResponse[StoryboardRead])
def delete_storyboard_shot(shot_id: str, session: Session = Depends(get_session)) -> ApiResponse[StoryboardRead]:
    return ApiResponse(data=StoryboardService(session).delete_shot(shot_id))


@app.post("/api/v1/storyboards/{storyboard_id}/versions/{version_id}/approval", response_model=ApiResponse[ApprovalRead], status_code=201)
def request_storyboard_approval(storyboard_id: str, version_id: str, session: Session = Depends(get_session)) -> ApiResponse[ApprovalRead]:
    service = StoryboardService(session)
    board = service._board(storyboard_id)
    version = service.version(storyboard_id, version_id)
    if service._source_info(board)[1]:
        raise HTTPException(status_code=409, detail="This storyboard is stale against its source screenplay and must be regenerated before approval.")
    session.commit()
    approval = ApprovalService(session).create(ApprovalCreate(storyboard_version_id=version.id, artifact_type="storyboard", episode_id=board.episode_id))
    return ApiResponse(data=ApprovalRead.model_validate(approval))


@app.get("/api/v1/projects/{project_id}/characters", response_model=ApiResponse[list[CharacterRead]])
def list_characters(project_id: str, session: Session = Depends(get_session)) -> ApiResponse[list[CharacterRead]]:
    return ApiResponse(data=CreativeStudioService(session).list_characters(project_id))


@app.post("/api/v1/projects/{project_id}/characters", response_model=ApiResponse[CharacterRead], status_code=201)
def create_character(project_id: str, data: CharacterCreate, session: Session = Depends(get_session)) -> ApiResponse[CharacterRead]:
    return ApiResponse(data=CreativeStudioService(session).create_character(project_id, data))


@app.get("/api/v1/characters/{character_id}", response_model=ApiResponse[CharacterRead])
def get_character(character_id: str, session: Session = Depends(get_session)) -> ApiResponse[CharacterRead]:
    return ApiResponse(data=CreativeStudioService(session).get_character(character_id))


@app.patch("/api/v1/characters/{character_id}", response_model=ApiResponse[CharacterRead])
def update_character(character_id: str, data: CharacterUpdate, session: Session = Depends(get_session)) -> ApiResponse[CharacterRead]:
    return ApiResponse(data=CreativeStudioService(session).update_character(character_id, data))


@app.get("/api/v1/characters/{character_id}/versions", response_model=ApiResponse[list[CharacterVersionRead]])
def list_character_versions(character_id: str, session: Session = Depends(get_session)) -> ApiResponse[list[CharacterVersionRead]]:
    return ApiResponse(data=CreativeStudioService(session).character_versions(character_id))


@app.put("/api/v1/characters/{character_id}/voice-assignment", response_model=ApiResponse[CharacterRead])
def assign_character_voice(character_id: str, data: CharacterVoiceAssignment, session: Session = Depends(get_session)) -> ApiResponse[CharacterRead]:
    return ApiResponse(data=CreativeStudioService(session).assign_character_voice(character_id, data.voice_profile_id))


@app.get("/api/v1/projects/{project_id}/voice-profiles", response_model=ApiResponse[list[VoiceProfileRead]])
def list_voice_profiles(project_id: str, session: Session = Depends(get_session)) -> ApiResponse[list[VoiceProfileRead]]:
    return ApiResponse(data=VoiceStudioService(session).list_profiles(project_id))


@app.post("/api/v1/projects/{project_id}/voice-profiles", response_model=ApiResponse[VoiceProfileRead], status_code=201)
def create_voice_profile(project_id: str, data: VoiceProfileCreate, session: Session = Depends(get_session)) -> ApiResponse[VoiceProfileRead]:
    return ApiResponse(data=VoiceStudioService(session).create_profile(project_id, data))


@app.get("/api/v1/projects/{project_id}/audio/takes", response_model=ApiResponse[list[AudioTakeRead]])
def list_audio_takes(project_id: str, limit: int = Query(default=50, ge=1, le=100), session: Session = Depends(get_session)) -> ApiResponse[list[AudioTakeRead]]:
    return ApiResponse(data=VoiceStudioService(session).list_takes(project_id, limit))


@app.post("/api/v1/projects/{project_id}/audio/generate", response_model=ApiResponse[AudioGenerationRead], status_code=201)
def generate_project_audio(project_id: str, data: AudioGenerateRequest, session: Session = Depends(get_session)) -> ApiResponse[AudioGenerationRead]:
    job, take = VoiceStudioService(session).generate(project_id, data)
    result = AudioGenerationRead(job_id=job.id, job_status=job.status,
        take=VoiceStudioService(session)._take_read(take) if take else None,
        error_message=job.error_message)
    return ApiResponse(data=result)


@app.post("/api/v1/characters/{character_id}/costumes", response_model=ApiResponse[CostumeRead], status_code=201)
def create_costume(character_id: str, data: CostumeCreate, session: Session = Depends(get_session)) -> ApiResponse[CostumeRead]:
    return ApiResponse(data=CreativeStudioService(session).create_costume(character_id, data))


@app.patch("/api/v1/costumes/{costume_id}", response_model=ApiResponse[CostumeRead])
def update_costume(costume_id: str, data: CostumeUpdate, session: Session = Depends(get_session)) -> ApiResponse[CostumeRead]:
    return ApiResponse(data=CreativeStudioService(session).update_costume(costume_id, data))


@app.get("/api/v1/costumes/{costume_id}/versions", response_model=ApiResponse[list[CostumeVersionRead]])
def list_costume_versions(costume_id: str, session: Session = Depends(get_session)) -> ApiResponse[list[CostumeVersionRead]]:
    service = CreativeStudioService(session)
    owner, _version = service._version("costume", costume_id)
    return ApiResponse(data=[CostumeVersionRead(id=v.id, costume_id=v.costume_id, version_number=v.version_number, profile=v.profile, created_at=v.created_at) for v in session.scalars(select(CostumeVersion).where(CostumeVersion.costume_id == owner.id).order_by(CostumeVersion.version_number.desc()))])


@app.get("/api/v1/projects/{project_id}/locations", response_model=ApiResponse[list[LocationRead]])
def list_locations(project_id: str, session: Session = Depends(get_session)) -> ApiResponse[list[LocationRead]]:
    return ApiResponse(data=CreativeStudioService(session).list_locations(project_id))


@app.post("/api/v1/projects/{project_id}/locations", response_model=ApiResponse[LocationRead], status_code=201)
def create_location(project_id: str, data: LocationCreate, session: Session = Depends(get_session)) -> ApiResponse[LocationRead]:
    return ApiResponse(data=CreativeStudioService(session).create_location(project_id, data))


@app.get("/api/v1/locations/{location_id}", response_model=ApiResponse[LocationRead])
def get_location(location_id: str, session: Session = Depends(get_session)) -> ApiResponse[LocationRead]:
    return ApiResponse(data=CreativeStudioService(session).get_location(location_id))


@app.patch("/api/v1/locations/{location_id}", response_model=ApiResponse[LocationRead])
def update_location(location_id: str, data: LocationUpdate, session: Session = Depends(get_session)) -> ApiResponse[LocationRead]:
    return ApiResponse(data=CreativeStudioService(session).update_location(location_id, data))


@app.get("/api/v1/locations/{location_id}/versions", response_model=ApiResponse[list[LocationVersionRead]])
def list_location_versions(location_id: str, session: Session = Depends(get_session)) -> ApiResponse[list[LocationVersionRead]]:
    return ApiResponse(data=CreativeStudioService(session).location_versions(location_id))


@app.get("/api/v1/creative-assets/{owner_type}/{owner_id}", response_model=ApiResponse[list[CreativeAssetAssignmentRead]])
def list_creative_assets(owner_type: str, owner_id: str, version_id: str | None = None, session: Session = Depends(get_session)) -> ApiResponse[list[CreativeAssetAssignmentRead]]:
    return ApiResponse(data=CreativeStudioService(session).list_assignments(owner_type, owner_id, version_id))


@app.post("/api/v1/creative-assets", response_model=ApiResponse[CreativeAssetAssignmentRead], status_code=201)
def assign_creative_asset(data: AssetAssignmentCreate, session: Session = Depends(get_session)) -> ApiResponse[CreativeAssetAssignmentRead]:
    return ApiResponse(data=CreativeStudioService(session).add_assignment(data))


@app.delete("/api/v1/creative-assets/{assignment_id}", status_code=204)
def unassign_creative_asset(assignment_id: str, session: Session = Depends(get_session)) -> Response:
    CreativeStudioService(session).remove_assignment(assignment_id)
    return Response(status_code=204)


@app.get("/api/v1/creative/{owner_type}/{owner_id}/dependencies", response_model=ApiResponse[list[CreativeDependencyRead]])
def list_creative_dependencies(owner_type: str, owner_id: str, session: Session = Depends(get_session)) -> ApiResponse[list[CreativeDependencyRead]]:
    return ApiResponse(data=CreativeStudioService(session).list_dependencies(owner_type, owner_id))


@app.post("/api/v1/creative/dependencies", response_model=ApiResponse[CreativeDependencyRead], status_code=201)
def create_creative_dependency(data: CreativeDependencyCreate, session: Session = Depends(get_session)) -> ApiResponse[CreativeDependencyRead]:
    return ApiResponse(data=CreativeStudioService(session).add_dependency(data))


@app.delete("/api/v1/creative/dependencies/{dependency_id}", status_code=204)
def delete_creative_dependency(dependency_id: str, session: Session = Depends(get_session)) -> Response:
    CreativeStudioService(session).remove_dependency(dependency_id)
    return Response(status_code=204)


@app.post("/api/v1/creative/{owner_type}/{owner_id}/versions/{version_id}/approval", response_model=ApiResponse[ApprovalRead], status_code=201)
def request_creative_approval(owner_type: str, owner_id: str, version_id: str, session: Session = Depends(get_session)) -> ApiResponse[ApprovalRead]:
    field_by_type = {"character": "character_version_id", "location": "location_version_id", "costume": "costume_version_id"}
    field = field_by_type.get(owner_type)
    if not field:
        raise HTTPException(status_code=422, detail="Approval is only supported for character, costume, and location versions.")
    owner, version = CreativeStudioService(session)._version(owner_type, owner_id, version_id)
    if owner.current_version != version.version_number:
        raise HTTPException(status_code=409, detail="Request approval for the current profile version.")
    session.commit()
    approval = ApprovalService(session).create(ApprovalCreate(**{field: version.id, "artifact_type": f"{owner_type}_profile"}))
    return ApiResponse(data=ApprovalRead.model_validate(approval))


@app.get("/api/v1/jobs", response_model=ApiResponse[list[JobRead]])
def recent_jobs(status: str | None = Query(default=None, pattern="^(queued|running|completed|failed|cancelled|needs_review|interrupted)$"), limit: int = Query(default=50, ge=1, le=200), session: Session = Depends(get_session)) -> ApiResponse[list[JobRead]]:
    jobs = JobQueueService(session).list(status, limit)
    return ApiResponse(data=[JobRead.model_validate(job) for job in jobs])


@app.post("/api/v1/jobs", response_model=ApiResponse[JobRead], status_code=201)
def create_job(data: JobCreate, session: Session = Depends(get_session)) -> ApiResponse[JobRead]:
    if data.provider_key:
        provider_registry.require_available(session, data.provider_key)
        data = data.model_copy(update={"input_data": {**data.input_data, "provider_key": data.provider_key}})
    job, _created = JobQueueService(session).create(data)
    return ApiResponse(data=JobRead.model_validate(job))


@app.get("/api/v1/jobs/{job_id}", response_model=ApiResponse[JobRead])
def get_job(job_id: str, session: Session = Depends(get_session)) -> ApiResponse[JobRead]:
    return ApiResponse(data=JobRead.model_validate(JobQueueService(session).get(job_id)))


@app.get("/api/v1/jobs/{job_id}/events", response_model=ApiResponse[list[JobEventRead]])
def get_job_events(job_id: str, session: Session = Depends(get_session)) -> ApiResponse[list[JobEventRead]]:
    events = JobQueueService(session).events(job_id)
    return ApiResponse(data=[JobEventRead.model_validate(event) for event in events])


@app.post("/api/v1/jobs/claim", response_model=ApiResponse[JobClaimRead | None])
def claim_job(data: JobClaimRequest, session: Session = Depends(get_session)) -> ApiResponse[JobClaimRead | None]:
    job = JobQueueService(session).claim_next(data.worker_id)
    return ApiResponse(data=JobClaimRead.model_validate(job) if job else None)


@app.post("/api/v1/jobs/{job_id}/heartbeat", response_model=ApiResponse[JobRead])
def heartbeat_job(job_id: str, data: JobProgressRequest, session: Session = Depends(get_session)) -> ApiResponse[JobRead]:
    job = JobQueueService(session).heartbeat(job_id, data.worker_id, data.lease_token, data.progress, data.message)
    return ApiResponse(data=JobRead.model_validate(job))


@app.post("/api/v1/jobs/{job_id}/complete", response_model=ApiResponse[JobRead])
def complete_job(job_id: str, data: JobCompleteRequest, session: Session = Depends(get_session)) -> ApiResponse[JobRead]:
    job = JobQueueService(session).complete(job_id, data.worker_id, data.lease_token, data.output_data)
    return ApiResponse(data=JobRead.model_validate(job))


@app.post("/api/v1/jobs/{job_id}/fail", response_model=ApiResponse[JobRead])
def fail_job(job_id: str, data: JobFailureRequest, session: Session = Depends(get_session)) -> ApiResponse[JobRead]:
    job = JobQueueService(session).fail(job_id, data.worker_id, data.lease_token, data.error_message, data.error_details)
    return ApiResponse(data=JobRead.model_validate(job))


@app.post("/api/v1/jobs/{job_id}/cancel", response_model=ApiResponse[JobRead])
def cancel_job(job_id: str, data: JobRetryRequest, session: Session = Depends(get_session)) -> ApiResponse[JobRead]:
    job = JobQueueService(session).cancel(job_id, data.reason)
    return ApiResponse(data=JobRead.model_validate(job))


@app.post("/api/v1/jobs/{job_id}/retry", response_model=ApiResponse[JobRead])
def retry_job(job_id: str, data: JobRetryRequest, session: Session = Depends(get_session)) -> ApiResponse[JobRead]:
    job = JobQueueService(session).retry(job_id, data.reason)
    return ApiResponse(data=JobRead.model_validate(job))


@app.post("/api/v1/jobs/maintenance", response_model=ApiResponse[dict[str, int]])
def process_job_timeouts(session: Session = Depends(get_session)) -> ApiResponse[dict[str, int]]:
    return ApiResponse(data={"timed_out": JobQueueService(session).expire_timeouts()})


@app.get("/api/v1/approvals", response_model=ApiResponse[list[ApprovalRead]])
def list_approvals(status: str | None = Query(default=None, pattern="^(pending|approved|rejected|revision_requested|stale)$"), project_id: str | None = None, limit: int = Query(default=100, ge=1, le=500), session: Session = Depends(get_session)) -> ApiResponse[list[ApprovalRead]]:
    approvals = ApprovalService(session).list(status, project_id, limit)
    return ApiResponse(data=[ApprovalRead.model_validate(approval) for approval in approvals])


@app.post("/api/v1/approvals", response_model=ApiResponse[ApprovalRead], status_code=201)
def create_approval(data: ApprovalCreate, session: Session = Depends(get_session)) -> ApiResponse[ApprovalRead]:
    approval = ApprovalService(session).create(data)
    return ApiResponse(data=ApprovalRead.model_validate(approval))


@app.post("/api/v1/approvals/{approval_id}/decision", response_model=ApiResponse[ApprovalRead])
def decide_approval(approval_id: str, data: ApprovalDecisionRequest, session: Session = Depends(get_session)) -> ApiResponse[ApprovalRead]:
    approval = ApprovalService(session).decide(approval_id, data)
    return ApiResponse(data=ApprovalRead.model_validate(approval))


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled API error path=%s", request.url.path, exc_info=exc)
    return JSONResponse(status_code=500, content=ErrorResponse(error={"code": "internal_error", "message": "An unexpected server error occurred."}).model_dump())


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
    code = {404: "not_found", 401: "unauthorized", 403: "forbidden"}.get(exc.status_code, "http_error")
    return JSONResponse(status_code=exc.status_code, content=ErrorResponse(error={"code": code, "message": str(exc.detail)}).model_dump())


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [{key: value for key, value in error.items() if key not in {"ctx", "input"}} for error in exc.errors()]
    return JSONResponse(status_code=422, content=ErrorResponse(error={"code": "validation_error", "message": "Request validation failed.", "details": {"errors": errors}}).model_dump())
