import hashlib
import shutil
import uuid
from pathlib import Path

import pytest
import pytest
from sqlalchemy.orm import Session

from app.backup_restore import BackupRestoreService
from app.db import Base, make_engine
from app.models import Asset, Project
from app.settings import settings


@pytest.fixture
def isolated_storage(monkeypatch, request):
    root = Path.cwd() / ".phase6-test-data" / uuid.uuid4().hex[:8]
    monkeypatch.setattr(settings, "data_root", root)
    request.addfinalizer(lambda: shutil.rmtree(root, ignore_errors=True))
    return root


def test_import_version_download_verify_and_approval(client, isolated_storage: Path):
    project = client.post("/api/v1/projects", json={"name": "Storage"}).json()["data"]

    created = client.post(f"/api/v1/projects/{project['id']}/assets?filename=script.txt", content=b"first draft", headers={"content-type": "text/plain"})
    assert created.status_code == 201
    asset = created.json()["data"]
    assert asset["asset_type"] == "text_document"
    assert asset["sha256"] == hashlib.sha256(b"first draft").hexdigest()
    assert client.get(f"/api/v1/assets/{asset['id']}/download").content == b"first draft"
    assert client.post(f"/api/v1/assets/{asset['id']}/verify").json()["data"]["valid"] is True

    updated = client.post(f"/api/v1/assets/{asset['id']}/versions?filename=script.txt", content=b"second draft", headers={"content-type": "text/plain"})
    assert updated.status_code == 201
    assert updated.json()["data"]["current_version"] == 2
    versions = client.get(f"/api/v1/assets/{asset['id']}/versions").json()["data"]
    assert [version["version_number"] for version in versions] == [1, 2]
    assert client.post(f"/api/v1/assets/{asset['id']}/verify?version=1").json()["data"]["valid"] is True
    assert client.get(f"/api/v1/assets/{asset['id']}/versions/1/download").content == b"first draft"
    assert client.get(f"/api/v1/assets/{asset['id']}/download").content == b"second draft"
    storage_status = client.get("/api/v1/storage/status").json()["data"]
    assert storage_status["asset_count"] == 1 and storage_status["asset_bytes"] == len(b"first draft") + len(b"second draft")
    assert storage_status["assets_root"]
    assert isinstance(storage_status["low_space"], bool)
    assert client.post("/api/v1/storage/temp/cleanup").json()["data"]["removed_files"] >= 0

    assert client.post(f"/api/v1/projects/{project['id']}/assets?filename=..%2Fescape.txt", content=b"bad", headers={"content-type": "text/plain"}).status_code == 422
    assert client.post(f"/api/v1/projects/{project['id']}/assets?filename=image.png", content=b"bad", headers={"content-type": "text/plain"}).status_code == 422
    assert client.post(f"/api/v1/projects/{project['id']}/assets?filename=image.png", content=b"not an image", headers={"content-type": "image/png"}).status_code == 422
    assert client.delete(f"/api/v1/projects/{project['id']}").status_code == 409
    assert client.post(f"/api/v1/assets/{asset['id']}/approve").status_code == 200
    assert client.delete(f"/api/v1/assets/{asset['id']}").status_code == 409
    assert client.post(f"/api/v1/assets/{asset['id']}/unapprove").status_code == 200
    assert client.delete(f"/api/v1/assets/{asset['id']}").status_code == 204
    assert client.get(f"/api/v1/projects/{project['id']}/assets").json()["data"] == []


def test_integrity_reports_corruption(client, isolated_storage: Path, migrated_db: Path):
    project = client.post("/api/v1/projects", json={"name": "Integrity"}).json()["data"]
    asset = client.post(f"/api/v1/projects/{project['id']}/assets?filename=scene.txt", content=b"expected", headers={"content-type": "text/plain"}).json()["data"]
    engine = make_engine(migrated_db)
    from app.storage import FileMetadataService

    with Session(engine) as session:
        record = session.get(Asset, asset["id"])
        file_path = FileMetadataService(session).safe_path(record.relative_path)
    file_path.write_bytes(b"modified")
    result = client.post(f"/api/v1/assets/{asset['id']}/verify").json()["data"]
    assert result["valid"] is False
    engine.dispose()


def test_storage_status_reports_simulated_low_disk_space(client, monkeypatch):
    """Exercise the low-space warning without filling a real drive."""
    from collections import namedtuple

    usage_type = namedtuple("usage", "total used free")
    monkeypatch.setattr("app.storage.shutil.disk_usage", lambda _path: usage_type(1000, 990, 10))

    response = client.get("/api/v1/storage/status")

    assert response.status_code == 200
    status = response.json()["data"]
    assert status["low_space"] is True
    assert status["free_bytes"] == 10
    assert status["low_space_roots"]


def test_full_backup_restore_recovers_database_and_media(isolated_storage: Path):
    database = isolated_storage / "database.sqlite3"
    assets = isolated_storage / "assets"
    backups = isolated_storage / "backups"
    temporary = isolated_storage / "temp"
    engine = make_engine(database)
    from app import models  # noqa: F401

    Base.metadata.create_all(engine)
    project_id = "f90d047e-e48d-4fed-95fb-a6950fa0bce2"
    with Session(engine) as session:
        session.add(Project(id=project_id, name="Restored project"))
        session.commit()
    asset_id = "c14dc511-1df6-4b96-9ef3-1bb25793baf2"
    relative_path = f"{project_id}/{asset_id}/v0001-file.txt"
    media = assets / Path(relative_path)
    media.parent.mkdir(parents=True)
    media.write_bytes(b"restorable media")
    digest = hashlib.sha256(b"restorable media").hexdigest()
    with Session(engine) as session:
        asset = Asset(id=asset_id, project_id=project_id, asset_type="text_document", original_filename="file.txt", relative_path=relative_path, mime_type="text/plain", size_bytes=len(b"restorable media"), sha256=digest, current_version=1)
        from app.models import AssetVersion

        asset.versions.append(AssetVersion(version_number=1, original_filename="file.txt", relative_path=relative_path, mime_type="text/plain", size_bytes=len(b"restorable media"), sha256=digest))
        session.add(asset)
        session.commit()

    backup_service = BackupRestoreService(engine, database, assets, backups, temporary)
    backup = backup_service.create_backup()
    with Session(engine) as session:
        project = session.get(Project, project_id)
        project.name = "Changed after backup"
        session.commit()
    media.write_bytes(b"changed media")
    engine.dispose()

    BackupRestoreService(make_engine(database), database, assets, backups, temporary).restore_backup(backup)
    restored_engine = make_engine(database)
    with Session(restored_engine) as session:
        assert session.get(Project, project_id).name == "Restored project"
        restored_asset = session.get(Asset, asset_id)
        assert restored_asset is not None and restored_asset.sha256 == digest
    assert media.read_bytes() == b"restorable media"
    restored_engine.dispose()


def test_restore_rejects_path_traversal_archive(tmp_path: Path):
    backup = tmp_path / "bad.zip"
    from zipfile import ZipFile

    with ZipFile(backup, "w") as archive:
        archive.writestr("../outside.txt", b"bad")
    engine = make_engine(tmp_path / "db.sqlite3")
    service = BackupRestoreService(engine, tmp_path / "db.sqlite3", tmp_path / "assets", tmp_path / "backups", tmp_path / "temp")
    with pytest.raises(ValueError, match="invalid path"):
        service.restore_backup(backup)
    engine.dispose()
