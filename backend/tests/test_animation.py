import json
import struct
import zlib
from pathlib import Path

from fastapi.testclient import TestClient

from app.db import get_session
from app.main import app
from app.providers import provider_registry


def _png(width: int, height: int) -> bytes:
    def chunk(name: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body) & 0xFFFFFFFF)
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    pixels = zlib.compress((b"\x00" + b"\x33\x66\x99\xff" * width) * height)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def _add_obj(client: TestClient, project_id: str, name: str, object_name: str) -> dict:
    body = f"o {object_name}\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n".encode()
    response = client.post(f"/api/v1/projects/{project_id}/assets?filename={name}", content=body, headers={"content-type": "model/obj"})
    assert response.status_code == 201, response.text
    asset = response.json()["data"]
    version = client.get(f"/api/v1/assets/{asset['id']}/versions").json()["data"][0]
    return {"asset": asset, "version": version}


def _enable_blender(client: TestClient, monkeypatch, tmp_path: Path) -> Path:
    executable = tmp_path / "Blender custom" / "blender.exe"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"test executable")
    adapter = provider_registry.adapters["blender"]
    monkeypatch.setattr(adapter, "check", lambda _path, _timeout: ("Blender 4.test", ["scene_render", "animation"], "mock available", []))
    response = client.put("/api/v1/providers/blender", json={"enabled": True, "executable_path": str(executable), "timeout_seconds": 3})
    assert response.status_code == 200, response.text
    return executable


def test_animation_scene_versions_and_render_outputs_are_approved(client: TestClient, monkeypatch, tmp_path: Path):
    executable = _enable_blender(client, monkeypatch, tmp_path)
    project = client.post("/api/v1/projects", json={"name": "Animation test"}).json()["data"]
    character = _add_obj(client, project["id"], "character.obj", "CharacterMesh")
    location = _add_obj(client, project["id"], "location.obj", "LocationMesh")
    payload = {"title": "Short walk", "character_asset_version_id": character["version"]["id"],
        "location_asset_version_id": location["version"]["id"], "action": "walk", "duration_seconds": 2,
        "fps": 24, "position": [1, 0, 0], "rotation_degrees": [0, 0, 15], "camera_motion": "dolly_in",
        "expression": "smile", "width": 320, "height": 200}
    created = client.post(f"/api/v1/projects/{project['id']}/animation/scenes", json=payload)
    assert created.status_code == 201, created.text
    scene = created.json()["data"]
    assert scene["current_version"] == 1
    update = {**payload, "action": "run"}
    updated = client.put(f"/api/v1/animation/scenes/{scene['id']}", json=update)
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["current_version"] == 2
    history = client.get(f"/api/v1/animation/scenes/{scene['id']}/versions").json()["data"]
    assert [item["version_number"] for item in history] == [2, 1]

    # Image references and arbitrary scripts are rejected by the explicit scene contract.
    bad_image = client.post(f"/api/v1/projects/{project['id']}/assets?filename=reference.png", content=_png(2, 2), headers={"content-type": "image/png"}).json()["data"]
    bad_version = client.get(f"/api/v1/assets/{bad_image['id']}/versions").json()["data"][0]
    assert client.post(f"/api/v1/projects/{project['id']}/animation/scenes", json={**payload, "character_asset_version_id": bad_version["id"]}).status_code == 422
    assert client.post(f"/api/v1/projects/{project['id']}/animation/scenes", json={**payload, "script": "import os"}).status_code == 422

    captured = {}

    class FakeProcess:
        returncode = 0

        def __init__(self, argv, **kwargs):
            captured["argv"] = argv
            contract_path = Path(argv[-1])
            contract = json.loads(contract_path.read_text(encoding="utf-8"))
            captured["contract"] = contract
            for key, data in (("blend_path", b"BLENDER-v400 saved scene"),
                    ("preview_start_path", _png(contract["width"], contract["height"])),
                    ("preview_end_path", _png(contract["width"], contract["height"]))):
                Path(contract[key]).write_bytes(data)
            manifest = {"schema_version": 1, "status": "completed", "blender_version": "4.test",
                "action": contract["action"], "action_method": "rigged_bone_cycle", "character_imported": True,
                "location_imported": True, "scene_reopened": True, "camera_keyframes": 2,
                "camera_motion": contract["camera_motion"], "rig_detected": True, "facial_expression_supported": True}
            Path(contract["manifest_path"]).write_text(json.dumps(manifest), encoding="utf-8")
            kwargs["stdout"].write(b"mock animation render finished")

        def wait(self, timeout=None):
            assert timeout == 300
            return self.returncode

    monkeypatch.setattr("app.animation_service.subprocess.Popen", FakeProcess)
    def execute_in_test_database(job_id: str):
        dependency = app.dependency_overrides[get_session]()
        session = next(dependency)
        try:
            from app.animation_service import AnimationService
            AnimationService(session).run_render(job_id)
        finally:
            dependency.close()
    monkeypatch.setattr("app.main._run_animation_render", execute_in_test_database)
    response = client.post(f"/api/v1/animation/scenes/{scene['id']}/render", json={})
    assert response.status_code == 202, response.text
    job = response.json()["data"]
    completed = client.get(f"/api/v1/jobs/{job['id']}").json()["data"]
    assert completed["kind"] == "blender_animation_render"
    assert completed["status"] == "needs_review", completed.get("error_message")
    assert completed["input_data"]["scene_version"] == 2
    assert "--disable-autoexec" in captured["argv"]
    assert captured["argv"][captured["argv"].index("--python") + 1].endswith("animate_scene.py")
    assert "script" not in captured["contract"]
    outputs = completed["output_data"]["result"]
    assert outputs["action"] == "run" and outputs["camera_motion"] == "dolly_in"
    assert client.get(f"/api/v1/assets/{outputs['preview_start_asset_id']}/download").status_code == 200
    approvals = client.get(f"/api/v1/approvals?project_id={project['id']}").json()["data"]
    animation_approvals = [item for item in approvals if item["job_id"] == job["id"]]
    assert len(animation_approvals) == 3 and all(item["decision"] == "pending" for item in animation_approvals)
    assert str(executable.resolve())


def test_animation_render_failure_is_saved_on_job(client: TestClient, monkeypatch, tmp_path: Path):
    _enable_blender(client, monkeypatch, tmp_path)
    project = client.post("/api/v1/projects", json={"name": "Animation failure"}).json()["data"]
    character, location = (_add_obj(client, project["id"], name, name) for name in ("character.obj", "location.obj"))
    payload = {"title": "Failure scene", "character_asset_version_id": character["version"]["id"],
        "location_asset_version_id": location["version"]["id"]}
    scene = client.post(f"/api/v1/projects/{project['id']}/animation/scenes", json=payload).json()["data"]
    class FailedProcess:
        def __init__(self, _argv, **kwargs): kwargs["stderr"].write(b"animation render failed")
        def wait(self, timeout=None): return 19
    monkeypatch.setattr("app.animation_service.subprocess.Popen", FailedProcess)
    def execute(job_id: str):
        dependency = app.dependency_overrides[get_session]()
        session = next(dependency)
        try:
            from app.animation_service import AnimationService
            AnimationService(session).run_render(job_id)
        finally: dependency.close()
    monkeypatch.setattr("app.main._run_animation_render", execute)
    response = client.post(f"/api/v1/animation/scenes/{scene['id']}/render", json={})
    job = client.get(f"/api/v1/jobs/{response.json()['data']['id']}").json()["data"]
    assert response.status_code == 202 and job["status"] == "failed"
    assert "exited with code 19" in job["error_message"]
