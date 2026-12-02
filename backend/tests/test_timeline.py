import io
import json
import uuid
import wave
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db import get_session
from app.main import app
from app.models import Asset, AssetVersion, AudioTake, VoiceProfile
from app.settings import settings
from app.storage import FileMetadataService


def _wav(duration_ms: int = 3000) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(1000)
        target.writeframes(b"\x00\x00" * duration_ms)
    return output.getvalue()


def _upload(client: TestClient, project_id: str, filename: str, data: bytes, mime: str) -> dict:
    response = client.post(f"/api/v1/projects/{project_id}/assets?filename={filename}", content=data, headers={"content-type": mime})
    assert response.status_code == 201, response.text
    asset = response.json()["data"]
    asset["version"] = client.get(f"/api/v1/assets/{asset['id']}/versions").json()["data"][0]
    return asset


def _test_session():
    dependency = app.dependency_overrides[get_session]()
    return dependency, next(dependency)


def test_timeline_edits_save_reopen_trim_move_reorder_and_detect_missing_media(client: TestClient):
    project = client.post("/api/v1/projects", json={"name": "Timeline project"}).json()["data"]
    audio = _upload(client, project["id"], "music.wav", _wav(), "audio/wav")
    created = client.post(f"/api/v1/projects/{project['id']}/timelines", json={"name": "Episode cut"})
    assert created.status_code == 201, created.text
    timeline = created.json()["data"]
    assert [track["track_type"] for track in timeline["tracks"]] == ["video", "dialogue", "narration", "music", "sound_effects", "subtitles"]
    music = next(track for track in timeline["tracks"] if track["track_type"] == "music")
    effects = next(track for track in timeline["tracks"] if track["track_type"] == "sound_effects")
    clip_response = client.post(f"/api/v1/timeline-tracks/{music['id']}/clips", json={
        "asset_version_id": audio["version"]["id"], "start_ms": 1500, "source_in_ms": 500,
        "expected_revision": timeline["revision"],
    })
    assert clip_response.status_code == 201, clip_response.text
    timeline = clip_response.json()["data"]
    clip = timeline["tracks"][3]["clips"][0]
    assert clip["source_duration_ms"] == 3000
    assert clip["duration_ms"] == 2500
    assert clip["end_ms"] == 4000
    assert timeline["duration_ms"] == 4000
    assert clip["media_status"] == "available"

    too_long = client.patch(f"/api/v1/timeline-clips/{clip['id']}", json={"source_in_ms": 2500, "duration_ms": 501,
        "expected_revision": timeline["revision"]})
    assert too_long.status_code == 422
    stale_revision = client.patch(f"/api/v1/timelines/{timeline['id']}", json={"name": "Stale save", "expected_revision": 1})
    assert stale_revision.status_code == 409

    moved = client.patch(f"/api/v1/timeline-clips/{clip['id']}", json={"track_id": effects["id"], "start_ms": 2000,
        "source_in_ms": 1000, "duration_ms": 1000, "expected_revision": timeline["revision"]})
    assert moved.status_code == 200, moved.text
    timeline = moved.json()["data"]
    effect_track = next(track for track in timeline["tracks"] if track["id"] == effects["id"])
    assert effect_track["clips"][0]["start_ms"] == 2000
    assert timeline["duration_ms"] == 3000
    volume = client.patch(f"/api/v1/timeline-tracks/{effects['id']}", json={"volume": 0.4, "muted": True,
        "expected_revision": timeline["revision"]})
    assert volume.status_code == 200
    timeline = volume.json()["data"]
    assert next(track for track in timeline["tracks"] if track["id"] == effects["id"])["volume"] == 0.4

    order = [track["id"] for track in reversed(timeline["tracks"])]
    reordered = client.put(f"/api/v1/timelines/{timeline['id']}/tracks/order", json={"track_ids": order,
        "expected_revision": timeline["revision"]})
    assert reordered.status_code == 200
    reopened = client.get(f"/api/v1/timelines/{timeline['id']}").json()["data"]
    assert reopened["revision"] == timeline["revision"] + 1
    assert [track["id"] for track in reopened["tracks"]] == order
    assert reopened["duration_ms"] == 3000

    dependency, session = _test_session()
    try:
        record = session.get(Asset, audio["id"])
        version = session.get(AssetVersion, audio["version"]["id"])
        source_path = FileMetadataService(session).safe_asset_path(record, version.relative_path)
    finally:
        dependency.close()
    range_response = client.get(f"/api/v1/timeline-media/{audio['version']['id']}", headers={"Range": "bytes=0-15"})
    assert range_response.status_code == 206
    assert len(range_response.content) == 16
    source_path.unlink()
    missing = client.get(f"/api/v1/timelines/{timeline['id']}").json()["data"]
    missing_clip = next(clip for track in missing["tracks"] for clip in track["clips"])
    assert missing_clip["media_status"] == "missing"


def test_video_duration_uses_ffprobe_and_audio_takes_match_track_types(client: TestClient, monkeypatch):
    project = client.post("/api/v1/projects", json={"name": "Audio video relations"}).json()["data"]
    timeline = client.post(f"/api/v1/projects/{project['id']}/timelines", json={"name": "Short timeline"}).json()["data"]
    video_track = next(track for track in timeline["tracks"] if track["track_type"] == "video")
    dialogue_track = next(track for track in timeline["tracks"] if track["track_type"] == "dialogue")
    narration_track = next(track for track in timeline["tracks"] if track["track_type"] == "narration")
    mp4 = _upload(client, project["id"], "scene.mp4", b"\x00\x00\x00\x18ftypisom0000", "video/mp4")
    monkeypatch.setattr("app.timeline_service.shutil.which", lambda tool: "C:/tools/ffprobe.exe" if tool == "ffprobe" else None)
    captured = {}
    def fake_probe(argv, **kwargs):
        captured["argv"] = argv
        captured["kwargs"] = kwargs
        return SimpleNamespace(returncode=0, stdout=json.dumps({"format": {"duration": "12.3456"}}), stderr="")
    monkeypatch.setattr("app.timeline_service.subprocess.run", fake_probe)
    response = client.post(f"/api/v1/timeline-tracks/{video_track['id']}/clips", json={"asset_version_id": mp4["version"]["id"],
        "source_in_ms": 2000, "start_ms": 3000})
    assert response.status_code == 201, response.text
    video_clip = response.json()["data"]["tracks"][0]["clips"][0]
    assert video_clip["source_duration_ms"] == 12346
    assert video_clip["duration_ms"] == 10346
    assert captured["kwargs"]["shell"] is False
    assert "-show_entries" in captured["argv"] and "format=duration" in captured["argv"]

    wav = _upload(client, project["id"], "dialogue.wav", _wav(), "audio/wav")
    dependency, session = _test_session()
    take_id = str(uuid.uuid4())
    try:
        profile = VoiceProfile(project_id=project["id"], name="Existing voice", model_path="local.onnx", config_path="local.json", license_label="Test license")
        session.add(profile)
        session.flush()
        take = AudioTake(id=take_id, project_id=project["id"], voice_profile_id=profile.id, asset_id=wav["id"],
            asset_version_id=wav["version"]["id"], line_id=str(uuid.uuid4()), version_number=1, kind="dialogue",
            title="Line one", source_text="नमस्ते", duration_ms=1800, sample_rate=1000,
            timings={"segments": []}, provider_version="test", voice_license="Test license")
        session.add(take)
        session.commit()
    finally:
        dependency.close()
    dialogue = client.post(f"/api/v1/timeline-tracks/{dialogue_track['id']}/clips", json={"audio_take_id": take_id}).json()
    dialogue_clip = next(track for track in dialogue["data"]["tracks"] if track["id"] == dialogue_track["id"])["clips"][0]
    assert dialogue_clip["audio_take_id"] == take_id and dialogue_clip["duration_ms"] == 1800
    mismatch = client.post(f"/api/v1/timeline-tracks/{narration_track['id']}/clips", json={"audio_take_id": take_id})
    assert mismatch.status_code == 422
    no_source = client.post(f"/api/v1/timeline-tracks/{video_track['id']}/clips", json={"start_ms": 0})
    assert no_source.status_code == 422

