from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import shutil
import tempfile
import uuid
import codecs
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Iterator

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .models import Approval, Asset, AssetVersion, CreativeAssetAssignment, Project, now_utc
from .settings import Settings, settings


EXTENSIONS: dict[str, tuple[str, str]] = {}


def _register(asset_type: str, mime_type: str, extensions: str) -> None:
    for extension in extensions.split():
        EXTENSIONS[extension] = (asset_type, mime_type)


_register("image", "image/png", ".png")
_register("image", "image/jpeg", ".jpg .jpeg")
_register("image", "image/gif", ".gif")
_register("image", "image/webp", ".webp")
_register("image", "image/bmp", ".bmp")
_register("image", "image/tiff", ".tif .tiff")
_register("image", "image/svg+xml", ".svg")
_register("rendered_scene", "image/x-exr", ".exr")
_register("model_3d", "model/obj", ".obj")
_register("model_3d", "application/octet-stream", ".fbx .stl .ply .abc .usd .usda .usdc")
_register("model_3d", "model/gltf+json", ".gltf")
_register("model_3d", "model/gltf-binary", ".glb")
_register("blender", "application/octet-stream", ".blend")
_register("text_document", "text/plain", ".txt .md .csv")
_register("text_document", "application/rtf", ".rtf")
_register("text_document", "application/pdf", ".pdf")
_register("text_document", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx")
_register("text_document", "application/json", ".json")
_register("subtitle", "text/plain", ".srt .vtt .ass .ssa")
_register("audio", "audio/wav", ".wav")
_register("audio", "audio/mpeg", ".mp3")
_register("audio", "audio/flac", ".flac")
_register("audio", "audio/ogg", ".ogg")
_register("audio", "audio/mp4", ".m4a .aac")
_register("video", "video/mp4", ".mp4 .m4v")
_register("video", "video/quicktime", ".mov")
_register("video", "video/x-matroska", ".mkv")
_register("video", "video/webm", ".webm")
_register("video", "video/x-msvideo", ".avi")
_register("video", "video/mpeg", ".mpeg .mpg")

MIME_ALIASES: dict[str, set[str]] = {
    ".jpg": {"image/jpeg", "image/pjpeg"},
    ".jpeg": {"image/jpeg", "image/pjpeg"},
    ".wav": {"audio/wav", "audio/x-wav", "audio/wave"},
    ".m4a": {"audio/mp4", "audio/x-m4a"},
    ".aac": {"audio/aac", "audio/mp4"},
    ".obj": {"model/obj", "text/plain", "application/octet-stream"},
    ".gltf": {"model/gltf+json", "application/json"},
    ".stl": {"application/octet-stream", "model/stl"},
    ".fbx": {"application/octet-stream", "application/vnd.autodesk.fbx"},
    ".exr": {"image/x-exr", "image/exr", "application/octet-stream"},
    ".blend": {"application/octet-stream"},
    ".glb": {"model/gltf-binary", "application/octet-stream"},
    ".docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/zip"},
}
for extension, (_, mime_type) in EXTENSIONS.items():
    MIME_ALIASES.setdefault(extension, {mime_type})
MIME_ALIASES[".srt"].add("application/x-subrip")
MIME_ALIASES[".usda"].add("text/plain")
MIME_ALIASES[".usd"].add("text/plain")


def validate_file_content(path: Path, extension: str) -> None:
    with path.open("rb") as stream:
        head = stream.read(16)
        stream.seek(0)
        sample = stream.read(1024 * 1024)
    signatures: dict[str, bool] = {
        ".png": head.startswith(b"\x89PNG\r\n\x1a\n"),
        ".jpg": head.startswith(b"\xff\xd8\xff"),
        ".jpeg": head.startswith(b"\xff\xd8\xff"),
        ".gif": head.startswith((b"GIF87a", b"GIF89a")),
        ".webp": head.startswith(b"RIFF") and head[8:12] == b"WEBP",
        ".bmp": head.startswith(b"BM"),
        ".tif": head.startswith((b"II*\x00", b"MM\x00*")),
        ".tiff": head.startswith((b"II*\x00", b"MM\x00*")),
        ".exr": head.startswith((b"v/1\x01", b"\x01\x1f\x2fv")),
        ".blend": head.startswith(b"BLENDER"),
        ".glb": head.startswith(b"glTF"),
        ".pdf": head.startswith(b"%PDF-"),
        ".docx": head.startswith(b"PK\x03\x04"),
        ".rtf": sample.lstrip().startswith(b"{\\rtf"),
        ".wav": head.startswith(b"RIFF") and head[8:12] == b"WAVE",
        ".flac": head.startswith(b"fLaC"),
        ".ogg": head.startswith(b"OggS"),
        ".mp4": len(head) >= 8 and head[4:8] == b"ftyp",
        ".m4v": len(head) >= 8 and head[4:8] == b"ftyp",
        ".mov": len(head) >= 8 and head[4:8] == b"ftyp",
        ".m4a": len(head) >= 8 and head[4:8] == b"ftyp",
        ".webm": head.startswith(b"\x1aE\xdf\xa3"),
        ".mkv": head.startswith(b"\x1aE\xdf\xa3"),
        ".avi": head.startswith(b"RIFF") and head[8:12] == b"AVI ",
    }
    if extension in signatures and not signatures[extension]:
        raise HTTPException(status_code=422, detail="File content does not match its declared extension and MIME type.")
    text_extensions = {".txt", ".md", ".csv", ".srt", ".vtt", ".ass", ".ssa", ".obj", ".usda", ".usd"}
    if extension in text_extensions:
        try:
            decoder = codecs.getincrementaldecoder("utf-8-sig")()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    decoder.decode(chunk)
                decoder.decode(b"", final=True)
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=422, detail="Text assets must contain valid UTF-8 text.") from exc
    if extension in {".json", ".gltf"}:
        try:
            with path.open("r", encoding="utf-8-sig") as stream:
                json.load(stream)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=422, detail="JSON asset content is invalid.") from exc


def safe_filename(filename: str) -> tuple[str, str]:
    name = filename.strip()
    if not name or len(name) > 255 or name in {".", ".."} or "/" in name or "\\" in name or "\x00" in name:
        raise HTTPException(status_code=422, detail="A plain filename is required; directory paths are not allowed.")
    extension = Path(name).suffix.lower()
    if extension not in EXTENSIONS:
        raise HTTPException(status_code=422, detail=f"Unsupported asset extension: {extension or '(none)'}.")
    return name, extension


def validated_mime(filename: str, supplied: str | None) -> tuple[str, str]:
    _, extension = safe_filename(filename)
    asset_type, expected = EXTENSIONS[extension]
    mime_type = (supplied or mimetypes.guess_type(filename)[0] or expected).split(";", 1)[0].strip().lower()
    if mime_type not in MIME_ALIASES[extension]:
        raise HTTPException(status_code=422, detail="The supplied MIME type does not match the file extension.")
    return asset_type, expected if mime_type == "application/octet-stream" else mime_type


class ProjectStorageService:
    def __init__(self, configuration: Settings = settings) -> None:
        self.root = configuration.projects_directory

    def project_root(self, project_id: str, *, create: bool = False) -> Path:
        try:
            safe_id = str(uuid.UUID(project_id))
        except (ValueError, AttributeError) as exc:
            raise HTTPException(status_code=422, detail="Invalid project identifier.") from exc
        target = self.root / safe_id
        if not target.resolve().is_relative_to(self.root.resolve()):
            raise HTTPException(status_code=422, detail="Project path escapes the configured storage directory.")
        if create:
            target.mkdir(parents=True, exist_ok=True)
            for folder in ("assets", "documents", "audio", "video", "scenes", "renders", "subtitles", "temp"):
                (target / folder).mkdir(exist_ok=True)
        return target


class TemporaryFileManager:
    def __init__(self, configuration: Settings = settings) -> None:
        self.root = configuration.temporary_directory
        self.root.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def create(self, suffix: str = ".upload") -> Iterator[Path]:
        descriptor, name = tempfile.mkstemp(prefix="storyforge-", suffix=suffix, dir=self.root)
        os.close(descriptor)
        path = Path(name)
        try:
            yield path
        finally:
            path.unlink(missing_ok=True)

    def cleanup(self, *, older_than_seconds: int = 24 * 60 * 60) -> int:
        cutoff = datetime.now(timezone.utc).timestamp() - older_than_seconds
        removed = 0
        if not self.root.exists():
            return removed
        for item in self.root.iterdir():
            try:
                if item.is_symlink():
                    continue
                if item.stat().st_mtime < cutoff:
                    shutil.rmtree(item) if item.is_dir() else item.unlink()
                    removed += 1
            except OSError:
                continue
        return removed


class FileMetadataService:
    def __init__(self, session: Session, configuration: Settings = settings) -> None:
        self.session = session
        self.assets_root = configuration.assets_directory

    def list_for_project(self, project_id: str) -> list[Asset]:
        return list(self.session.scalars(select(Asset).where(Asset.project_id == project_id).order_by(Asset.created_at.desc())))

    def get(self, asset_id: str) -> Asset:
        asset = self.session.get(Asset, asset_id)
        if asset is None:
            raise HTTPException(status_code=404, detail="Asset not found.")
        return asset

    def safe_path(self, relative_path: str) -> Path:
        if "\\" in relative_path:
            raise HTTPException(status_code=422, detail="Invalid stored asset path.")
        relative = PurePosixPath(relative_path)
        if relative.is_absolute() or not relative.parts or any(part in {"", ".", ".."} for part in relative.parts):
            raise HTTPException(status_code=422, detail="Invalid stored asset path.")
        root = self.assets_root.resolve()
        candidate = root.joinpath(*relative.parts)
        resolved = candidate.resolve()
        if not resolved.is_relative_to(root):
            raise HTTPException(status_code=422, detail="Asset path escapes the configured storage directory.")
        return resolved

    def safe_asset_path(self, asset: Asset, relative_path: str) -> Path:
        path = PurePosixPath(relative_path)
        if len(path.parts) < 3 or path.parts[:2] != (asset.project_id, asset.id):
            raise HTTPException(status_code=422, detail="Asset path does not match its project and asset identifiers.")
        return self.safe_path(relative_path)

    def verify(self, asset: Asset, version_number: int | None = None) -> dict[str, object]:
        target = asset
        if version_number is not None:
            target_version = self.session.scalar(select(AssetVersion).where(AssetVersion.asset_id == asset.id, AssetVersion.version_number == version_number))
            if target_version is None:
                raise HTTPException(status_code=404, detail="Asset version not found.")
            relative_path = target_version.relative_path
            expected_sha = target_version.sha256
            expected_size = target_version.size_bytes
        else:
            relative_path = target.relative_path
            expected_sha = target.sha256
            expected_size = target.size_bytes
        path = self.safe_asset_path(asset, relative_path)
        if not path.is_file():
            return {"asset_id": asset.id, "valid": False, "expected_sha256": expected_sha, "actual_sha256": None, "expected_size_bytes": expected_size, "actual_size_bytes": None}
        digest = hashlib.sha256()
        actual_size = 0
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
                actual_size += len(chunk)
        actual_sha = digest.hexdigest()
        return {"asset_id": asset.id, "valid": actual_sha == expected_sha and actual_size == expected_size, "expected_sha256": expected_sha, "actual_sha256": actual_sha, "expected_size_bytes": expected_size, "actual_size_bytes": actual_size}


class AssetStorageService(FileMetadataService):
    def __init__(self, session: Session, configuration: Settings = settings) -> None:
        super().__init__(session, configuration)
        self.configuration = configuration
        self.temp_files = TemporaryFileManager(configuration)
        self.project_storage = ProjectStorageService(configuration)

    def _copy_into_storage(self, source: Path, project_id: str, asset_id: str, version: int, extension: str) -> tuple[str, int, str]:
        relative = PurePosixPath(project_id, asset_id, f"v{version:04d}-{uuid.uuid4().hex}{extension}").as_posix()
        destination = self.safe_path(relative)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination = self.safe_path(relative)
        digest = hashlib.sha256()
        size = 0
        try:
            with source.open("rb") as input_stream, destination.open("xb") as output_stream:
                for chunk in iter(lambda: input_stream.read(1024 * 1024), b""):
                    size += len(chunk)
                    if size > self.configuration.max_asset_size_bytes:
                        raise HTTPException(status_code=413, detail="Asset exceeds the configured maximum file size.")
                    digest.update(chunk)
                    output_stream.write(chunk)
        except Exception:
            destination.unlink(missing_ok=True)
            raise
        return relative, size, digest.hexdigest()

    def import_asset(self, project_id: str, filename: str, mime_type: str | None, source: Path) -> Asset:
        original, extension = safe_filename(filename)
        asset_type, normalized_mime = validated_mime(original, mime_type)
        validate_file_content(source, extension)
        if source.stat().st_size > self.configuration.max_asset_size_bytes:
            raise HTTPException(status_code=413, detail="Asset exceeds the configured maximum file size.")
        asset_id = str(uuid.uuid4())
        relative = None
        try:
            with self.session.begin():
                project = self.session.get(Project, project_id)
                if project is None:
                    raise HTTPException(status_code=404, detail="Project not found.")
                if project.status == "archived":
                    raise HTTPException(status_code=409, detail="Restore this project before importing assets.")
                relpath, size, digest = self._copy_into_storage(source, project_id, asset_id, 1, extension)
                relative = relpath
                asset = Asset(id=asset_id, project_id=project_id, asset_type=asset_type, original_filename=original, relative_path=relpath, mime_type=normalized_mime, size_bytes=size, sha256=digest, current_version=1)
                asset.versions.append(AssetVersion(version_number=1, original_filename=original, relative_path=relpath, mime_type=normalized_mime, size_bytes=size, sha256=digest))
                self.session.add(asset)
                self.session.flush()
            return asset
        except Exception:
            if relative:
                self.safe_path(relative).unlink(missing_ok=True)
            raise

    def add_version(self, asset_id: str, filename: str, mime_type: str | None, source: Path) -> Asset:
        original, extension = safe_filename(filename)
        asset_type, normalized_mime = validated_mime(original, mime_type)
        validate_file_content(source, extension)
        if source.stat().st_size > self.configuration.max_asset_size_bytes:
            raise HTTPException(status_code=413, detail="Asset exceeds the configured maximum file size.")
        relative = None
        try:
            with self.session.begin():
                asset = self.session.get(Asset, asset_id)
                if asset is None:
                    raise HTTPException(status_code=404, detail="Asset not found.")
                if asset.asset_type != asset_type or Path(asset.original_filename).suffix.lower() != extension:
                    raise HTTPException(status_code=422, detail="A new version must use the same asset type and file extension.")
                version_number = asset.current_version + 1
                previous_version = asset.current_version
                relative, size, digest = self._copy_into_storage(source, asset.project_id, asset.id, version_number, extension)
                version = AssetVersion(asset_id=asset.id, version_number=version_number, original_filename=original, relative_path=relative, mime_type=normalized_mime, size_bytes=size, sha256=digest)
                self.session.add(version)
                previous_version_ids = select(AssetVersion.id).where(AssetVersion.asset_id == asset.id, AssetVersion.version_number <= previous_version)
                self.session.execute(update(Approval).where(Approval.asset_version_id.in_(previous_version_ids), Approval.decision == "pending").values(decision="stale", updated_at=now_utc()))
                asset.relative_path = relative
                asset.mime_type = normalized_mime
                asset.size_bytes = size
                asset.sha256 = digest
                asset.current_version = version_number
                asset.original_filename = original
                self.session.flush()
            return asset
        except Exception:
            if relative:
                self.safe_path(relative).unlink(missing_ok=True)
            raise

    def versions(self, asset_id: str) -> list[AssetVersion]:
        asset = self.get(asset_id)
        return list(self.session.scalars(select(AssetVersion).where(AssetVersion.asset_id == asset.id).order_by(AssetVersion.version_number)))

    def set_approved(self, asset_id: str, approved: bool = True) -> Asset:
        with self.session.begin():
            asset = self.session.get(Asset, asset_id)
            if asset is None:
                raise HTTPException(status_code=404, detail="Asset not found.")
            asset.is_approved = approved
            asset.approved_at = datetime.now(timezone.utc) if approved else None
            self.session.flush()
        return asset

    def delete(self, asset_id: str) -> None:
        relative_paths: list[str]
        with self.session.begin():
            asset = self.session.get(Asset, asset_id)
            if asset is None:
                raise HTTPException(status_code=404, detail="Asset not found.")
            if asset.is_approved:
                raise HTTPException(status_code=409, detail="Approved assets are protected from deletion. Unapprove the asset first.")
            assigned = self.session.scalar(select(func.count()).select_from(CreativeAssetAssignment).where(CreativeAssetAssignment.asset_id == asset.id))
            if assigned:
                raise HTTPException(status_code=409, detail="Remove all character, costume, and location references before deleting this asset.")
            paths = [self.safe_asset_path(asset, version.relative_path) for version in self.session.scalars(select(AssetVersion).where(AssetVersion.asset_id == asset.id))]
            self.session.delete(asset)
        for path in paths:
            path.unlink(missing_ok=True)
            parent = path.parent
            while parent != self.assets_root.resolve() and parent.is_dir():
                try:
                    parent.rmdir()
                except OSError:
                    break
                parent = parent.parent


class AssetVersionService:
    def __init__(self, session: Session, configuration: Settings = settings) -> None:
        self.storage = AssetStorageService(session, configuration)

    def create(self, asset_id: str, filename: str, mime_type: str | None, source: Path) -> Asset:
        return self.storage.add_version(asset_id, filename, mime_type, source)

    def list(self, asset_id: str) -> list[AssetVersion]:
        return self.storage.versions(asset_id)


class StorageMonitor:
    def __init__(self, session: Session, configuration: Settings = settings) -> None:
        self.session = session
        self.configuration = configuration

    def status(self) -> dict[str, object]:
        self.configuration.data_root.mkdir(parents=True, exist_ok=True)
        self.configuration.assets_directory.mkdir(parents=True, exist_ok=True)
        usage = shutil.disk_usage(self.configuration.data_root)
        assets_usage = shutil.disk_usage(self.configuration.assets_directory)
        asset_count = int(self.session.scalar(select(func.count()).select_from(Asset)) or 0)
        asset_bytes = int(self.session.scalar(select(func.coalesce(func.sum(AssetVersion.size_bytes), 0))) or 0)
        threshold = int(self.configuration.low_storage_warning_gb * 1024**3)
        low_roots = []
        for root in (self.configuration.data_root, self.configuration.projects_directory, self.configuration.assets_directory, self.configuration.temporary_directory, self.configuration.backups_directory):
            root.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(root).free < threshold and str(root) not in low_roots:
                low_roots.append(str(root))
        return {"data_root": str(self.configuration.data_root), "assets_root": str(self.configuration.assets_directory), "total_bytes": usage.total, "free_bytes": usage.free, "assets_total_bytes": assets_usage.total, "assets_free_bytes": assets_usage.free, "asset_count": asset_count, "asset_bytes": asset_bytes, "low_space": bool(low_roots), "low_space_roots": low_roots, "warning_threshold_bytes": threshold}
