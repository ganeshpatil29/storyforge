from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import uuid
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from sqlalchemy import Engine

from .backup import backup_database


class BackupRestoreService:
    """Create and safely restore a local database-plus-assets archive."""

    def __init__(self, engine: Engine, database_path: Path, assets_root: Path, backups_root: Path, temporary_root: Path) -> None:
        self.engine = engine
        self.database_path = database_path
        self.assets_root = assets_root
        self.backups_root = backups_root
        self.temporary_root = temporary_root

    def create_backup(self) -> Path:
        self.backups_root.mkdir(parents=True, exist_ok=True)
        self.temporary_root.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        destination = self.backups_root / f"storyforge-{stamp}-{uuid.uuid4().hex[:8]}.zip"
        partial = destination.with_suffix(".zip.partial")
        database_copy = self.temporary_root / f"storyforge-backup-{uuid.uuid4().hex}.sqlite3"
        try:
            backup_database(self.engine, database_copy)
            manifest: dict[str, object] = {"format_version": 1, "created_at": datetime.now(timezone.utc).isoformat(), "files": {}}
            with zipfile.ZipFile(partial, "w", compression=zipfile.ZIP_STORED) as archive:
                manifest["files"]["database.sqlite3"] = self._write_file(archive, "database.sqlite3", database_copy)
                if self.assets_root.exists():
                    for source in sorted(self.assets_root.rglob("*")):
                        if source.is_symlink():
                            raise ValueError("Asset storage contains a symbolic link; backup stopped for safety.")
                        if not source.is_file():
                            continue
                        relative = source.relative_to(self.assets_root).as_posix()
                        self._validate_archive_path(f"assets/{relative}")
                        manifest["files"][f"assets/{relative}"] = self._write_file(archive, f"assets/{relative}", source)
                archive.writestr("manifest.json", json.dumps(manifest, sort_keys=True).encode("utf-8"))
            os.replace(partial, destination)
            return destination
        except Exception:
            partial.unlink(missing_ok=True)
            raise
        finally:
            database_copy.unlink(missing_ok=True)

    @staticmethod
    def _write_file(archive: zipfile.ZipFile, archive_name: str, source: Path) -> dict[str, object]:
        digest = hashlib.sha256()
        size = 0
        with source.open("rb") as input_stream, archive.open(archive_name, "w") as output_stream:
            for chunk in iter(lambda: input_stream.read(1024 * 1024), b""):
                digest.update(chunk)
                size += len(chunk)
                output_stream.write(chunk)
        return {"size_bytes": size, "sha256": digest.hexdigest()}

    @staticmethod
    def _validate_archive_path(name: str) -> PurePosixPath:
        if "\\" in name:
            raise ValueError("Backup contains an invalid path.")
        path = PurePosixPath(name)
        if path.is_absolute() or not path.parts or any(part in {"", ".", ".."} for part in path.parts):
            raise ValueError("Backup contains an invalid path.")
        if path.parts[0] not in {"assets", "database.sqlite3", "manifest.json"}:
            raise ValueError("Backup contains an unsupported entry.")
        if path.parts[0] != "assets" and len(path.parts) != 1:
            raise ValueError("Backup contains an invalid top-level entry.")
        return path

    def restore_backup(self, archive_path: Path) -> None:
        if not archive_path.is_file() or archive_path.suffix.lower() != ".zip":
            raise ValueError("A valid StoryForge ZIP backup is required.")
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.assets_root.parent.mkdir(parents=True, exist_ok=True)
        stage_assets = Path(tempfile.mkdtemp(prefix="storyforge-restore-assets-", dir=self.assets_root.parent))
        stage_database = self.database_path.parent / f".storyforge-restore-{uuid.uuid4().hex}.sqlite3"
        old_assets = self.assets_root.parent / f".storyforge-assets-old-{uuid.uuid4().hex}"
        old_database = self.database_path.parent / f".storyforge-db-old-{uuid.uuid4().hex}.sqlite3"
        assets_swapped = False
        database_swapped = False
        try:
            self._extract_and_verify(archive_path, stage_assets, stage_database)
            with closing(sqlite3.connect(stage_database)) as check_db:
                check = check_db.execute("PRAGMA integrity_check").fetchone()
                if not check or check[0] != "ok":
                    raise ValueError("Backup database failed SQLite integrity validation.")

            if self.assets_root.exists():
                os.replace(self.assets_root, old_assets)
            os.replace(stage_assets, self.assets_root)
            assets_swapped = True

            if self.database_path.exists():
                os.replace(self.database_path, old_database)
            os.replace(stage_database, self.database_path)
            database_swapped = True
        except Exception:
            if database_swapped:
                self.database_path.unlink(missing_ok=True)
            if old_database.exists():
                os.replace(old_database, self.database_path)
            if assets_swapped:
                shutil.rmtree(self.assets_root, ignore_errors=True)
            if old_assets.exists():
                os.replace(old_assets, self.assets_root)
            raise
        finally:
            shutil.rmtree(stage_assets, ignore_errors=True)
            stage_database.unlink(missing_ok=True)
        if old_database.exists():
            old_database.unlink(missing_ok=True)
        if old_assets.exists():
            shutil.rmtree(old_assets, ignore_errors=True)

    def _extract_and_verify(self, archive_path: Path, stage_assets: Path, stage_database: Path) -> None:
        with zipfile.ZipFile(archive_path, "r") as archive:
            entries: dict[str, zipfile.ZipInfo] = {}
            for info in archive.infolist():
                path = self._validate_archive_path(info.filename)
                if info.is_dir() or info.filename in entries:
                    raise ValueError("Backup contains an unsupported or duplicate entry.")
                unix_mode = (info.external_attr >> 16) & 0xFFFF
                if unix_mode & 0o170000 == 0o120000:
                    raise ValueError("Backup contains a symbolic link.")
                entries[info.filename] = info
            if "manifest.json" not in entries or "database.sqlite3" not in entries:
                raise ValueError("Backup manifest or database is missing.")
            manifest = json.loads(archive.read("manifest.json"))
            if not isinstance(manifest, dict) or manifest.get("format_version") != 1 or not isinstance(manifest.get("files"), dict):
                raise ValueError("Backup format is unsupported.")
            expected_files: dict[str, dict[str, object]] = manifest["files"]
            if set(expected_files) != set(entries) - {"manifest.json"}:
                raise ValueError("Backup manifest does not match its contents.")
            for name, expected in expected_files.items():
                self._validate_archive_path(name)
                if not isinstance(expected, dict) or not isinstance(expected.get("size_bytes"), int) or not isinstance(expected.get("sha256"), str):
                    raise ValueError("Backup manifest has invalid file metadata.")
                target = stage_database if name == "database.sqlite3" else stage_assets.joinpath(*PurePosixPath(name).parts[1:])
                if not target.resolve().is_relative_to((stage_database.parent.resolve() if name == "database.sqlite3" else stage_assets.resolve())):
                    raise ValueError("Backup path escapes the restore staging directory.")
                target.parent.mkdir(parents=True, exist_ok=True)
                digest = hashlib.sha256()
                size = 0
                with archive.open(entries[name], "r") as input_stream, target.open("xb") as output_stream:
                    for chunk in iter(lambda: input_stream.read(1024 * 1024), b""):
                        size += len(chunk)
                        digest.update(chunk)
                        output_stream.write(chunk)
                if size != expected.get("size_bytes") or digest.hexdigest() != expected.get("sha256"):
                    raise ValueError(f"Backup integrity check failed for {name}.")
