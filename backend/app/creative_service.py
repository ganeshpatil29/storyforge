from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .creative_schemas import (AssetAssignmentCreate, CharacterCreate, CharacterRead, CharacterUpdate, CharacterVersionRead,
    CreativeAssetAssignmentRead, CreativeDependencyCreate, CreativeDependencyRead, CostumeCreate, CostumeRead,
    CostumeUpdate, CostumeVersionRead, LocationCreate, LocationRead, LocationUpdate, LocationVersionRead)
from .models import (Approval, Asset, AssetVersion, Character, CharacterCostume, CharacterVersion, CreativeAssetAssignment,
    CreativeDependency, CostumeVersion, Episode, Location, LocationVersion, Project, now_utc)
from .models import VoiceProfile


class CreativeStudioService:
    OWNER_TYPES = {"character", "costume", "location"}

    def __init__(self, session: Session) -> None:
        self.session = session

    def _owner(self, owner_type: str, owner_id: str):
        model = {"character": Character, "costume": CharacterCostume, "location": Location}.get(owner_type)
        if model is None:
            raise HTTPException(status_code=422, detail="Unsupported creative asset owner type.")
        owner = self.session.get(model, owner_id)
        if owner is None:
            raise HTTPException(status_code=404, detail=f"{owner_type.title()} not found.")
        if owner_type == "costume":
            character = self.session.get(Character, owner.character_id)
            if character is None:
                raise HTTPException(status_code=404, detail="Costume's character was not found.")
            return owner, character.project_id
        return owner, owner.project_id

    def _version(self, owner_type: str, owner_id: str, version_id: str | None = None):
        owner, _project_id = self._owner(owner_type, owner_id)
        model = {"character": CharacterVersion, "costume": CostumeVersion, "location": LocationVersion}[owner_type]
        parent_column = {"character": CharacterVersion.character_id, "costume": CostumeVersion.costume_id, "location": LocationVersion.location_id}[owner_type]
        query = select(model).where(parent_column == owner.id)
        if version_id:
            query = query.where(model.id == version_id)
        else:
            query = query.where(model.version_number == owner.current_version)
        version = self.session.scalar(query)
        if version is None:
            raise HTTPException(status_code=404, detail="Creative profile version not found.")
        return owner, version

    def _create_profile_version(self, owner_type: str, owner, profile: dict, previous_id: str | None = None):
        model, parent_name = {"character": (CharacterVersion, "character_id"), "costume": (CostumeVersion, "costume_id"), "location": (LocationVersion, "location_id")}[owner_type]
        number = owner.current_version + 1 if previous_id else 1
        version = model(**{parent_name: owner.id, "version_number": number, "profile": profile})
        self.session.add(version)
        self.session.flush()
        owner.current_version = number
        if previous_id:
            approval_column = {"character": Approval.character_version_id, "costume": Approval.costume_version_id, "location": Approval.location_version_id}[owner_type]
            for approval in self.session.scalars(select(Approval).where(approval_column == previous_id, Approval.decision == "pending")):
                approval.decision = "stale"
                approval.updated_at = now_utc()
            old_assignments = list(self.session.scalars(select(CreativeAssetAssignment).where(CreativeAssetAssignment.owner_type == owner_type, CreativeAssetAssignment.owner_id == owner.id, CreativeAssetAssignment.owner_version_id == previous_id)))
            for assignment in old_assignments:
                self.session.add(CreativeAssetAssignment(project_id=assignment.project_id, owner_type=owner_type, owner_id=owner.id, owner_version_id=version.id, asset_id=assignment.asset_id, asset_version_id=assignment.asset_version_id, purpose=assignment.purpose))
        return version

    def _asset_reads(self, owner_type: str, owner_id: str, version_id: str) -> list[CreativeAssetAssignmentRead]:
        records = self.session.scalars(select(CreativeAssetAssignment).where(CreativeAssetAssignment.owner_type == owner_type, CreativeAssetAssignment.owner_id == owner_id, CreativeAssetAssignment.owner_version_id == version_id).order_by(CreativeAssetAssignment.created_at))
        results = []
        for record in records:
            asset = self.session.get(Asset, record.asset_id)
            version = self.session.get(AssetVersion, record.asset_version_id)
            if not asset or not version:
                continue
            results.append(CreativeAssetAssignmentRead(id=record.id, owner_type=owner_type, owner_id=owner_id, owner_version_id=version_id, asset_id=asset.id, asset_version_id=version.id, asset_type=asset.asset_type, original_filename=asset.original_filename, mime_type=version.mime_type, current_asset_version=asset.current_version, assigned_asset_version=version.version_number, purpose=record.purpose, download_url=f"/api/v1/assets/{asset.id}/download" if version.version_number == asset.current_version else f"/api/v1/assets/{asset.id}/versions/{version.version_number}/download"))
        return results

    def _dependencies(self, owner_type: str, owner_id: str) -> list[CreativeDependencyRead]:
        records = self.session.scalars(select(CreativeDependency).where(CreativeDependency.source_type == owner_type, CreativeDependency.source_id == owner_id).order_by(CreativeDependency.created_at))
        result = []
        for item in records:
            target, _project_id = self._owner(item.target_type, item.target_id)
            result.append(CreativeDependencyRead(id=item.id, project_id=item.project_id, source_type=item.source_type, source_id=item.source_id, target_type=item.target_type, target_id=item.target_id, relation=item.relation, target_name=target.name, created_at=item.created_at))
        return result

    def _costume_read(self, costume: CharacterCostume) -> CostumeRead:
        _, current = self._version("costume", costume.id)
        history = list(self.session.scalars(select(CostumeVersion).where(CostumeVersion.costume_id == costume.id).order_by(CostumeVersion.version_number.desc())))
        return CostumeRead(id=costume.id, character_id=costume.character_id, name=costume.name, current_version=costume.current_version, version=CostumeVersionRead(id=current.id, costume_id=current.costume_id, version_number=current.version_number, profile=current.profile, created_at=current.created_at), history=[CostumeVersionRead(id=v.id, costume_id=v.costume_id, version_number=v.version_number, profile=v.profile, created_at=v.created_at) for v in history], assets=self._asset_reads("costume", costume.id, current.id))

    def _character_read(self, character: Character) -> CharacterRead:
        _, current = self._version("character", character.id)
        versions = list(self.session.scalars(select(CharacterVersion).where(CharacterVersion.character_id == character.id).order_by(CharacterVersion.version_number.desc())))
        costumes = list(self.session.scalars(select(CharacterCostume).where(CharacterCostume.character_id == character.id).order_by(CharacterCostume.created_at)))
        return CharacterRead(id=character.id, project_id=character.project_id, name=character.name, current_version=character.current_version,
            version=CharacterVersionRead(id=current.id, character_id=current.character_id, version_number=current.version_number, profile=current.profile, created_at=current.created_at),
            history=[CharacterVersionRead(id=v.id, character_id=v.character_id, version_number=v.version_number, profile=v.profile, created_at=v.created_at) for v in versions],
            costumes=[self._costume_read(costume) for costume in costumes], assets=self._asset_reads("character", character.id, current.id), dependencies=self._dependencies("character", character.id), created_at=character.created_at, updated_at=character.updated_at)

    def _location_read(self, location: Location) -> LocationRead:
        _, current = self._version("location", location.id)
        versions = list(self.session.scalars(select(LocationVersion).where(LocationVersion.location_id == location.id).order_by(LocationVersion.version_number.desc())))
        return LocationRead(id=location.id, project_id=location.project_id, name=location.name, current_version=location.current_version,
            version=LocationVersionRead(id=current.id, location_id=current.location_id, version_number=current.version_number, profile=current.profile, created_at=current.created_at),
            history=[LocationVersionRead(id=v.id, location_id=v.location_id, version_number=v.version_number, profile=v.profile, created_at=v.created_at) for v in versions],
            assets=self._asset_reads("location", location.id, current.id), dependencies=self._dependencies("location", location.id), created_at=location.created_at, updated_at=location.updated_at)

    def list_characters(self, project_id: str) -> list[CharacterRead]:
        if self.session.get(Project, project_id) is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        return [self._character_read(item) for item in self.session.scalars(select(Character).where(Character.project_id == project_id).order_by(Character.name))]

    def get_character(self, character_id: str) -> CharacterRead:
        return self._character_read(self._owner("character", character_id)[0])

    def create_character(self, project_id: str, data: CharacterCreate) -> CharacterRead:
        with self.session.begin():
            project = self.session.get(Project, project_id)
            if not project:
                raise HTTPException(status_code=404, detail="Project not found.")
            if project.status == "archived":
                raise HTTPException(status_code=409, detail="Restore this project before adding characters.")
            character = Character(project_id=project_id, name=data.name)
            self.session.add(character)
            self.session.flush()
            self._create_profile_version("character", character, data.model_dump(exclude={"name"}))
        return self._character_read(character)

    def update_character(self, character_id: str, data: CharacterUpdate) -> CharacterRead:
        character, current = self._version("character", character_id)
        changes = data.model_dump(exclude_unset=True)
        if not changes:
            raise HTTPException(status_code=422, detail="At least one character field must be provided.")
        profile = {**current.profile, **{key: value for key, value in changes.items() if key != "name"}}
        self.session.commit()
        with self.session.begin():
            character = self.session.get(Character, character_id)
            if "name" in changes:
                character.name = changes["name"]
            self._create_profile_version("character", character, profile, current.id)
        return self._character_read(character)

    def assign_character_voice(self, character_id: str, voice_profile_id: str) -> CharacterRead:
        character, current = self._version("character", character_id)
        voice = self.session.get(VoiceProfile, voice_profile_id)
        if voice is None or voice.project_id != character.project_id:
            raise HTTPException(status_code=422, detail="Voice profile must belong to the character's project.")
        profile = {**current.profile, "voice_assignment": voice.id}
        self.session.commit()
        with self.session.begin():
            character = self.session.get(Character, character_id)
            self._create_profile_version("character", character, profile, current.id)
        return self._character_read(character)

    def character_versions(self, character_id: str) -> list[CharacterVersionRead]:
        self._owner("character", character_id)
        return [CharacterVersionRead(id=v.id, character_id=v.character_id, version_number=v.version_number, profile=v.profile, created_at=v.created_at) for v in self.session.scalars(select(CharacterVersion).where(CharacterVersion.character_id == character_id).order_by(CharacterVersion.version_number.desc()))]

    def create_costume(self, character_id: str, data: CostumeCreate) -> CostumeRead:
        character, _project_id = self._owner("character", character_id)
        if character.current_version <= 0:
            raise HTTPException(status_code=409, detail="Character profile is not initialized.")
        self.session.commit()
        with self.session.begin():
            costume = CharacterCostume(character_id=character_id, name=data.name)
            self.session.add(costume)
            self.session.flush()
            self._create_profile_version("costume", costume, data.model_dump(exclude={"name"}))
        return self._costume_read(costume)

    def update_costume(self, costume_id: str, data: CostumeUpdate) -> CostumeRead:
        costume, current = self._version("costume", costume_id)
        changes = data.model_dump(exclude_unset=True)
        if not changes:
            raise HTTPException(status_code=422, detail="At least one costume field must be provided.")
        profile = {**current.profile, **{key: value for key, value in changes.items() if key != "name"}}
        self.session.commit()
        with self.session.begin():
            costume = self.session.get(CharacterCostume, costume_id)
            if "name" in changes:
                costume.name = changes["name"]
            self._create_profile_version("costume", costume, profile, current.id)
        return self._costume_read(costume)

    def create_location(self, project_id: str, data: LocationCreate) -> LocationRead:
        with self.session.begin():
            project = self.session.get(Project, project_id)
            if not project:
                raise HTTPException(status_code=404, detail="Project not found.")
            if project.status == "archived":
                raise HTTPException(status_code=409, detail="Restore this project before adding locations.")
            location = Location(project_id=project_id, name=data.name)
            self.session.add(location)
            self.session.flush()
            self._create_profile_version("location", location, data.model_dump(exclude={"name"}))
        return self._location_read(location)

    def list_locations(self, project_id: str) -> list[LocationRead]:
        if self.session.get(Project, project_id) is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        return [self._location_read(item) for item in self.session.scalars(select(Location).where(Location.project_id == project_id).order_by(Location.name))]

    def get_location(self, location_id: str) -> LocationRead:
        return self._location_read(self._owner("location", location_id)[0])

    def update_location(self, location_id: str, data: LocationUpdate) -> LocationRead:
        location, current = self._version("location", location_id)
        changes = data.model_dump(exclude_unset=True)
        if not changes:
            raise HTTPException(status_code=422, detail="At least one location field must be provided.")
        profile = {**current.profile, **{key: value for key, value in changes.items() if key != "name"}}
        self.session.commit()
        with self.session.begin():
            location = self.session.get(Location, location_id)
            if "name" in changes:
                location.name = changes["name"]
            self._create_profile_version("location", location, profile, current.id)
        return self._location_read(location)

    def location_versions(self, location_id: str) -> list[LocationVersionRead]:
        self._owner("location", location_id)
        return [LocationVersionRead(id=v.id, location_id=v.location_id, version_number=v.version_number, profile=v.profile, created_at=v.created_at) for v in self.session.scalars(select(LocationVersion).where(LocationVersion.location_id == location_id).order_by(LocationVersion.version_number.desc()))]

    def list_assignments(self, owner_type: str, owner_id: str, version_id: str | None = None) -> list[CreativeAssetAssignmentRead]:
        _owner, _project_id = self._owner(owner_type, owner_id)
        if version_id is None:
            _owner, version = self._version(owner_type, owner_id)
            version_id = version.id
        return self._asset_reads(owner_type, owner_id, version_id)

    def add_assignment(self, data: AssetAssignmentCreate) -> CreativeAssetAssignmentRead:
        owner, project_id = self._owner(data.owner_type, data.owner_id)
        _owner, version = self._version(data.owner_type, data.owner_id, data.owner_version_id)
        if version.id != data.owner_version_id or version.version_number != owner.current_version:
            raise HTTPException(status_code=409, detail="Assets can only be assigned to the current profile version.")
        asset_version = self.session.get(AssetVersion, data.asset_version_id)
        if not asset_version:
            raise HTTPException(status_code=404, detail="Asset version not found.")
        asset = self.session.get(Asset, asset_version.asset_id)
        if not asset or asset.project_id != project_id:
            raise HTTPException(status_code=404, detail="Assets must belong to the same project as their character or location.")
        if data.purpose == "reference_image" and asset.asset_type not in {"image", "rendered_scene"}:
            raise HTTPException(status_code=422, detail="A reference image assignment requires an image asset.")
        if data.purpose in {"model_reference", "rig_reference"} and asset.asset_type not in {"model_3d", "blender"}:
            raise HTTPException(status_code=422, detail="A model or rig reference requires a 3D model or Blender file asset.")
        if data.purpose == "blender_asset" and asset.asset_type != "blender":
            raise HTTPException(status_code=422, detail="A Blender asset assignment requires a Blender file.")
        assignment = CreativeAssetAssignment(project_id=project_id, owner_type=data.owner_type, owner_id=data.owner_id, owner_version_id=data.owner_version_id, asset_id=asset.id, asset_version_id=asset_version.id, purpose=data.purpose)
        self.session.add(assignment)
        try:
            self.session.commit()
        except IntegrityError as exc:
            self.session.rollback()
            raise HTTPException(status_code=409, detail="This asset version is already assigned for that purpose.") from exc
        return self._asset_reads(data.owner_type, data.owner_id, data.owner_version_id)[-1]

    def remove_assignment(self, assignment_id: str) -> None:
        assignment = self.session.get(CreativeAssetAssignment, assignment_id)
        if not assignment:
            raise HTTPException(status_code=404, detail="Creative asset assignment not found.")
        self.session.delete(assignment)
        self.session.commit()

    def list_dependencies(self, owner_type: str, owner_id: str) -> list[CreativeDependencyRead]:
        self._owner(owner_type, owner_id)
        return self._dependencies(owner_type, owner_id)

    def add_dependency(self, data: CreativeDependencyCreate) -> CreativeDependencyRead:
        source, source_project = self._owner(data.source_type, data.source_id)
        target, target_project = self._owner(data.target_type, data.target_id)
        if source.id == target.id and data.source_type == data.target_type:
            raise HTTPException(status_code=422, detail="A profile cannot depend on itself.")
        if source_project != target_project:
            raise HTTPException(status_code=422, detail="Dependencies must remain within one project.")
        frontier = [(data.target_type, data.target_id)]
        visited = set()
        while frontier:
            item_type, item_id = frontier.pop()
            if (item_type, item_id) == (data.source_type, data.source_id):
                raise HTTPException(status_code=409, detail="This dependency would create a cycle.")
            if (item_type, item_id) in visited:
                continue
            visited.add((item_type, item_id))
            frontier.extend(self.session.execute(select(CreativeDependency.target_type, CreativeDependency.target_id).where(CreativeDependency.source_type == item_type, CreativeDependency.source_id == item_id)).all())
        record = CreativeDependency(project_id=source_project, source_type=data.source_type, source_id=source.id, target_type=data.target_type, target_id=target.id, relation=data.relation)
        self.session.add(record)
        try:
            self.session.commit()
        except IntegrityError as exc:
            self.session.rollback()
            raise HTTPException(status_code=409, detail="This dependency is already recorded.") from exc
        return CreativeDependencyRead(id=record.id, project_id=record.project_id, source_type=record.source_type, source_id=record.source_id, target_type=record.target_type, target_id=record.target_id, relation=record.relation, target_name=target.name, created_at=record.created_at)

    def remove_dependency(self, dependency_id: str) -> None:
        item = self.session.get(CreativeDependency, dependency_id)
        if not item:
            raise HTTPException(status_code=404, detail="Creative dependency not found.")
        self.session.delete(item)
        self.session.commit()
