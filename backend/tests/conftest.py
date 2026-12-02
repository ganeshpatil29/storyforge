import os
import shutil
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.db import get_session
from app.main import app
from app.settings import settings


@pytest.fixture
def migrated_db(tmp_path: Path):
    db_path = tmp_path / "test.sqlite3"
    previous = os.environ.get("STORYFORGE_DATABASE")
    os.environ["STORYFORGE_DATABASE"] = str(db_path)
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    yield db_path
    if previous is None:
        os.environ.pop("STORYFORGE_DATABASE", None)
    else:
        os.environ["STORYFORGE_DATABASE"] = previous


@pytest.fixture
def client(migrated_db: Path, monkeypatch, request):
    storage_root = Path.cwd() / ".phase6-client-data" / uuid.uuid4().hex[:8]
    monkeypatch.setattr(settings, "data_root", storage_root)
    monkeypatch.setattr(app.state, "skip_job_startup_recovery", True, raising=False)
    request.addfinalizer(lambda: shutil.rmtree(storage_root, ignore_errors=True))
    test_engine = create_engine(f"sqlite:///{migrated_db}", connect_args={"check_same_thread": False})

    @event.listens_for(test_engine, "connect")
    def fk_on(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    testing_session = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)

    def override_session():
        with testing_session() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    test_engine.dispose()
