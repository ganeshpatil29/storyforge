import io
import math
import shutil
import struct
import subprocess
import uuid
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.db import get_session
from app.main import app
from app.models import AudioTake, VoiceProfile


def _make_video(path: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg
    result = subprocess.run([ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "color=c=navy:s=320x180:r=24:d=1.2",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1.2",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)],
        capture_output=True, timeout=30, check=False, shell=False)
    assert result.returncode == 0, result.stderr.decode(errors="replace")


def _make_wav(duration_ms: int = 600) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(48000)
        frames = (int(9000 * math.sin(2 * math.pi * 440 * index / 48000)) for index in range(48000 * duration_ms // 1000))
        target.writeframes(b"".join(struct.pack("<h", frame) for frame in frames))
    return output.getvalue()


def test_final_export_is_ffprobe_validated_and_saved_as_assets(client: TestClient, tmp_path: Path, monkeypatch):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg and FFprobe are required for the end-to-end export test.")
    project = client.post("/api/v1/projects", json={"name": "Export integration"}).json()["data"]
    timeline = client.post(f"/api/v1/projects/{project['id']}/timelines", json={"name": "Short final cut"}).json()["data"]
    video_track = next(track for track in timeline["tracks"] if track["track_type"] == "video")
    dialogue_track = next(track for track in timeline["tracks"] if track["track_type"] == "dialogue")
    subtitle_track = next(track for track in timeline["tracks"] if track["track_type"] == "subtitles")
    source = tmp_path / "blue-scene.mp4"
    _make_video(source)
    uploaded = client.post(f"/api/v1/projects/{project['id']}/assets?filename=blue-scene.mp4", content=source.read_bytes(), headers={"content-type": "video/mp4"})
    assert uploaded.status_code == 201, uploaded.text
    asset = uploaded.json()["data"]
    version = client.get(f"/api/v1/assets/{asset['id']}/versions").json()["data"][0]
    add_video = client.post(f"/api/v1/timeline-tracks/{video_track['id']}/clips", json={"asset_version_id": version["id"], "expected_revision": timeline["revision"]})
    assert add_video.status_code == 201, add_video.text
    timeline = add_video.json()["data"]

    audio_response = client.post(f"/api/v1/projects/{project['id']}/assets?filename=dialogue.wav", content=_make_wav(), headers={"content-type": "audio/wav"})
    assert audio_response.status_code == 201, audio_response.text
    audio_asset = audio_response.json()["data"]
    audio_version = client.get(f"/api/v1/assets/{audio_asset['id']}/versions").json()["data"][0]
    dependency = app.dependency_overrides[get_session]()
    session = next(dependency)
    try:
        profile = VoiceProfile(project_id=project["id"], name="Test local voice", model_path="voice.onnx", config_path="voice.json", license_label="Test license")
        session.add(profile)
        session.flush()
        take = AudioTake(project_id=project["id"], voice_profile_id=profile.id, asset_id=audio_asset["id"], asset_version_id=audio_version["id"],
            line_id=str(uuid.uuid4()), version_number=1, kind="dialogue", title="Hindi dialogue", source_text="नमस्ते दुनिया",
            duration_ms=600, sample_rate=48000, timings={"accuracy": "estimated", "segments": [{"start_ms": 0, "end_ms": 500, "text": "नमस्ते दुनिया"}]},
            provider_version="test", voice_license="Test license")
        session.add(take)
        session.commit()
        take_id = take.id
    finally:
        dependency.close()
    add_dialogue = client.post(f"/api/v1/timeline-tracks/{dialogue_track['id']}/clips", json={"audio_take_id": take_id, "start_ms": 400, "expected_revision": timeline["revision"]})
    assert add_dialogue.status_code == 201, add_dialogue.text
    timeline = add_dialogue.json()["data"]

    srt = "1\n00:00:00,200 --> 00:00:00,800\nनमस्ते दुनिया\n\n".encode("utf-8")
    sub_upload = client.post(f"/api/v1/projects/{project['id']}/assets?filename=dialogue.srt", content=srt, headers={"content-type": "text/plain"})
    assert sub_upload.status_code == 201, sub_upload.text
    subtitle_asset = sub_upload.json()["data"]
    subtitle_version = client.get(f"/api/v1/assets/{subtitle_asset['id']}/versions").json()["data"][0]
    add_subtitle = client.post(f"/api/v1/timeline-tracks/{subtitle_track['id']}/clips", json={"asset_version_id": subtitle_version["id"], "start_ms": 150, "expected_revision": timeline["revision"]})
    assert add_subtitle.status_code == 201, add_subtitle.text
    timeline = add_subtitle.json()["data"]

    def execute_in_test_database(job_id: str):
        dependency = app.dependency_overrides[get_session]()
        session = next(dependency)
        try:
            from app.export_service import VideoExportService
            VideoExportService(session).run(job_id)
        finally:
            dependency.close()
    monkeypatch.setattr("app.main._run_video_export", execute_in_test_database)
    request = {"expected_revision": timeline["revision"], "width": 320, "height": 180, "fps": 24,
        "video_bitrate_kbps": 500, "quality_crf": 30, "timeout_seconds": 180}
    response = client.post(f"/api/v1/timelines/{timeline['id']}/exports", json=request)
    assert response.status_code == 202, response.text
    export_id = response.json()["data"]["id"]
    export = client.get(f"/api/v1/video-exports/{export_id}").json()["data"]
    assert export["status"] == "completed", (export, client.get(f"/api/v1/jobs/{export['job_id']}").json()["data"])
    assert export["progress"] == 100
    assert export["metadata"]["video_codec"] == "h264"
    assert export["metadata"]["audio_codec"] == "aac"
    assert export["metadata"]["resolution"] == [320, 180]
    assert export["metadata"]["subtitle_cue_count"] == 1
    assert export["metadata"]["audio_alignment"][0]["start_ms"] == 400
    assert export["metadata"]["scene_renders"][0]["validated"] is True
    assert abs(export["metadata"]["duration_ms"] - 1200) <= 100
    for key in ("output_asset_id", "subtitle_asset_id", "metadata_asset_id"):
        assert client.get(f"/api/v1/assets/{export[key]}/download").status_code == 200
    result = client.get(f"/api/v1/jobs/{export['job_id']}").json()["data"]
    assert result["status"] == "needs_review", result
    assert len(result["output_data"]["artifacts"]) == 2
    final_srt = client.get(f"/api/v1/assets/{export['subtitle_asset_id']}/download").content.decode("utf-8")
    assert "00:00:00,350 --> 00:00:00,950" in final_srt
    assert "नमस्ते दुनिया" in final_srt
    output_path = _asset_path(export["output_asset_version_id"])
    probe = subprocess.run([shutil.which("ffprobe"), "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name,width,height,channels", "-of", "json",
        str(output_path)], capture_output=True, text=True, timeout=20, check=False, shell=False)
    assert probe.returncode == 0 and '"codec_name": "h264"' in probe.stdout
    history = client.get(f"/api/v1/timelines/{timeline['id']}/exports").json()["data"]
    assert len(history) == 1 and history[0]["id"] == export["id"]


def _asset_path(asset_version_id: str) -> Path:
    dependency = app.dependency_overrides[get_session]()
    session = next(dependency)
    try:
        from app.models import AssetVersion
        from app.storage import FileMetadataService
        version = session.get(AssetVersion, asset_version_id)
        asset = session.get(__import__("app.models", fromlist=["Asset"]).Asset, version.asset_id)
        return FileMetadataService(session).safe_asset_path(asset, version.relative_path)
    finally:
        dependency.close()


def test_export_requires_video_and_rejects_stale_revision(client: TestClient):
    project = client.post("/api/v1/projects", json={"name": "Export validation"}).json()["data"]
    timeline = client.post(f"/api/v1/projects/{project['id']}/timelines", json={"name": "No video"}).json()["data"]
    payload = {"expected_revision": timeline["revision"], "width": 320, "height": 180}
    missing_video = client.post(f"/api/v1/timelines/{timeline['id']}/exports", json=payload)
    assert missing_video.status_code == 422
    bad_shape = client.post(f"/api/v1/timelines/{timeline['id']}/exports", json={**payload, "width": 320, "height": 200})
    assert bad_shape.status_code == 422


def test_export_can_be_cancelled_and_retried_safely(client: TestClient, monkeypatch):
    from app.models import Job, VideoExport
    from app.timeline_service import MediaProbe
    from app.export_service import VideoExportService

    project = client.post("/api/v1/projects", json={"name": "Export retry"}).json()["data"]
    timeline = client.post(f"/api/v1/projects/{project['id']}/timelines", json={"name": "Cancelable cut"}).json()["data"]
    video_track = next(track for track in timeline["tracks"] if track["track_type"] == "video")
    source = client.post(f"/api/v1/projects/{project['id']}/assets?filename=scene.mp4", content=b"\x00\x00\x00\x18ftypisom0000", headers={"content-type": "video/mp4"}).json()["data"]
    version = client.get(f"/api/v1/assets/{source['id']}/versions").json()["data"][0]
    monkeypatch.setattr(MediaProbe, "duration_ms", lambda _path, _kind, _extension: 2000)
    clip_response = client.post(f"/api/v1/timeline-tracks/{video_track['id']}/clips", json={"asset_version_id": version["id"], "expected_revision": timeline["revision"]})
    assert clip_response.status_code == 201, clip_response.text
    timeline = clip_response.json()["data"]
    monkeypatch.setattr(VideoExportService, "_executables", lambda _self: ("ffmpeg", "ffprobe"))
    monkeypatch.setattr(VideoExportService, "_available_encoders", lambda _self, _ffmpeg: {"libx264"})
    monkeypatch.setattr("app.main._run_video_export", lambda _job_id: None)
    payload = {"expected_revision": timeline["revision"], "width": 320, "height": 180}
    created = client.post(f"/api/v1/timelines/{timeline['id']}/exports", json=payload)
    assert created.status_code == 202, created.text
    export_id = created.json()["data"]["id"]
    cancelled = client.post(f"/api/v1/video-exports/{export_id}/cancel")
    assert cancelled.status_code == 200 and cancelled.json()["data"]["status"] == "cancelled"

    dependency = app.dependency_overrides[get_session]()
    session = next(dependency)
    try:
        record = session.get(VideoExport, export_id)
        job = session.get(Job, record.job_id)
        job.status, job.active_key, job.error_message = "failed", None, "test failure"
        record.status, record.error_message = "failed", "test failure"
        session.commit()
    finally:
        dependency.close()
    retried = client.post(f"/api/v1/video-exports/{export_id}/retry")
    assert retried.status_code == 202, retried.text
    assert retried.json()["data"]["status"] == "queued"
    job = client.get(f"/api/v1/jobs/{created.json()['data']['job_id']}").json()["data"]
    assert job["status"] == "queued" and job["attempt_count"] == 0
