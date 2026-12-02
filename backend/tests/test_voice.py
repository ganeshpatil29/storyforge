import json
import wave
from pathlib import Path
from types import SimpleNamespace

from app.providers import provider_registry


def _profile(client, tmp_path: Path, monkeypatch, *, reviewed=True):
    executable = tmp_path / "piper.exe"
    executable.write_bytes(b"test executable placeholder")
    adapter = provider_registry.adapters["piper"]
    monkeypatch.setattr(adapter, "check", lambda _path, _timeout: ("Piper test", ["synthesize_wav"], "Piper test executable responded.", []))
    configured = client.put("/api/v1/providers/piper", json={"enabled": True, "executable_path": str(executable), "timeout_seconds": 3})
    assert configured.status_code == 200, configured.text
    model = tmp_path / "hi_IN-pratham-medium.onnx"
    model.write_bytes(b"placeholder ONNX bytes for integration test")
    config = tmp_path / "hi_IN-pratham-medium.onnx.json"
    config.write_text(json.dumps({"language": {"code": "hi_IN"}}), encoding="utf-8")
    project = client.post("/api/v1/projects", json={"name": "Voice test"}).json()["data"]
    profile = client.post(f"/api/v1/projects/{project['id']}/voice-profiles", json={
        "name": "Hindi test voice", "model_path": str(model), "config_path": str(config),
        "license_label": "CC BY-NC-SA 4.0", "license_reviewed": reviewed,
    })
    assert profile.status_code == 201, profile.text
    character = client.post(f"/api/v1/projects/{project['id']}/characters", json={"name": "Asha"}).json()["data"]
    return project, profile.json()["data"], character


def _mock_piper(monkeypatch):
    import app.voice_service as voice_service

    def run(args, **kwargs):
        output = Path(args[args.index("-f") + 1])
        with wave.open(str(output), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(22050)
            wav.writeframes(b"\x00\x00" * 22050)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(voice_service.subprocess, "run", run)


def test_hindi_profile_assignment_audio_preview_duration_subtitles_and_regeneration(client, tmp_path, monkeypatch):
    _mock_piper(monkeypatch)
    project, voice, character = _profile(client, tmp_path, monkeypatch)
    assigned = client.put(f"/api/v1/characters/{character['id']}/voice-assignment", json={"voice_profile_id": voice["id"]})
    assert assigned.status_code == 200
    assert assigned.json()["data"]["current_version"] == character["current_version"] + 1
    assert assigned.json()["data"]["version"]["profile"]["voice_assignment"] == voice["id"]

    body = {"text": "नमस्ते। आप कैसे हैं?", "kind": "dialogue", "test_category": "pronunciation",
        "voice_profile_id": voice["id"], "character_id": character["id"], "create_subtitles": True}
    first_response = client.post(f"/api/v1/projects/{project['id']}/audio/generate", json=body)
    assert first_response.status_code == 201, first_response.text
    first = first_response.json()["data"]
    assert first["job_status"] == "needs_review"
    assert first["take"]["duration_ms"] == 1000
    assert first["take"]["sample_rate"] == 22050
    assert first["take"]["timings"]["accuracy"] == "estimated; not phoneme-aligned"
    assert first["take"]["subtitle_url"].endswith("/download")
    audio_download = client.get(first["take"]["audio_url"])
    assert audio_download.status_code == 200
    assert audio_download.content.startswith(b"RIFF")
    subtitle_download = client.get(first["take"]["subtitle_url"])
    assert subtitle_download.status_code == 200
    assert "नमस्ते" in subtitle_download.text
    line_id = first["take"]["line_id"]

    second_response = client.post(f"/api/v1/projects/{project['id']}/audio/generate", json={**body, "line_id": line_id, "text": "आज मौसम सुहाना है।"})
    assert second_response.status_code == 201, second_response.text
    second = second_response.json()["data"]
    assert second["job_status"] == "needs_review"
    assert second["take"]["version_number"] == 2
    assert second["take"]["asset_id"] == first["take"]["asset_id"]
    assert second["take"]["asset_version_id"] != first["take"]["asset_version_id"]
    assert client.get(f"/api/v1/projects/{project['id']}/audio/takes").json()["data"][0]["version_number"] == 2


def test_hindi_voice_license_must_be_confirmed_and_extra_script_fields_are_rejected(client, tmp_path, monkeypatch):
    project, voice, _character = _profile(client, tmp_path, monkeypatch, reviewed=False)
    blocked = client.post(f"/api/v1/projects/{project['id']}/audio/generate", json={
        "text": "नमस्ते", "voice_profile_id": voice["id"], "script": "print('not allowed')",
    })
    assert blocked.status_code == 422
    allowed_shape = client.post(f"/api/v1/projects/{project['id']}/audio/generate", json={
        "text": "नमस्ते", "voice_profile_id": voice["id"],
    })
    assert allowed_shape.status_code == 409
    assert "license" in allowed_shape.json()["error"]["message"].lower()


def test_hindi_model_profile_rejects_non_hindi_config(client, tmp_path, monkeypatch):
    project = client.post("/api/v1/projects", json={"name": "Hindi model validation"}).json()["data"]
    model = tmp_path / "model.onnx"
    config = tmp_path / "model.onnx.json"
    model.write_bytes(b"model")
    config.write_text('{"language":{"code":"en_US"}}', encoding="utf-8")
    response = client.post(f"/api/v1/projects/{project['id']}/voice-profiles", json={
        "name": "Not Hindi", "model_path": str(model), "config_path": str(config), "license_label": "test", "license_reviewed": True,
    })
    assert response.status_code == 422


def test_piper_failure_is_persisted_as_visible_failed_job(client, tmp_path, monkeypatch):
    project, voice, _character = _profile(client, tmp_path, monkeypatch)
    import app.voice_service as voice_service

    monkeypatch.setattr(voice_service.subprocess, "run", lambda *_args, **_kwargs: SimpleNamespace(returncode=9, stdout="", stderr="Hindi model initialization failed"))
    response = client.post(f"/api/v1/projects/{project['id']}/audio/generate", json={"text": "नमस्ते", "voice_profile_id": voice["id"]})
    assert response.status_code == 201, response.text
    result = response.json()["data"]
    assert result["job_status"] == "failed"
    assert "Hindi model initialization failed" in result["error_message"]
    assert result["take"] is None
