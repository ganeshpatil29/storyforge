from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Asset, Episode, Project
from .repositories import EpisodeRepository, ProjectRepository
from .schemas import EpisodeCreate, EpisodeUpdate, ProjectCreate, ProjectUpdate
from .storage import ProjectStorageService


class ProjectService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.projects = ProjectRepository(session)

    def list_projects(self, search: str | None = None, status: str | None = "active") -> list[Project]:
        return self.projects.list(search, status)

    def get_project(self, project_id: str) -> Project:
        project = self.projects.get(project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        return project

    def create_project(self, data: ProjectCreate) -> Project:
        with self.session.begin():
            project = self.projects.create(data)
            ProjectStorageService().project_root(project.id, create=True)
        return project

    def update_project(self, project_id: str, data: ProjectUpdate) -> Project:
        changes = data.model_dump(exclude_unset=True)
        if not changes:
            raise HTTPException(status_code=422, detail="At least one project field must be provided.")
        with self.session.begin():
            project = self.get_project(project_id)
            project = self.projects.update(project, data)
        return project

    def set_project_status(self, project_id: str, status: str) -> Project:
        with self.session.begin():
            project = self.get_project(project_id)
            project.status = status
            self.session.flush()
        return project

    def delete_project(self, project_id: str) -> None:
        with self.session.begin():
            project = self.get_project(project_id)
            asset_count = self.session.scalar(select(func.count()).select_from(Asset).where(Asset.project_id == project_id)) or 0
            if asset_count:
                raise HTTPException(status_code=409, detail="Delete or move this project's assets before deleting the project.")
            self.projects.delete(project)


class EpisodeService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.projects = ProjectRepository(session)
        self.episodes = EpisodeRepository(session)

    def list_episodes(self, project_id: str) -> list[tuple[Episode, int]]:
        if self.projects.get(project_id) is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        return [(episode, self.episodes.progress(episode.id)) for episode in self.episodes.list(project_id)]

    def get_episode(self, project_id: str, episode_id: str) -> tuple[Episode, int]:
        episode = self.episodes.get(episode_id)
        if episode is None or episode.project_id != project_id:
            raise HTTPException(status_code=404, detail="Episode not found.")
        return episode, self.episodes.progress(episode.id)

    def create_episode(self, project_id: str, data: EpisodeCreate) -> tuple[Episode, int]:
        with self.session.begin():
            project = self.projects.get(project_id)
            if project is None:
                raise HTTPException(status_code=404, detail="Project not found.")
            if project.status == "archived":
                raise HTTPException(status_code=409, detail="Restore this project before adding episodes.")
            episode = self.episodes.create(project_id, data)
        return episode, 0

    def update_episode(self, project_id: str, episode_id: str, data: EpisodeUpdate) -> tuple[Episode, int]:
        if not data.model_dump(exclude_unset=True):
            raise HTTPException(status_code=422, detail="At least one episode field must be provided.")
        with self.session.begin():
            episode = self.episodes.get(episode_id)
            if episode is None or episode.project_id != project_id:
                raise HTTPException(status_code=404, detail="Episode not found.")
            episode = self.episodes.update(episode, data)
        return episode, self.episodes.progress(episode.id)

    def delete_episode(self, project_id: str, episode_id: str) -> None:
        with self.session.begin():
            episode = self.episodes.get(episode_id)
            if episode is None or episode.project_id != project_id:
                raise HTTPException(status_code=404, detail="Episode not found.")
            self.episodes.delete(episode)
