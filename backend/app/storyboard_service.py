from __future__ import annotations

import re

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from .models import Approval, AssetVersion, Character, Episode, Location, ProductionScene, Project, Story, Storyboard, StoryboardShot, StoryboardVersion, StoryVersion, now_utc
from .storyboard_schemas import GenerateStoryboardRequest, SceneCreate, SceneRead, SceneUpdate, ShotCreate, ShotRead, ShotUpdate, StoryboardRead, StoryboardVersionRead


class StoryboardService:
    def __init__(self, session: Session):
        self.session = session

    def _episode(self, episode_id: str) -> tuple[Episode, Project]:
        episode = self.session.get(Episode, episode_id)
        if episode is None:
            raise HTTPException(status_code=404, detail="Episode not found.")
        project = self.session.get(Project, episode.project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        return episode, project

    def _board(self, storyboard_id: str) -> Storyboard:
        board = self.session.scalar(select(Storyboard).options(selectinload(Storyboard.scenes).selectinload(ProductionScene.shots), selectinload(Storyboard.scenes).selectinload(ProductionScene.characters)).where(Storyboard.id == storyboard_id).execution_options(populate_existing=True))
        if board is None:
            raise HTTPException(status_code=404, detail="Storyboard not found.")
        return board

    def _board_for_episode(self, episode_id: str, create: bool = False) -> Storyboard:
        self._episode(episode_id)
        board = self.session.scalar(select(Storyboard).where(Storyboard.episode_id == episode_id))
        if board is None and create:
            board = Storyboard(episode_id=episode_id)
            self.session.add(board)
            self.session.flush()
        if board is None:
            raise HTTPException(status_code=404, detail="No storyboard exists for this episode yet.")
        return self._board(board.id)

    @staticmethod
    def _scene_read(scene: ProductionScene) -> SceneRead:
        shot_reads = [ShotRead(id=shot.id, shot_order=shot.shot_order, camera_angle=shot.camera_angle, camera_movement=shot.camera_movement, shot_size=shot.shot_size, character_positions=shot.character_positions or [], action=shot.action, expression=shot.expression, duration_seconds=shot.duration_seconds, storyboard_asset_version_id=shot.storyboard_asset_version_id) for shot in sorted(scene.shots, key=lambda item: item.shot_order)]
        duration = sum(shot.duration_seconds for shot in shot_reads) if shot_reads else scene.duration_seconds
        return SceneRead(id=scene.id, scene_order=scene.scene_order, title=scene.title, location_id=scene.location_id, location_name=scene.location_name, time_of_day=scene.time_of_day, description=scene.description, character_ids=[character.id for character in scene.characters], duration_seconds=duration, dialogue=scene.dialogue or [], narration=scene.narration or [], sound_requirements=scene.sound_requirements or [], shots=shot_reads)

    def _source_info(self, board: Storyboard) -> tuple[int | None, bool]:
        if not board.source_story_version_id:
            return None, False
        source = self.session.get(StoryVersion, board.source_story_version_id)
        if source is None:
            return None, True
        story = self.session.get(Story, source.story_id)
        return source.version_number, story is None or story.current_version != source.version_number

    def _read(self, board: Storyboard) -> StoryboardRead:
        episode, project = self._episode(board.episode_id)
        del episode
        version_number, stale = self._source_info(board)
        return StoryboardRead(id=board.id, episode_id=board.episode_id, project_id=project.id, current_version=board.current_version, source_story_version_id=board.source_story_version_id, source_story_version_number=version_number, stale=stale, scenes=[self._scene_read(item) for item in sorted(board.scenes, key=lambda scene: scene.scene_order)], updated_at=board.updated_at)

    def get(self, episode_id: str) -> StoryboardRead:
        return self._read(self._board_for_episode(episode_id))

    def _checkpoint(self, board: Storyboard, source_story_version_id: str | None = None) -> None:
        if source_story_version_id is not None:
            board.source_story_version_id = source_story_version_id
        board.current_version += 1
        board.updated_at = now_utc()
        self.session.flush()
        snapshot = self._read(board).model_dump(mode="json")
        self.session.add(StoryboardVersion(storyboard_id=board.id, version_number=board.current_version, source_story_version_id=board.source_story_version_id, snapshot=snapshot))
        for approval in self.session.scalars(select(Approval).where(Approval.storyboard_version_id.is_not(None), Approval.decision == "pending")):
            old_version = self.session.get(StoryboardVersion, approval.storyboard_version_id)
            if old_version and old_version.storyboard_id == board.id:
                approval.decision = "stale"

    @staticmethod
    def _parse_heading(heading: str) -> tuple[str, str]:
        parts = re.split(r"\s+-\s+", heading.strip(), maxsplit=1)
        location = re.sub(r"^(?:INT\.?|EXT\.?|INT\.?/EXT\.?|I/E\.?)\s+", "", parts[0].strip(), flags=re.IGNORECASE) if parts else heading.strip()
        return (location, parts[1].strip()) if len(parts) == 2 else (location, "")

    def generate(self, episode_id: str, request: GenerateStoryboardRequest) -> StoryboardRead:
        episode, project = self._episode(episode_id)
        source = self.session.get(StoryVersion, request.story_version_id)
        if source is None:
            raise HTTPException(status_code=404, detail="Screenplay version not found.")
        story = self.session.get(Story, source.story_id)
        if story is None or story.project_id != project.id or story.episode_id != episode.id:
            raise HTTPException(status_code=409, detail="The approved screenplay must belong to this episode.")
        approved = self.session.scalar(select(Approval.id).where(Approval.story_version_id == source.id, Approval.decision == "approved"))
        if not approved:
            raise HTTPException(status_code=409, detail="Only an approved screenplay version can generate a storyboard.")
        board = self._board_for_episode(episode_id, create=True)
        board.scenes.clear()
        self.session.flush()
        characters = list(self.session.scalars(select(Character).where(Character.project_id == project.id)))
        by_name = {character.name.casefold(): character for character in characters}
        locations = list(self.session.scalars(select(Location).where(Location.project_id == project.id)))
        location_by_name = {location.name.casefold(): location for location in locations}
        content = source.content or {}
        for index, item in enumerate(content.get("scenes", []), start=1):
            heading = str(item.get("heading", f"Scene {index}"))
            location_name, time_of_day = self._parse_heading(heading)
            matched_location = location_by_name.get(location_name.casefold())
            dialogue = item.get("dialogue", [])
            scene = ProductionScene(storyboard_id=board.id, scene_order=index, title=heading[:200], location_id=matched_location.id if matched_location else None, location_name=matched_location.name if matched_location else location_name[:200], time_of_day=time_of_day[:80], description=str(item.get("summary", "")), dialogue=dialogue, narration=item.get("narration_blocks", []), sound_requirements=[])
            mentioned = {str(line.get("character", "")).casefold() for line in dialogue if isinstance(line, dict)}
            scene.characters = [by_name[name] for name in mentioned if name in by_name]
            board.scenes.append(scene)
        if not board.scenes:
            raise HTTPException(status_code=422, detail="The approved screenplay has no scenes to break down.")
        self._checkpoint(board, source.id)
        self.session.commit()
        return self._read(self._board(board.id))

    def versions(self, storyboard_id: str) -> list[StoryboardVersionRead]:
        self._board(storyboard_id)
        records = self.session.scalars(select(StoryboardVersion).where(StoryboardVersion.storyboard_id == storyboard_id).order_by(StoryboardVersion.version_number.desc()))
        return [StoryboardVersionRead.model_validate(record) for record in records]

    def version(self, storyboard_id: str, version_id: str) -> StoryboardVersionRead:
        record = self.session.scalar(select(StoryboardVersion).where(StoryboardVersion.storyboard_id == storyboard_id, StoryboardVersion.id == version_id))
        if record is None:
            raise HTTPException(status_code=404, detail="Storyboard version not found.")
        return StoryboardVersionRead.model_validate(record)

    def _validate_location(self, project_id: str, location_id: str | None) -> Location | None:
        if location_id is None:
            return None
        location = self.session.get(Location, location_id)
        if location is None or location.project_id != project_id:
            raise HTTPException(status_code=422, detail="Location must belong to the storyboard project.")
        return location

    def _set_characters(self, scene: ProductionScene, project_id: str, ids: list[str]) -> None:
        if len(ids) != len(set(ids)):
            raise HTTPException(status_code=422, detail="Character IDs must be unique.")
        characters = list(self.session.scalars(select(Character).where(Character.id.in_(ids), Character.project_id == project_id))) if ids else []
        if len(characters) != len(ids):
            raise HTTPException(status_code=422, detail="Every scene character must belong to the storyboard project.")
        scene.characters = characters

    def create_scene(self, episode_id: str, data: SceneCreate) -> StoryboardRead:
        _episode, project = self._episode(episode_id)
        board = self._board_for_episode(episode_id, create=True)
        location = self._validate_location(project.id, data.location_id)
        if data.location_id and not data.location_name:
            data.location_name = location.name if location else ""
        order = max((scene.scene_order for scene in board.scenes), default=0) + 1
        scene = ProductionScene(storyboard_id=board.id, scene_order=order, **data.model_dump(exclude={"character_ids"}))
        self._set_characters(scene, project.id, data.character_ids)
        self.session.add(scene)
        self.session.flush()
        self._checkpoint(board)
        self.session.commit()
        return self._read(self._board(board.id))

    def update_scene(self, scene_id: str, data: SceneUpdate) -> StoryboardRead:
        scene = self.session.scalar(select(ProductionScene).options(selectinload(ProductionScene.storyboard)).where(ProductionScene.id == scene_id))
        if scene is None:
            raise HTTPException(status_code=404, detail="Scene not found.")
        board = self._board(scene.storyboard_id)
        _episode, project = self._episode(board.episode_id)
        edits = data.model_dump(exclude_unset=True)
        if "location_id" in edits:
            location = self._validate_location(project.id, edits["location_id"])
            if location and "location_name" not in edits:
                edits["location_name"] = location.name
        character_ids = edits.pop("character_ids", None)
        for key, value in edits.items():
            setattr(scene, key, value)
        if character_ids is not None:
            self._set_characters(scene, project.id, character_ids)
        self.session.flush()
        self._checkpoint(board)
        self.session.commit()
        return self._read(self._board(board.id))

    def delete_scene(self, scene_id: str) -> StoryboardRead:
        scene = self.session.get(ProductionScene, scene_id)
        if scene is None:
            raise HTTPException(status_code=404, detail="Scene not found.")
        board = self._board(scene.storyboard_id)
        board.scenes.remove(scene)
        self.session.delete(scene)
        self.session.flush()
        self._resequence_scenes(board)
        self._checkpoint(board)
        self.session.commit()
        return self._read(self._board(board.id))

    def reorder_scenes(self, episode_id: str, ordered_ids: list[str]) -> StoryboardRead:
        board = self._board_for_episode(episode_id)
        current = {scene.id: scene for scene in board.scenes}
        if len(ordered_ids) != len(current) or len(set(ordered_ids)) != len(ordered_ids) or set(ordered_ids) != set(current):
            raise HTTPException(status_code=422, detail="Scene order must include every scene exactly once.")
        for i, scene in enumerate(current.values(), start=100000):
            scene.scene_order = i
        self.session.flush()
        for i, scene_id in enumerate(ordered_ids, start=1):
            current[scene_id].scene_order = i
        self._checkpoint(board)
        self.session.commit()
        return self._read(self._board(board.id))

    def _resequence_scenes(self, board: Storyboard) -> None:
        scenes = sorted(board.scenes, key=lambda scene: scene.scene_order)
        for i, scene in enumerate(scenes, start=100000):
            scene.scene_order = i
        self.session.flush()
        for i, scene in enumerate(scenes, start=1):
            scene.scene_order = i

    def create_shot(self, scene_id: str, data: ShotCreate) -> StoryboardRead:
        scene = self.session.scalar(select(ProductionScene).options(selectinload(ProductionScene.storyboard)).where(ProductionScene.id == scene_id))
        if scene is None:
            raise HTTPException(status_code=404, detail="Scene not found.")
        board = self._board(scene.storyboard_id)
        _episode, project = self._episode(board.episode_id)
        self._validate_asset_reference(project.id, data.storyboard_asset_version_id)
        self._validate_positions(scene, data.character_positions)
        order = max((shot.shot_order for shot in scene.shots), default=0) + 1
        shot = StoryboardShot(scene_id=scene.id, shot_order=order, **data.model_dump())
        self.session.add(shot)
        self.session.flush()
        self._checkpoint(board)
        self.session.commit()
        return self._read(self._board(board.id))

    def update_shot(self, shot_id: str, data: ShotUpdate) -> StoryboardRead:
        shot = self.session.scalar(select(StoryboardShot).options(selectinload(StoryboardShot.scene)).where(StoryboardShot.id == shot_id))
        if shot is None:
            raise HTTPException(status_code=404, detail="Shot not found.")
        board = self._board(shot.scene.storyboard_id)
        _episode, project = self._episode(board.episode_id)
        edits = data.model_dump(exclude_unset=True)
        if "storyboard_asset_version_id" in edits:
            self._validate_asset_reference(project.id, edits["storyboard_asset_version_id"])
        if "character_positions" in edits:
            self._validate_positions(shot.scene, edits["character_positions"])
        for key, value in edits.items():
            setattr(shot, key, value)
        self.session.flush()
        self._checkpoint(board)
        self.session.commit()
        return self._read(self._board(board.id))

    def delete_shot(self, shot_id: str) -> StoryboardRead:
        shot = self.session.scalar(select(StoryboardShot).options(selectinload(StoryboardShot.scene)).where(StoryboardShot.id == shot_id))
        if shot is None:
            raise HTTPException(status_code=404, detail="Shot not found.")
        board = self._board(shot.scene.storyboard_id)
        scene = self.session.get(ProductionScene, shot.scene_id)
        scene.shots.remove(shot)
        self.session.delete(shot)
        self.session.flush()
        if scene:
            self._resequence_shots(scene)
        self._checkpoint(board)
        self.session.commit()
        return self._read(self._board(board.id))

    def reorder_shots(self, scene_id: str, ordered_ids: list[str]) -> StoryboardRead:
        scene = self.session.scalar(select(ProductionScene).options(selectinload(ProductionScene.storyboard)).where(ProductionScene.id == scene_id))
        if scene is None:
            raise HTTPException(status_code=404, detail="Scene not found.")
        board = self._board(scene.storyboard_id)
        current = {shot.id: shot for shot in scene.shots}
        if len(ordered_ids) != len(current) or len(set(ordered_ids)) != len(ordered_ids) or set(ordered_ids) != set(current):
            raise HTTPException(status_code=422, detail="Shot order must include every shot exactly once.")
        for i, shot in enumerate(current.values(), start=100000):
            shot.shot_order = i
        self.session.flush()
        for i, shot_id in enumerate(ordered_ids, start=1):
            current[shot_id].shot_order = i
        self._checkpoint(board)
        self.session.commit()
        return self._read(self._board(board.id))

    def _resequence_shots(self, scene: ProductionScene) -> None:
        shots = sorted(scene.shots, key=lambda shot: shot.shot_order)
        for i, shot in enumerate(shots, start=100000):
            shot.shot_order = i
        self.session.flush()
        for i, shot in enumerate(shots, start=1):
            shot.shot_order = i

    def _validate_asset_reference(self, project_id: str, version_id: str | None) -> None:
        if version_id is None:
            return
        version = self.session.get(AssetVersion, version_id)
        if version is None or version.asset.project_id != project_id:
            raise HTTPException(status_code=422, detail="Storyboard reference must be an asset version from this project.")

    @staticmethod
    def _validate_positions(scene: ProductionScene, positions: list[dict]) -> None:
        names = {character.name.casefold() for character in scene.characters}
        ids = {character.id for character in scene.characters}
        for item in positions:
            character_id = item.get("character_id")
            character_name = item.get("character")
            if character_id is not None and character_id not in ids:
                raise HTTPException(status_code=422, detail="Shot character positions must reference a character assigned to this scene.")
            if character_name is not None and str(character_name).casefold() not in names:
                raise HTTPException(status_code=422, detail="Shot character positions must reference a character assigned to this scene.")
            if character_id is None and character_name is None:
                raise HTTPException(status_code=422, detail="Every shot character position needs a character or character_id.")
