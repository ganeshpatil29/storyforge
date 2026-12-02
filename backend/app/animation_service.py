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

from .animation_schemas import AnimationSceneWrite
from .blender_service import BlenderIntegrationService, PNG_SIGNATURE
from .jobs import JobQueueService
from .models import AnimationScene, AnimationSceneVersion, Asset, AssetVersion, Job, Project
from .providers import BlenderAdapter, provider_registry
from .schemas import JobCreate
from .settings import Settings, settings
from .storage import AssetStorageService

ANIMATABLE_FORMATS = {".blend", ".glb", ".gltf", ".fbx", ".obj"}


class AnimationService:
    """Versioned scene data and trusted, contract-driven Blender renders."""

    def __init__(self, session: Session, configuration: Settings = settings):
        self.session = session
        self.configuration = configuration

    def _asset_version(self, project_id: str, version_id: str) -> tuple[Asset, AssetVersion, Path]:
        version = self.session.get(AssetVersion, version_id)
        asset = self.session.get(Asset, version.asset_id) if version else None
        if asset is None or asset.project_id != project_id:
            raise HTTPException(status_code=422, detail="Animation assets must be registered in the selected project.")
        extension = Path(version.original_filename).suffix.lower()
        if asset.asset_type not in {"model_3d", "blender"} or extension not in ANIMATABLE_FORMATS:
            raise HTTPException(status_code=422, detail=f"Animation requires a supported registered 3D asset; {extension or 'this file'} is not one.")
        storage = AssetStorageService(self.session, self.configuration)
        path = storage.safe_asset_path(asset, version.relative_path)
        integrity = storage.verify(asset, version.version_number)
        if not integrity["valid"] or not path.is_file():
            raise HTTPException(status_code=409, detail=f"Animation source asset failed integrity validation: {asset.original_filename}")
        return asset, version, path

    def _snapshot(self, scene: AnimationScene, version_number: int | None = None) -> dict:
        return {"scene_id": scene.id, "project_id": scene.project_id, "episode_id": scene.episode_id,
            "title": scene.title, "character_asset_version_id": scene.character_asset_version_id,
            "location_asset_version_id": scene.location_asset_version_id,
            "version_number": version_number or scene.current_version, **scene.scene_config}

    def _read(self, scene: AnimationScene) -> dict:
        return {"id": scene.id, "project_id": scene.project_id, "episode_id": scene.episode_id,
            "title": scene.title, "character_asset_version_id": scene.character_asset_version_id,
            "location_asset_version_id": scene.location_asset_version_id, "current_version": scene.current_version,
            "config": scene.scene_config, "created_at": scene.created_at.isoformat(), "updated_at": scene.updated_at.isoformat()}

    def list_scenes(self, project_id: str) -> list[dict]:
        if self.session.get(Project, project_id) is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        return [self._read(item) for item in self.session.scalars(select(AnimationScene).where(AnimationScene.project_id == project_id).order_by(AnimationScene.updated_at.desc()))]

    def get_scene(self, scene_id: str) -> AnimationScene:
        scene = self.session.get(AnimationScene, scene_id)
        if scene is None:
            raise HTTPException(status_code=404, detail="Animation scene not found.")
        return scene

    def create_scene(self, project_id: str, data: AnimationSceneWrite) -> dict:
        if self.session.get(Project, project_id) is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        if data.episode_id:
            from .models import Episode
            episode = self.session.get(Episode, data.episode_id)
            if episode is None or episode.project_id != project_id:
                raise HTTPException(status_code=422, detail="Episode must belong to the selected project.")
        self._asset_version(project_id, data.character_asset_version_id)
        self._asset_version(project_id, data.location_asset_version_id)
        if data.character_asset_version_id == data.location_asset_version_id:
            raise HTTPException(status_code=422, detail="Choose distinct character and location assets.")
        self.session.commit()
        scene = AnimationScene(project_id=project_id, episode_id=data.episode_id, title=data.title.strip(),
            character_asset_version_id=data.character_asset_version_id, location_asset_version_id=data.location_asset_version_id,
            current_version=1, scene_config=data.model_dump(exclude={"title", "episode_id", "character_asset_version_id", "location_asset_version_id", "timeout_seconds"}))
        self.session.add(scene)
        self.session.flush()
        self.session.add(AnimationSceneVersion(scene_id=scene.id, version_number=1, snapshot=self._snapshot(scene)))
        self.session.commit()
        return self._read(scene)

    def update_scene(self, scene_id: str, data: AnimationSceneWrite) -> dict:
        scene = self.get_scene(scene_id)
        self._asset_version(scene.project_id, data.character_asset_version_id)
        self._asset_version(scene.project_id, data.location_asset_version_id)
        if data.character_asset_version_id == data.location_asset_version_id:
            raise HTTPException(status_code=422, detail="Choose distinct character and location assets.")
        if data.episode_id:
            from .models import Episode
            episode = self.session.get(Episode, data.episode_id)
            if episode is None or episode.project_id != scene.project_id:
                raise HTTPException(status_code=422, detail="Episode must belong to this project.")
        scene.title = data.title.strip()
        scene.episode_id = data.episode_id
        scene.character_asset_version_id = data.character_asset_version_id
        scene.location_asset_version_id = data.location_asset_version_id
        scene.scene_config = data.model_dump(exclude={"title", "episode_id", "character_asset_version_id", "location_asset_version_id", "timeout_seconds"})
        scene.current_version += 1
        self.session.flush()
        self.session.add(AnimationSceneVersion(scene_id=scene.id, version_number=scene.current_version, snapshot=self._snapshot(scene)))
        self.session.commit()
        return self._read(scene)

    def versions(self, scene_id: str) -> list[dict]:
        self.get_scene(scene_id)
        return [{"id": item.id, "scene_id": item.scene_id, "version_number": item.version_number,
            "snapshot": item.snapshot, "created_at": item.created_at.isoformat()} for item in self.session.scalars(select(AnimationSceneVersion).where(AnimationSceneVersion.scene_id == scene_id).order_by(AnimationSceneVersion.version_number.desc()))]

    def queue_render(self, scene_id: str, timeout_seconds: int | None = None) -> Job:
        scene = self.get_scene(scene_id)
        provider_registry.require_available(self.session, "blender")
        self._asset_version(scene.project_id, scene.character_asset_version_id)
        self._asset_version(scene.project_id, scene.location_asset_version_id)
        self.session.commit()
        data = {"animation_scene_id": scene.id, "scene_version": scene.current_version}
        job, _created = JobQueueService(self.session).create(JobCreate(project_id=scene.project_id, episode_id=scene.episode_id,
            kind="blender_animation_render", provider_key=None, input_data=data,
            idempotency_key=f"animation:{scene.id}:v{scene.current_version}:{uuid.uuid4()}", max_attempts=1,
            timeout_seconds=timeout_seconds or 300, retry_delay_seconds=0))
        return job

    @staticmethod
    def _validate_render_outputs(output_dir: Path, contract: dict) -> dict:
        paths = [Path(contract[key]).resolve() for key in ("blend_path", "preview_start_path", "preview_end_path", "manifest_path")]
        if any(not item.is_relative_to(output_dir.resolve()) or not item.is_file() or item.stat().st_size <= 0 for item in paths):
            raise RuntimeError("Blender animation output is missing, empty, or outside its job folder.")
        blend_path, *images, manifest_path = paths
        if blend_path.open("rb").read(7) != b"BLENDER":
            raise RuntimeError("Blender animation project is not a valid .blend file.")
        for image_path in images:
            header = image_path.open("rb").read(24)
            if len(header) < 24 or header[:8] != PNG_SIGNATURE or header[12:16] != b"IHDR":
                raise RuntimeError("Blender animation preview is not a valid PNG.")
            if struct.unpack(">II", header[16:24]) != (contract["width"], contract["height"]):
                raise RuntimeError("Blender animation preview dimensions do not match the request.")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("schema_version") != 1 or manifest.get("status") != "completed" or manifest.get("action") != contract["action"]:
            raise RuntimeError("Blender animation manifest is incomplete or does not match the requested action.")
        if (manifest.get("character_imported") is not True or manifest.get("location_imported") is not True
                or manifest.get("camera_keyframes", 0) < 2 or manifest.get("scene_reopened") is not True):
            raise RuntimeError("Blender animation manifest does not confirm the required imports and camera animation.")
        return manifest

    def run_render(self, job_id: str) -> Job:
        queue = JobQueueService(self.session)
        job = queue.get(job_id)
        if job.kind != "blender_animation_render":
            raise HTTPException(status_code=404, detail="Animation render job not found.")
        self.session.commit()
        worker = f"blender-animation:{job.id}"
        claimed = queue.claim_specific(job.id, worker)
        lease = claimed.lease_token
        if not lease:
            raise RuntimeError("Animation render job is missing its worker lease.")
        output_dir = (self.configuration.projects_directory / str(job.project_id) / "animation" / job.id).resolve()
        root = self.configuration.projects_directory.resolve()
        if not output_dir.is_relative_to(root):
            return queue.fail(job.id, worker, lease, "Animation render path escaped the configured project storage.", {})
        stdout_path, stderr_path = output_dir / "blender.stdout.log", output_dir / "blender.stderr.log"
        try:
            scene = self.get_scene(job.input_data["animation_scene_id"])
            if scene.current_version != job.input_data["scene_version"]:
                raise RuntimeError("The animation scene changed after this render was queued; create a new render for the latest scene version.")
            char_asset, char_version, char_path = self._asset_version(scene.project_id, scene.character_asset_version_id)
            loc_asset, loc_version, loc_path = self._asset_version(scene.project_id, scene.location_asset_version_id)
            health = provider_registry.require_available(self.session, "blender")
            executable = BlenderAdapter.discover(health.get("executable_path"))
            if executable is None:
                raise RuntimeError("Blender was not found at the configured provider executable.")
            self.session.commit()
            output_dir.mkdir(parents=True, exist_ok=False)
            config = scene.scene_config
            contract = {"schema_version": 1, "output_dir": str(output_dir),
                "blend_path": str(output_dir / "animation_scene.blend"),
                "preview_start_path": str(output_dir / "preview_start.png"),
                "preview_end_path": str(output_dir / "preview_end.png"), "manifest_path": str(output_dir / "result.json"),
                "character_path": str(char_path), "character_extension": Path(char_version.original_filename).suffix.lower(),
                "character_name": Path(char_version.original_filename).stem,
                "location_path": str(loc_path), "location_extension": Path(loc_version.original_filename).suffix.lower(),
                "location_name": Path(loc_version.original_filename).stem,
                **config, "scene_title": scene.title, "scene_version": scene.current_version}
            contract_path = output_dir / "contract.json"
            contract_path.write_text(json.dumps(contract, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            script_path = Path(__file__).resolve().parent / "blender_scripts" / "animate_scene.py"
            if not script_path.is_file():
                raise RuntimeError("Trusted StoryForge animation script is missing.")
            queue.heartbeat(job.id, worker, lease, 5, "Launching the trusted StoryForge animation script.")
            argv = [str(executable), "--background", "--factory-startup", "--disable-autoexec", "--threads", "2",
                "--python-exit-code", "1", "--python", str(script_path), "--", str(contract_path)]
            with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
                process = subprocess.Popen(argv, cwd=str(output_dir), stdout=stdout, stderr=stderr, shell=False, env=os.environ.copy())
                try:
                    return_code = process.wait(timeout=job.timeout_seconds)
                except subprocess.TimeoutExpired as exc:
                    process.kill()
                    process.wait(timeout=15)
                    raise TimeoutError(f"Blender exceeded the {job.timeout_seconds}-second animation render timeout.") from exc
            stdout_tail = BlenderIntegrationService._tail(stdout_path)
            stderr_tail = BlenderIntegrationService._tail(stderr_path)
            if return_code != 0:
                raise RuntimeError(f"Blender exited with code {return_code}. {(stderr_tail or stdout_tail)[-2000:]}")
            manifest = self._validate_render_outputs(output_dir, contract)
            self.session.commit()
            storage = AssetStorageService(self.session, self.configuration)
            blend_asset = storage.import_asset(job.project_id, f"animation-{job.id[:8]}.blend", "application/octet-stream", Path(contract["blend_path"]))
            start_asset = storage.import_asset(job.project_id, f"animation-{job.id[:8]}-start.png", "image/png", Path(contract["preview_start_path"]))
            end_asset = storage.import_asset(job.project_id, f"animation-{job.id[:8]}-end.png", "image/png", Path(contract["preview_end_path"]))
            versions = [self.session.scalar(select(AssetVersion).where(AssetVersion.asset_id == item.id, AssetVersion.version_number == 1)) for item in (blend_asset, start_asset, end_asset)]
            if any(item is None for item in versions):
                raise RuntimeError("Generated animation assets were not registered with file metadata.")
            self.session.commit()
            result = {"animation_scene_id": scene.id, "scene_version": scene.current_version,
                "blender_version": manifest.get("blender_version"), "action": manifest.get("action"),
                "action_method": manifest.get("action_method"), "camera_motion": manifest.get("camera_motion"),
                "camera_keyframes": manifest.get("camera_keyframes"), "facial_expression_supported": manifest.get("facial_expression_supported", False),
                "rig_detected": manifest.get("rig_detected", False), "resolution": [config["width"], config["height"]],
                "blend_asset_id": blend_asset.id, "blend_asset_version_id": versions[0].id,
                "preview_start_asset_id": start_asset.id, "preview_start_asset_version_id": versions[1].id,
                "preview_end_asset_id": end_asset.id, "preview_end_asset_version_id": versions[2].id,
                "job_directory": str(output_dir), "stdout_log": str(stdout_path), "stderr_log": str(stderr_path)}
            artifacts = [{"asset_version_id": item.id, "artifact_type": kind} for item, kind in zip(versions, ("animation_scene", "animation_preview_start", "animation_preview_end"))]
            return queue.complete(job.id, worker, lease, {"result": result, "artifacts": artifacts})
        except Exception as exc:
            self.session.rollback()
            stdout_tail = BlenderIntegrationService._tail(stdout_path)
            stderr_tail = BlenderIntegrationService._tail(stderr_path)
            details = {"exception_type": type(exc).__name__, "stdout_log": str(stdout_path), "stderr_log": str(stderr_path),
                "stdout_tail": stdout_tail[-12000:], "stderr_tail": stderr_tail[-12000:], "job_directory": str(output_dir)}
            try:
                return queue.fail(job.id, worker, lease, str(exc)[:10000] or type(exc).__name__, details)
            except HTTPException:
                return queue.get(job.id)

