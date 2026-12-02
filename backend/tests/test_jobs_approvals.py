from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db import make_engine
from app.jobs import JobExecutor, JobQueueService
from app.models import Approval, Job


def _job_payload(project_id: str, key: str = "job-key", **overrides):
    return {
        "project_id": project_id,
        "kind": "script_draft",
        "input_data": {"prompt": "Write a short scene"},
        "idempotency_key": key,
        "max_attempts": 2,
        "timeout_seconds": 60,
        "retry_delay_seconds": 0,
        **overrides,
    }


def test_job_creation_idempotency_claim_heartbeat_and_failure(client: TestClient):
    project = client.post("/api/v1/projects", json={"name": "Queue"}).json()["data"]
    payload = _job_payload(project["id"])
    created = client.post("/api/v1/jobs", json=payload)
    assert created.status_code == 201
    job_id = created.json()["data"]["id"]
    assert client.post("/api/v1/jobs", json=payload).json()["data"]["id"] == job_id
    duplicate_active = client.post("/api/v1/jobs", json=_job_payload(project["id"], "another-key"))
    assert duplicate_active.status_code == 409

    claimed = client.post("/api/v1/jobs/claim", json={"worker_id": "worker-a"}).json()["data"]
    assert claimed["id"] == job_id and claimed["status"] == "running" and claimed["attempt_count"] == 1
    assert claimed["lease_token"]
    assert client.post("/api/v1/jobs/claim", json={"worker_id": "worker-b"}).json()["data"] is None
    heartbeat = client.post(f"/api/v1/jobs/{job_id}/heartbeat", json={"worker_id": "worker-a", "lease_token": claimed["lease_token"], "progress": 38, "message": "Drafting"})
    assert heartbeat.json()["data"]["progress"] == 38
    stale_lease = client.post(f"/api/v1/jobs/{job_id}/complete", json={"worker_id": "worker-b", "lease_token": claimed["lease_token"], "output_data": {}})
    assert stale_lease.status_code == 409

    failed = client.post(f"/api/v1/jobs/{job_id}/fail", json={"worker_id": "worker-a", "lease_token": claimed["lease_token"], "error_message": "Provider timed out", "error_details": {"code": "timeout"}})
    assert failed.json()["data"]["status"] == "queued"
    assert failed.json()["data"]["error_message"] == "Provider timed out"
    events = client.get(f"/api/v1/jobs/{job_id}/events").json()["data"]
    assert any(event["event_type"] == "retry_scheduled" and "Provider timed out" in event["details"]["error"] for event in events)


def test_job_executor_failure_and_timeout_are_persisted(client: TestClient, migrated_db: Path):
    project = client.post("/api/v1/projects", json={"name": "Failure handling"}).json()["data"]
    payload = _job_payload(project["id"], max_attempts=1, timeout_seconds=1)
    response = client.post("/api/v1/jobs", json=payload)
    job_id = response.json()["data"]["id"]

    engine = make_engine(migrated_db)
    with Session(engine) as session:
        runner = JobExecutor(JobQueueService(session))
        runner.register("script_draft", lambda _inputs, _progress: (_ for _ in ()).throw(RuntimeError("Renderer crashed")))
        failed = runner.execute_one("worker-runner")
        assert failed.status == "failed"
        assert failed.error_message == "Renderer crashed"
    engine.dispose()
    assert client.get(f"/api/v1/jobs/{job_id}").json()["data"]["status"] == "failed"
    retried = client.post(f"/api/v1/jobs/{job_id}/retry", json={"reason": "Manual retry"}).json()["data"]
    assert retried["status"] == "queued" and retried["attempt_count"] == 0
    assert client.post(f"/api/v1/jobs/{job_id}/cancel", json={"reason": "No longer needed"}).json()["data"]["status"] == "cancelled"
    allowed = client.post("/api/v1/jobs", json=_job_payload(project["id"], "new-after-cancel")).json()["data"]
    assert allowed["status"] == "queued"
    client.post(f"/api/v1/jobs/{allowed['id']}/cancel", json={"reason": "Test cleanup"})

    second = client.post("/api/v1/jobs", json=_job_payload(project["id"], "timeout-key", kind="render", max_attempts=1, timeout_seconds=1)).json()["data"]
    claim = client.post("/api/v1/jobs/claim", json={"worker_id": "worker-timeout"}).json()["data"]
    assert claim["id"] == second["id"]
    engine = make_engine(migrated_db)
    with Session(engine) as session:
        running = session.get(Job, second["id"])
        running.started_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        session.commit()
    engine.dispose()
    assert client.post("/api/v1/jobs/maintenance").json()["data"]["timed_out"] == 1
    timed_out = client.get(f"/api/v1/jobs/{second['id']}").json()["data"]
    assert timed_out["status"] == "failed"
    assert "timeout" in timed_out["error_message"].lower()


def test_startup_recovery_preserves_history_and_allows_safe_reclaim(client: TestClient, migrated_db: Path):
    project = client.post("/api/v1/projects", json={"name": "Recovery"}).json()["data"]
    job = client.post("/api/v1/jobs", json=_job_payload(project["id"], max_attempts=3)).json()["data"]
    claim = client.post("/api/v1/jobs/claim", json={"worker_id": "worker-before-restart"}).json()["data"]

    engine = make_engine(migrated_db)
    with Session(engine) as session:
        assert JobQueueService(session).recover_interrupted_jobs() == 1
    engine.dispose()
    interrupted = client.get(f"/api/v1/jobs/{job['id']}").json()["data"]
    assert interrupted["status"] == "interrupted"
    assert interrupted["worker_id"] is None
    assert any(event["event_type"] == "interrupted" for event in client.get(f"/api/v1/jobs/{job['id']}/events").json()["data"])

    reclaimed = client.post("/api/v1/jobs/claim", json={"worker_id": "worker-after-restart"}).json()["data"]
    assert reclaimed["id"] == job["id"] and reclaimed["status"] == "running"
    assert reclaimed["attempt_count"] == 2
    assert reclaimed["lease_token"] != claim["lease_token"]


def test_job_output_creates_pending_exact_version_approval_and_requires_human_decision(client: TestClient):
    project = client.post("/api/v1/projects", json={"name": "Approval"}).json()["data"]
    asset = client.post(f"/api/v1/projects/{project['id']}/assets?filename=scene.txt", content=b"scene", headers={"content-type": "text/plain"}).json()["data"]
    version = client.get(f"/api/v1/assets/{asset['id']}/versions").json()["data"][0]
    job = client.post("/api/v1/jobs", json=_job_payload(project["id"], "approval-key", kind="script_review")).json()["data"]
    claim = client.post("/api/v1/jobs/claim", json={"worker_id": "writer"}).json()["data"]
    completed = client.post(f"/api/v1/jobs/{job['id']}/complete", json={
        "worker_id": "writer",
        "lease_token": claim["lease_token"],
        "output_data": {"artifacts": [{"asset_version_id": version["id"], "artifact_type": "script"}]},
    }).json()["data"]
    assert completed["status"] == "needs_review"
    approvals = client.get("/api/v1/approvals?status=pending").json()["data"]
    assert len(approvals) == 1
    approval = approvals[0]
    assert approval["asset_version_id"] == version["id"]
    assert approval["decision"] == "pending"
    assert client.get(f"/api/v1/assets/{asset['id']}").json()["data"]["is_approved"] is False

    decided = client.post(f"/api/v1/approvals/{approval['id']}/decision", json={"decision": "approved", "feedback": "Reviewed by a person"})
    assert decided.json()["data"]["decision"] == "approved"
    assert client.get(f"/api/v1/assets/{asset['id']}").json()["data"]["is_approved"] is True
    assert client.get(f"/api/v1/jobs/{job['id']}").json()["data"]["status"] == "completed"
    assert client.delete(f"/api/v1/assets/{asset['id']}").status_code == 409


def test_pending_approval_becomes_stale_after_asset_version_changes(client: TestClient):
    project = client.post("/api/v1/projects", json={"name": "Stale review"}).json()["data"]
    asset = client.post(f"/api/v1/projects/{project['id']}/assets?filename=story.md", content=b"version one", headers={"content-type": "text/plain"}).json()["data"]
    version = client.get(f"/api/v1/assets/{asset['id']}/versions").json()["data"][0]
    approval = client.post("/api/v1/approvals", json={"asset_version_id": version["id"], "artifact_type": "script"}).json()["data"]
    client.post(f"/api/v1/assets/{asset['id']}/versions?filename=story.md", content=b"version two", headers={"content-type": "text/plain"})
    stale = client.get("/api/v1/approvals?status=stale").json()["data"]
    assert [item["id"] for item in stale] == [approval["id"]]
    assert client.post(f"/api/v1/approvals/{approval['id']}/decision", json={"decision": "approved"}).status_code == 409


def test_invalid_job_output_is_failed_and_recorded(client: TestClient):
    project = client.post("/api/v1/projects", json={"name": "Output validation"}).json()["data"]
    job = client.post("/api/v1/jobs", json=_job_payload(project["id"], "bad-output", max_attempts=1)).json()["data"]
    claim = client.post("/api/v1/jobs/claim", json={"worker_id": "validator"}).json()["data"]
    failed = client.post(f"/api/v1/jobs/{job['id']}/complete", json={"worker_id": "validator", "lease_token": claim["lease_token"], "output_data": {"unexpected": "field"}})
    assert failed.json()["data"]["status"] == "failed"
    assert failed.json()["data"]["error_message"] == "Job output failed validation."
    events = client.get(f"/api/v1/jobs/{job['id']}/events").json()["data"]
    assert any(event["event_type"] == "failed" for event in events)
