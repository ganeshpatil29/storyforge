from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Approval, Episode, Project, Provider, Story, StoryboardVersion, StoryVersion
from .providers import OllamaAdapter, provider_registry
from .story_prompts import section_prompt, story_prompt
from .story_schemas import StoryContent, StoryEditRequest, StoryGenerateRequest


class StoryService:
    editable_sections = set(StoryContent.model_fields)

    def __init__(self, session: Session) -> None:
        self.session = session

    def _get_story(self, story_id: str) -> Story:
        story = self.session.get(Story, story_id)
        if story is None:
            raise HTTPException(status_code=404, detail="Story not found.")
        return story

    def _current_version(self, story: Story) -> StoryVersion:
        version = self.session.scalar(select(StoryVersion).where(StoryVersion.story_id == story.id, StoryVersion.version_number == story.current_version))
        if version is None:
            raise HTTPException(status_code=409, detail="Story has no saved version.")
        return version

    def list(self, project_id: str) -> list[Story]:
        if self.session.get(Project, project_id) is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        return list(self.session.scalars(select(Story).where(Story.project_id == project_id).order_by(Story.updated_at.desc())))

    def get(self, story_id: str) -> tuple[Story, StoryVersion]:
        story = self._get_story(story_id)
        return story, self._current_version(story)

    def versions(self, story_id: str) -> list[StoryVersion]:
        story = self._get_story(story_id)
        return list(self.session.scalars(select(StoryVersion).where(StoryVersion.story_id == story.id).order_by(StoryVersion.version_number.desc())))

    def get_version(self, story_id: str, version_id: str) -> tuple[Story, StoryVersion]:
        story = self._get_story(story_id)
        version = self.session.scalar(select(StoryVersion).where(StoryVersion.id == version_id, StoryVersion.story_id == story.id))
        if version is None:
            raise HTTPException(status_code=404, detail="Story version not found.")
        return story, version

    def _new_version(self, story: Story, content: dict, input_data: dict, provider_key: str, provider_model: str) -> StoryVersion:
        version_number = story.current_version + 1
        version = StoryVersion(story_id=story.id, version_number=version_number, input_data=input_data, content=content, provider_key=provider_key, provider_model=provider_model)
        self.session.add(version)
        self.session.flush()
        story.current_version = version_number
        for approval in self.session.scalars(select(Approval).where(Approval.story_version_id.is_not(None), Approval.decision == "pending")):
            approved_version = self.session.get(StoryVersion, approval.story_version_id)
            if approved_version and approved_version.story_id == story.id:
                approval.decision = "stale"
        screenplay_versions = select(StoryVersion.id).where(StoryVersion.story_id == story.id)
        storyboard_approvals = select(Approval).join(StoryboardVersion, Approval.storyboard_version_id == StoryboardVersion.id).where(StoryboardVersion.source_story_version_id.in_(screenplay_versions), Approval.decision.in_(("pending", "approved")))
        for approval in self.session.scalars(storyboard_approvals):
            approval.decision = "stale"
        self.session.flush()
        return version

    def _ollama(self, model: str, timeout_seconds: int) -> tuple[OllamaAdapter, str | None]:
        health = provider_registry.require_available(self.session, "ollama")
        if model not in health.get("models", []):
            raise HTTPException(status_code=409, detail="Selected Ollama model is not installed locally. Refresh provider status and choose an installed model.")
        provider = self.session.scalar(select(Provider).where(Provider.key == "ollama"))
        configuration = dict(provider.configuration or {}) if provider else {}
        return OllamaAdapter(), configuration.get("base_url")

    def _model_output(self, model: str, prompt: str, timeout_seconds: int, output_schema: dict | None = None) -> dict:
        adapter, base_url = self._ollama(model, timeout_seconds)
        try:
            result = adapter.generate(base_url, model, prompt, output_schema or StoryContent.model_json_schema(), timeout_seconds)
            return result
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except (RuntimeError, OSError) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @staticmethod
    def _validate_content(raw: dict, *, status_code: int = 502) -> dict:
        try:
            return StoryContent.model_validate(raw).model_dump(mode="json")
        except ValidationError as exc:
            message = "The local model returned a story that did not match the required structure." if status_code == 502 else "Edited section does not match the required story structure."
            raise HTTPException(status_code=status_code, detail=message, headers={"X-Story-Validation-Errors": str(len(exc.errors()))}) from exc

    def generate(self, project_id: str, data: StoryGenerateRequest) -> tuple[Story, StoryVersion]:
        project = self.session.get(Project, project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        if project.status == "archived":
            raise HTTPException(status_code=409, detail="Restore this project before creating a story.")
        if data.episode_id:
            episode = self.session.get(Episode, data.episode_id)
            if episode is None or episode.project_id != project_id:
                raise HTTPException(status_code=404, detail="Episode not found in the requested project.")
        brief = data.model_dump(exclude={"model", "timeout_seconds"})
        raw = self._model_output(data.model, story_prompt(brief), data.timeout_seconds)
        content = self._validate_content(raw)
        try:
            with self.session.begin():
                story = Story(project_id=project_id, episode_id=data.episode_id, title=data.title, current_version=0)
                self.session.add(story)
                self.session.flush()
                version = self._new_version(story, content, brief, "ollama", data.model)
            return story, version
        except Exception:
            self.session.rollback()
            raise

    def edit(self, story_id: str, data: StoryEditRequest) -> tuple[Story, StoryVersion]:
        if data.section not in self.editable_sections:
            raise HTTPException(status_code=422, detail="Unknown story section.")
        story = self._get_story(story_id)
        current = self._current_version(story)
        updated = {**current.content, data.section: data.value}
        content = self._validate_content(updated, status_code=422)
        self.session.commit()
        with self.session.begin():
            version = self._new_version(story, content, current.input_data, "human", "manual edit")
        return story, version

    def regenerate(self, story_id: str, section: str, model: str, timeout_seconds: int) -> tuple[Story, StoryVersion]:
        if section not in self.editable_sections:
            raise HTTPException(status_code=422, detail="Unknown story section.")
        story = self._get_story(story_id)
        current = self._current_version(story)
        schema = StoryContent.model_json_schema()
        single_field_schema: dict[str, Any] = {"type": "object", "properties": {section: schema["properties"][section]}, "required": [section], "additionalProperties": False}
        if "$defs" in schema:
            single_field_schema["$defs"] = schema["$defs"]
        prompt = section_prompt(current.input_data, current.content, section)
        raw = self._model_output(model, prompt, timeout_seconds, single_field_schema)
        if section not in raw or set(raw) != {section}:
            raise HTTPException(status_code=502, detail="The local model returned fields outside the requested story section.")
        updated = self._validate_content({**current.content, section: raw[section]})
        with self.session.begin():
            version = self._new_version(story, updated, current.input_data, "ollama", model)
        return story, version
