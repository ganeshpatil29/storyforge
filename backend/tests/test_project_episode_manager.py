from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session

from app.models import Approval, Episode, Job, JobEvent, Project


def test_project_create_edit_search_archive_restore(client: TestClient):
    assert client.post("/api/v1/projects", json={"name": "Bad language", "language": "  "}).status_code == 422
    created = client.post("/api/v1/projects", json={"name": "  River Lantern  ", "language": "hi", "genre": "fantasy", "target_duration_minutes": 22, "creative_guidelines": "Warm, family-friendly tone."})
    assert created.status_code == 201
    project = created.json()["data"]
    assert project["name"] == "River Lantern"
    assert project["target_duration_minutes"] == 22
    assert client.post("/api/v1/projects", json={"id": project["id"], "name": "ID injection"}).status_code == 422
    assert client.patch(f"/api/v1/projects/{project['id']}", json={"description": "A village legend", "genre": "folklore"}).json()["data"]["genre"] == "folklore"
    assert client.patch(f"/api/v1/projects/{project['id']}", json={"language": "  "}).status_code == 422
    assert len(client.get("/api/v1/projects?search=Lantern").json()["data"]) == 1
    assert client.post(f"/api/v1/projects/{project['id']}/archive").json()["data"]["status"] == "archived"
    assert client.get("/api/v1/projects").json()["data"] == []
    assert len(client.get("/api/v1/projects?status=archived").json()["data"]) == 1
    assert client.post(f"/api/v1/projects/{project['id']}/restore").json()["data"]["status"] == "active"


def test_episode_crud_duplicate_number_and_validation(client: TestClient):
    project = client.post("/api/v1/projects", json={"name": "Episodes"}).json()["data"]
    url = f"/api/v1/projects/{project['id']}/episodes"
    created = client.post(url, json={"number": 1, "title": "First light", "target_duration_minutes": 12})
    assert created.status_code == 201
    episode = created.json()["data"]
    assert episode["progress"] == 0
    assert client.post(url, json={"number": 1, "title": "Duplicate number"}).status_code == 409
    assert client.post(url, json={"number": 2, "title": "Bad", "target_duration_minutes": 0}).status_code == 422
    updated = client.patch(f"{url}/{episode['id']}", json={"title": "First dawn", "status": "in_production"})
    assert updated.status_code == 200
    assert updated.json()["data"]["status"] == "in_production"
    assert client.get(url).json()["data"][0]["title"] == "First dawn"
    assert client.delete(f"{url}/{episode['id']}").status_code == 204
    assert client.get(url).json()["data"] == []


def test_project_delete_cascades_children_but_preserves_job_history(client: TestClient, migrated_db: Path):
    project_data = client.post("/api/v1/projects", json={"name": "Delete policy"}).json()["data"]
    episode_data = client.post(f"/api/v1/projects/{project_data['id']}/episodes", json={"number": 1, "title": "Linked"}).json()["data"]
    engine = create_engine(f"sqlite:///{migrated_db}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    with Session(engine) as session:
        job = Job(project_id=project_data["id"], episode_id=episode_data["id"], kind="story_draft", status="completed", progress=100)
        session.add(job)
        session.flush()
        session.add(JobEvent(job_id=job.id, event_type="completed", message="Finished"))
        session.add(Approval(project_id=project_data["id"], episode_id=episode_data["id"], job_id=job.id, artifact_type="script", artifact_version="v1"))
        job_id = job.id
        session.commit()

    response = client.delete(f"/api/v1/projects/{project_data['id']}")
    assert response.status_code == 204
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(Project)) == 0
        assert session.scalar(select(func.count()).select_from(Episode)) == 0
        preserved_job = session.get(Job, job_id)
        assert preserved_job is not None and preserved_job.project_id is None and preserved_job.episode_id is None
        assert session.scalar(select(func.count()).select_from(JobEvent)) == 1
        assert session.scalar(select(func.count()).select_from(Approval)) == 0
    engine.dispose()
