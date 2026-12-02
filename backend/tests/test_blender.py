import json
import struct
import zlib
from pathlib import Path

from fastapi.testclient import TestClient

from app.providers import provider_registry


def _png(width: int, height: int) -> bytes:
    def chunk(name: bytes, body: bytes) -> bytes:
        crc = zlib.crc32(name + body) & 0xFFFFFFFF
        return struct.pack(">I", len(body)) + name + body + struct.pack(">I", crc)
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    pixels = zlib.compress((b"\x00" + b"\x44\x88\xcc\xff" * width) * height)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def _enable_test_blender(client: TestClient, monkeypatch, tmp_path: Path) -> Path:
    executable = tmp_path / "custom blender install" / "blender.exe"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"test executable placeholder")
    adapter = provider_registry.adapters["blender"]
    monkeypatch.setattr(adapter, "check", lambda _path, _timeout: ("Blender 4.test", ["test_scene", "preview_render"], "mock Blender available", []))
    configured = client.put("/api/v1/providers/blender", json={"enabled": True, "executable_path": str(executable), "timeout_seconds": 3})
    assert configured.status_code == 200 and configured.json()["data"]["status"] == "available"
    return executable


def test_blender_health_discovers_configured_install_without_fixed_path(client: TestClient, monkeypatch, tmp_path: Path):
    executable = _enable_test_blender(client, monkeypatch, tmp_path)
    response = client.get("/api/v1/blender/status")
    assert response.status_code == 200
    assert response.json()["data"]["status"] == "available"
    assert response.json()["data"]["executable_path"] == str(executable.resolve())
    assert "preview_render" in response.json()["data"]["capabilities"]


def test_blender_test_scene_runs_trusted_contract_validates_outputs_and_tracks_approvals(client: TestClient, monkeypatch, tmp_path: Path):
    executable = _enable_test_blender(client, monkeypatch, tmp_path)
    project = client.post("/api/v1/projects", json={"name": "Blender test project"}).json()["data"]
    captured = {}

    class FakeProcess:
        returncode = 0

        def __init__(self, argv, **kwargs):
            captured["argv"] = argv
            contract_path = Path(argv[-1])
            contract = json.loads(contract_path.read_text(encoding="utf-8"))
            captured["contract"] = contract
            Path(contract["blend_path"]).write_bytes(b"BLENDER-v400" + b"test scene bytes")
            Path(contract["preview_path"]).write_bytes(_png(contract["width"], contract["height"]))
            manifest = {"schema_version": 1, "status": "completed", "blender_version": "4.test",
                "blend_path": contract["blend_path"], "preview_path": contract["preview_path"],
                "resolution": [contract["width"], contract["height"]], "scene_count": 1, "object_count": 6, "imports": []}
            (Path(contract["output_dir"]) / "result.json").write_text(json.dumps(manifest), encoding="utf-8")
            kwargs["stdout"].write(b"StoryForge trusted scene rendered\n")

        def wait(self, timeout=None):
            assert timeout == 180
            return self.returncode

    monkeypatch.setattr("app.blender_service.subprocess.Popen", FakeProcess)
    response = client.post(f"/api/v1/projects/{project['id']}/blender/test-scene", json={"template": "test_scene", "width": 320, "height": 200})
    assert response.status_code == 201, response.text
    job = response.json()["data"]
    assert job["kind"] == "blender_test_scene"
    assert job["status"] == "needs_review"
    assert job["progress"] == 100
    assert "--disable-autoexec" in captured["argv"]
    assert captured["argv"][captured["argv"].index("--python") + 1].endswith("backend\\app\\blender_scripts\\run_scene.py")
    assert captured["contract"]["schema_version"] == 1
    assert "script" not in captured["contract"]
    assert client.get(f"/api/v1/jobs/{job['id']}").json()["data"]["status"] == "needs_review"
    approvals = client.get(f"/api/v1/approvals?project_id={project['id']}").json()["data"]
    assert len(approvals) == 2
    assert all(item["decision"] == "pending" for item in approvals)
    logs = client.get(f"/api/v1/blender/jobs/{job['id']}/logs").json()["data"]
    assert "trusted scene rendered" in logs["stdout_log"]
    assets = client.get(f"/api/v1/projects/{project['id']}/assets").json()["data"]
    assert {asset["asset_type"] for asset in assets} == {"blender", "image"}
    assert str(executable.resolve()) != ""


def test_blender_process_failures_are_recorded_with_captured_logs(client: TestClient, monkeypatch, tmp_path: Path):
    _enable_test_blender(client, monkeypatch, tmp_path)
    project = client.post("/api/v1/projects", json={"name": "Blender failure project"}).json()["data"]

    class FailedProcess:
        returncode = 17

        def __init__(self, _argv, **kwargs):
            kwargs["stderr"].write(b"render device initialization failed\n")

        def wait(self, timeout=None):
            return self.returncode

    monkeypatch.setattr("app.blender_service.subprocess.Popen", FailedProcess)
    response = client.post(f"/api/v1/projects/{project['id']}/blender/test-scene", json={"width": 128, "height": 128})
    assert response.status_code == 201
    job = response.json()["data"]
    assert job["status"] == "failed"
    assert "exited with code 17" in job["error_message"]
    logs = client.get(f"/api/v1/blender/jobs/{job['id']}/logs").json()["data"]
    assert "render device initialization failed" in logs["stderr_log"]


def test_blender_route_rejects_arbitrary_script_fields(client: TestClient):
    project = client.post("/api/v1/projects", json={"name": "Blender contract project"}).json()["data"]
    response = client.post(f"/api/v1/projects/{project['id']}/blender/test-scene", json={"template": "test_scene", "script": "import os; os.remove('data')"})
    assert response.status_code == 422
