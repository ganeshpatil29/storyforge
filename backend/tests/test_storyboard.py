import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

from app.models import Approval, Project, Story, StoryVersion


def _approved_screenplay(database_path, project_id: str, episode_id: str, version_number: int = 1, decision: str = "approved"):
    test_engine = create_engine(f"sqlite:///{database_path}")

    @event.listens_for(test_engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    story_id = None
    version_id = str(uuid.uuid4())
    with Session(test_engine) as session:
        project = session.get(Project, project_id)
        story = session.query(Story).filter_by(episode_id=episode_id).first()
        if story is None:
            story = Story(project_id=project_id, episode_id=episode_id, title="Night at the Observatory", current_version=version_number)
            session.add(story)
            session.flush()
        else:
            story.current_version = version_number
        story_id = story.id
        content = {
            "concept": "A keeper finds a signal in an old observatory.", "logline": "A young astronomer follows a signal home.",
            "synopsis": "Mira discovers that the observatory is receiving a message.",
            "plot_structure": [{"act": "I", "title": "Signal", "summary": "Mira hears a signal."}, {"act": "II", "title": "Search", "summary": "Mira investigates the source."}, {"act": "III", "title": "Answer", "summary": "Mira responds."}],
            "characters": [{"name": "Mira", "role": "Astronomer", "description": "A careful observer.", "motivation": "Understand the signal."}],
            "conflict": "The signal may be dangerous.", "twists": [], "climax": "Mira answers the signal.", "ending": "The stars answer back.",
            "scenes": [{"number": 1, "heading": "INT. Old Observatory - NIGHT", "summary": "Mira tunes the telescope.", "narration_blocks": [{"text": "The room hums.", "purpose": "Atmosphere"}], "dialogue": [{"character": "Mira", "line": "I hear you.", "stage_direction": None}]}],
        }
        version = StoryVersion(id=version_id, story_id=story.id, version_number=version_number, input_data={"language": "en"}, content=content, provider_key="test", provider_model="fixture")
        session.add(version)
        session.flush()
        session.add(Approval(project_id=project.id, episode_id=episode_id, story_version_id=version_id, artifact_type="story_package", artifact_version=f"story-v{version_number}", decision=decision))
        session.commit()
    test_engine.dispose()
    return story_id, version_id


def test_approved_screenplay_generates_versioned_storyboard_and_flags_staleness(client: TestClient, migrated_db):
    project = client.post("/api/v1/projects", json={"name": "Storyboard project"}).json()["data"]
    episode = client.post(f"/api/v1/projects/{project['id']}/episodes", json={"number": 1, "title": "The signal"}).json()["data"]
    character = client.post(f"/api/v1/projects/{project['id']}/characters", json={"name": "Mira", "role": "Astronomer"}).json()["data"]
    location = client.post(f"/api/v1/projects/{project['id']}/locations", json={"name": "Old Observatory"}).json()["data"]
    story_id, source_id = _approved_screenplay(migrated_db, project["id"], episode["id"], decision="pending")

    unapproved = client.post(f"/api/v1/episodes/{episode['id']}/storyboard/generate", json={"story_version_id": source_id})
    assert unapproved.status_code == 409
    test_engine = create_engine(f"sqlite:///{migrated_db}")
    with Session(test_engine) as session:
        approval = session.scalar(select(Approval).where(Approval.story_version_id == source_id))
        assert approval is not None
        approval.decision = "approved"
        session.commit()
    test_engine.dispose()
    generated = client.post(f"/api/v1/episodes/{episode['id']}/storyboard/generate", json={"story_version_id": source_id})
    assert generated.status_code == 200
    board = generated.json()["data"]
    assert board["current_version"] == 1
    assert board["source_story_version_id"] == source_id
    assert board["stale"] is False
    scene = board["scenes"][0]
    assert scene["scene_order"] == 1
    assert scene["location_id"] == location["id"]
    assert scene["time_of_day"] == "NIGHT"
    assert scene["character_ids"] == [character["id"]]
    assert scene["dialogue"][0]["line"] == "I hear you."

    shot_one = client.post(f"/api/v1/scenes/{scene['id']}/shots", json={"camera_angle": "Eye level", "shot_size": "Medium", "action": "Mira turns", "duration_seconds": 7, "character_positions": [{"character": "Mira", "position": "left of frame"}]})
    assert shot_one.status_code == 201
    shot_two = client.post(f"/api/v1/scenes/{scene['id']}/shots", json={"camera_angle": "Close-up", "duration_seconds": 5})
    assert shot_two.status_code == 201
    board = shot_two.json()["data"]
    assert board["scenes"][0]["duration_seconds"] == 12
    shot_ids = [shot["id"] for shot in board["scenes"][0]["shots"]]
    reordered = client.post(f"/api/v1/scenes/{scene['id']}/shots/reorder", json={"ordered_ids": list(reversed(shot_ids))})
    assert [shot["id"] for shot in reordered.json()["data"]["scenes"][0]["shots"]] == list(reversed(shot_ids))
    assert client.post(f"/api/v1/scenes/{scene['id']}/shots/reorder", json={"ordered_ids": [shot_ids[0], shot_ids[0]]}).status_code == 422
    versions = client.get(f"/api/v1/storyboards/{board['id']}/versions").json()["data"]
    assert [version["version_number"] for version in versions] == [4, 3, 2, 1]
    assert len(versions[0]["snapshot"]["scenes"][0]["shots"]) == 2
    assert client.post(f"/api/v1/scenes/{scene['id']}/shots", json={"character_positions": [{"character": "Unknown", "position": "center"}]}).status_code == 422
    current_board_version = client.get(f"/api/v1/storyboards/{board['id']}/versions").json()["data"][0]
    board_approval = client.post(f"/api/v1/storyboards/{board['id']}/versions/{current_board_version['id']}/approval")
    assert board_approval.status_code == 201

    manual = client.post(f"/api/v1/episodes/{episode['id']}/scenes", json={"title": "EXT. Observatory - DAWN", "character_ids": [character["id"]], "duration_seconds": 30})
    assert manual.status_code == 201
    board = manual.json()["data"]
    scenes = board["scenes"]
    reordered_scenes = client.post(f"/api/v1/episodes/{episode['id']}/scenes/reorder", json={"ordered_ids": [scenes[1]["id"], scenes[0]["id"]]})
    assert [item["scene_order"] for item in reordered_scenes.json()["data"]["scenes"]] == [1, 2]
    assert [item["id"] for item in reordered_scenes.json()["data"]["scenes"]] == [scenes[1]["id"], scenes[0]["id"]]
    assert client.patch(f"/api/v1/scenes/{scenes[0]['id']}", json={"location_id": str(uuid.uuid4())}).status_code == 422
    latest = client.get(f"/api/v1/storyboards/{board['id']}/versions").json()["data"][0]
    review = client.post(f"/api/v1/storyboards/{board['id']}/versions/{latest['id']}/approval")
    assert review.status_code == 201
    assert review.json()["data"]["storyboard_version_id"] == latest["id"]
    approved_review = client.post(f"/api/v1/approvals/{review.json()['data']['id']}/decision", json={"decision": "approved"})
    assert approved_review.json()["data"]["decision"] == "approved"

    story_edit = client.patch(f"/api/v1/stories/{story_id}/sections", json={"section": "logline", "value": "Mira answers a signal that can see the future."})
    assert story_edit.status_code == 200
    stale = client.get(f"/api/v1/episodes/{episode['id']}/storyboard").json()["data"]
    assert stale["stale"] is True
    refreshed_approvals = client.get(f"/api/v1/approvals?project_id={project['id']}").json()["data"]
    stale_review = next(item for item in refreshed_approvals if item["id"] == review.json()["data"]["id"])
    assert stale_review["decision"] == "stale"
    current_version = client.get(f"/api/v1/storyboards/{board['id']}/versions").json()["data"][0]
    assert client.post(f"/api/v1/storyboards/{board['id']}/versions/{current_version['id']}/approval").status_code == 409
    assert story_id
