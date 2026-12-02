from __future__ import annotations

import json
import os
import struct
import subprocess
import uuid
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .jobs import JobQueueService
from .models import Asset, AssetVersion, Job, Project
from .providers import BlenderAdapter, provider_registry
from .schemas import JobCreate
from .settings import Settings, settings
from .storage import AssetStorageService
from .blender_schemas import BlenderTestSceneRequest


IMPORT_FORMATS = {".blend", ".glb", ".gltf", ".fbx", ".obj"}
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class BlenderIntegrationService:
    """Run only StoryForge-owned Blender scripts and structured JSON contracts."""

    def __init__(self, session: Session, configuration: Settings = settings):
        self.session = session
        self.configuration = configuration
        self.queue = JobQueueService(session)

    def health(self) -> dict:
        return provider_registry.check(self.session, "blender")

    def _safe_job_directory(self, project_id: str, job_id: str) -> Path:
        root = self.configuration.projects_directory.resolve()
        candidate = (root / project_id / "blender" / "jobs" / job_id).resolve()
        if not candidate.is_relative_to(root):
            raise HTTPException(status_code=422, detail="Blender job directory escaped the configured projects directory.")
        return candidate

    def _resolve_asset_imports(self, project_id: str, request: BlenderTestSceneRequest) -> list[dict]:
        result = []
        seen: set[str] = set()
        storage = AssetStorageService(self.session, self.configuration)
        for item in request.asset_imports:
            if item.asset_version_id in seen:
                raise HTTPException(status_code=422, detail="An asset version may only be imported once per Blender job.")
            seen.add(item.asset_version_id)
            version = self.session.get(AssetVersion, item.asset_version_id)
            asset = self.session.get(Asset, version.asset_id) if version else None
            if version is None or asset is None or asset.project_id != project_id:
                raise HTTPException(status_code=422, detail="Blender imports must reference an asset version in the selected project.")
            source = storage.safe_asset_path(asset, version.relative_path)
            if not source.is_file() or source.stat().st_size != version.size_bytes:
                raise HTTPException(status_code=409, detail=f"Registered Blender source asset is missing or has changed: {asset.original_filename}")
            extension = Path(version.original_filename).suffix.lower()
            if extension not in IMPORT_FORMATS:
                raise HTTPException(status_code=422, detail=f"Blender cannot import the registered format {extension or '(no extension)'}.")
            result.append({"source_path": str(source), "extension": extension, "role": item.role, "display_name": item.display_name})
        return result

    @staticmethod
    def _tail(path: Path, limit: int = 64000) -> str:
        try:
            with path.open("rb") as stream:
                stream.seek(max(0, path.stat().st_size - limit))
                return stream.read(limit).decode("utf-8", errors="replace")
        except OSError:
            return ""

    @staticmethod
    def _validate_outputs(output_dir: Path, blend_path: Path, preview_path: Path, result_path: Path, width: int, height: int) -> dict:
        for path in (blend_path, preview_path, result_path):
            if not path.is_file() or path.stat().st_size <= 0 or not path.resolve().is_relative_to(output_dir.resolve()):
                raise RuntimeError(f"Blender output is missing, empty, or outside its job directory: {path.name}")
        with blend_path.open("rb") as stream:
            blend_header = stream.read(7)
        if blend_header != b"BLENDER":
            raise RuntimeError("Blender project output does not have a valid .blend header.")
        with preview_path.open("rb") as stream:
            header = stream.read(24)
        if len(header) < 24 or header[:8] != PNG_SIGNATURE or header[12:16] != b"IHDR":
            raise RuntimeError("Blender preview is not a valid PNG image.")
        actual_width, actual_height = struct.unpack(">II", header[16:24])
        if actual_width != width or actual_height != height:
            raise RuntimeError("Blender preview dimensions do not match the requested dimensions.")
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if not isinstance(result, dict) or result.get("schema_version") != 1 or result.get("status") != "completed":
            raise RuntimeError("Blender result manifest is invalid or reports a failed run.")
        if Path(result.get("blend_path", "")).resolve() != blend_path.resolve() or Path(result.get("preview_path", "")).resolve() != preview_path.resolve():
            raise RuntimeError("Blender result manifest points to unexpected output paths.")
        return result

    def run_test_scene(self, project_id: str, request: BlenderTestSceneRequest) -> Job:
        project = self.session.get(Project, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        health = provider_registry.require_available(self.session, "blender")
        configured = health.get("executable_path")
        executable = BlenderAdapter.discover(configured)
        if executable is None:
            raise HTTPException(status_code=503, detail="Blender is no longer available at the detected executable path.")
        imports = self._resolve_asset_imports(project_id, request)
        # Finish the read transaction opened by project/provider/asset checks
        # before the queue service starts its explicit transaction blocks.
        self.session.commit()
        job_id = str(uuid.uuid4())
        job_input = {"template": request.template, "width": request.width, "height": request.height,
            "asset_import_ids": [item.asset_version_id for item in request.asset_imports], "job_directory": job_id}
        job, created = self.queue.create(JobCreate(project_id=project_id, kind="blender_test_scene", provider_key="blender",
            input_data=job_input, idempotency_key=f"blender:{job_id}", max_attempts=1, timeout_seconds=request.timeout_seconds, retry_delay_seconds=0))
        if not created:
            return job
        worker_id = f"blender-runner:{job.id}"
        job = self.queue.claim_specific(job.id, worker_id)
        lease_token = job.lease_token
        if not lease_token:
            raise RuntimeError("Claimed Blender job has no lease token.")
        output_dir = self._safe_job_directory(project_id, job.id)
        blend_path = output_dir / "storyforge_scene.blend"
        preview_path = output_dir / "preview.png"
        result_path = output_dir / "result.json"
        stdout_path, stderr_path = output_dir / "blender.stdout.log", output_dir / "blender.stderr.log"
        contract_path = output_dir / "contract.json"
        contract = {"schema_version": 1, "template": request.template, "output_dir": str(output_dir.resolve()),
            "blend_path": str(blend_path.resolve()), "preview_path": str(preview_path.resolve()),
            "width": request.width, "height": request.height, "asset_imports": imports}
        script_path = Path(__file__).resolve().parent / "blender_scripts" / "run_scene.py"
        if not script_path.is_file():
            self.queue.fail(job.id, worker_id, lease_token, "Trusted StoryForge Blender script is missing.", {"script_path": str(script_path)})
            return self.queue.get(job.id)
        try:
            output_dir.mkdir(parents=True, exist_ok=False)
            contract_path.write_text(json.dumps(contract, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            self.queue.heartbeat(job.id, worker_id, lease_token, 5, "Launching detected Blender with the trusted StoryForge runner.")
            argv = [str(executable), "--background", "--factory-startup", "--disable-autoexec", "--threads", "2",
                "--python-exit-code", "1", "--python", str(script_path), "--", str(contract_path)]
            with stdout_path.open("wb") as stdout_stream, stderr_path.open("wb") as stderr_stream:
                process = subprocess.Popen(argv, cwd=str(output_dir), stdout=stdout_stream, stderr=stderr_stream, shell=False, env=os.environ.copy())
                try:
                    return_code = process.wait(timeout=request.timeout_seconds)
                except subprocess.TimeoutExpired as exc:
                    process.kill()
                    process.wait(timeout=15)
                    raise TimeoutError(f"Blender exceeded the {request.timeout_seconds}-second job timeout.") from exc
            stdout_tail, stderr_tail = self._tail(stdout_path), self._tail(stderr_path)
            if return_code != 0:
                raise RuntimeError(f"Blender exited with code {return_code}. {stderr_tail[-2000:] or stdout_tail[-2000:]}")
            manifest = self._validate_outputs(output_dir, blend_path, preview_path, result_path, request.width, request.height)
            self.queue.heartbeat(job.id, worker_id, lease_token, 80, "Blender outputs validated; registering project assets.")
            self.session.commit()
            storage = AssetStorageService(self.session, self.configuration)
            blend_asset = storage.import_asset(project_id, f"storyforge-scene-{job.id[:8]}.blend", "application/octet-stream", blend_path)
            preview_asset = storage.import_asset(project_id, f"storyforge-preview-{job.id[:8]}.png", "image/png", preview_path)
            blend_version = self.session.scalar(select(AssetVersion).where(AssetVersion.asset_id == blend_asset.id, AssetVersion.version_number == blend_asset.current_version))
            preview_version = self.session.scalar(select(AssetVersion).where(AssetVersion.asset_id == preview_asset.id, AssetVersion.version_number == preview_asset.current_version))
            if blend_version is None or preview_version is None:
                raise RuntimeError("Generated Blender files were stored without asset version metadata.")
            self.session.commit()
            output_data = {"result": {"template": request.template, "blender_version": manifest.get("blender_version"),
                "blend_asset_id": blend_asset.id, "blend_asset_version_id": blend_version.id,
                "preview_asset_id": preview_asset.id, "preview_asset_version_id": preview_version.id,
                "resolution": [request.width, request.height], "scene_count": manifest.get("scene_count"),
                "object_count": manifest.get("object_count"), "imports": manifest.get("imports", []),
                "job_directory": str(output_dir), "stdout_log": str(stdout_path), "stderr_log": str(stderr_path),
                "contract": str(contract_path), "manifest": str(result_path)},
                "artifacts": [{"asset_version_id": blend_version.id, "artifact_type": "blender_scene"}, {"asset_version_id": preview_version.id, "artifact_type": "blender_preview"}]}
            return self.queue.complete(job.id, worker_id, lease_token, output_data)
        except (OSError, RuntimeError, TimeoutError, subprocess.SubprocessError, ValueError, json.JSONDecodeError) as exc:
            self.session.rollback()
            stdout_tail, stderr_tail = self._tail(stdout_path), self._tail(stderr_path)
            details = {"exception_type": type(exc).__name__, "stdout_log": str(stdout_path), "stderr_log": str(stderr_path),
                "stdout_tail": stdout_tail[-12000:], "stderr_tail": stderr_tail[-12000:], "job_directory": str(output_dir)}
            try:
                self.queue.fail(job.id, worker_id, lease_token, str(exc)[:10000] or type(exc).__name__, details)
            except HTTPException:
                pass
            return self.queue.get(job.id)

    def job_logs(self, job_id: str) -> dict[str, str | None]:
        job = self.queue.get(job_id)
        if job.kind != "blender_test_scene":
            raise HTTPException(status_code=404, detail="Blender job not found.")
        root = self.configuration.projects_directory.resolve()
        source = job.output_data.get("result", {}) if job.output_data else job.error_details or {}
        output = {}
        for key in ("stdout_log", "stderr_log"):
            raw = source.get(key)
            if not isinstance(raw, str):
                output[key] = None
                continue
            path = Path(raw).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                output[key] = None
                continue
            output[key] = self._tail(path, 64000)
        return output
