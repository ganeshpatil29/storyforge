from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.backup import backup_database
from app.db import make_engine
from app.models import Episode, Project


def test_migration_upgrade_and_rollback(migrated_db: Path):
    engine = create_engine(f"sqlite:///{migrated_db}")
    assert {"projects", "episodes", "settings", "providers", "jobs", "job_events", "approvals", "assets", "asset_versions"}.issubset(inspect(engine).get_table_names())
    cfg = Config("alembic.ini")
    command.downgrade(cfg, "base")
    assert "projects" not in inspect(engine).get_table_names()
    command.upgrade(cfg, "head")
    assert "projects" in inspect(engine).get_table_names()
    engine.dispose()


def test_foreign_keys_and_persistence(tmp_path: Path):
    path = tmp_path / "persistent.sqlite3"
    engine = make_engine(path)
    from app.db import Base
    from app import models  # noqa: F401
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        project = Project(name="Persist me")
        session.add(project)
        session.commit()
        project_id = project.id
    with Session(engine) as session:
        assert session.get(Project, project_id).name == "Persist me"
        session.add(Episode(project_id="missing-parent", number=1, title="Invalid"))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
    engine.dispose()


def test_backup_is_readable_and_media_stays_outside_database(tmp_path: Path):
    source = make_engine(tmp_path / "source.sqlite3")
    from app.db import Base
    from app import models  # noqa: F401
    Base.metadata.create_all(source)
    with source.begin() as connection:
        connection.execute(text("INSERT INTO projects (id, name, status, language, genre, target_duration_minutes, creative_guidelines, created_at, updated_at) VALUES ('00000000-0000-0000-0000-000000000001', 'Backup', 'active', 'hi', 'drama', 15, '', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
    backup = backup_database(source, tmp_path / "backups" / "backup.sqlite3")
    copied = create_engine(f"sqlite:///{backup}")
    assert copied.connect().execute(text("SELECT name FROM projects")).scalar_one() == "Backup"
    inspector = inspect(copied)
    assert {"assets", "asset_versions"}.issubset(inspector.get_table_names())
    assert all(column["type"].__class__.__name__ != "BLOB" for table in ("assets", "asset_versions") for column in inspector.get_columns(table))
    source.dispose()
    copied.dispose()


def test_health_projects_and_system(client):
    assert client.get("/api/v1/health").json()["data"]["database"] == "ok"
    created = client.post("/api/v1/projects", json={"name": "Pilot"})
    assert created.status_code == 201
    assert client.get("/api/v1/projects").json()["data"][0]["name"] == "Pilot"
    assert client.get("/api/v1/system/status").json()["data"]["sqlite_version"]
    assert client.get("/api/v1/system/status").json()["data"]["storage_total_bytes"] is not None
    assert client.get("/api/v1/jobs").json()["data"] == []


def test_validation_errors_use_standard_error_shape(client):
    response = client.post("/api/v1/projects", json={"name": ""})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_missing_local_provider_is_reported_unavailable(client, monkeypatch):
    from app.providers import provider_registry

    def unavailable(_target, _timeout):
        raise ConnectionError("local Ollama endpoint is not running")

    monkeypatch.setattr(provider_registry.adapters["ollama"], "check", unavailable)
    response = client.post("/api/v1/providers/ollama/check")

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "unavailable"
    assert "not running" in response.json()["data"]["message"]


def test_desktop_shutdown_requires_private_token(client, monkeypatch):
    from types import SimpleNamespace
    from app.main import app

    monkeypatch.setenv("STORYFORGE_SHUTDOWN_TOKEN", "test-only-secret")
    server = SimpleNamespace(should_exit=False)
    app.state.uvicorn_server = server
    try:
        denied = client.post("/api/v1/desktop/shutdown")
        assert denied.status_code == 403
        allowed = client.post("/api/v1/desktop/shutdown", headers={"x-storyforge-shutdown-token": "test-only-secret"})
        assert allowed.status_code == 200
        assert server.should_exit is True
    finally:
        delattr(app.state, "uvicorn_server")
