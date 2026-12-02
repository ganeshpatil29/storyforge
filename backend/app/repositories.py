from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Episode, Job, Project
from .schemas import EpisodeCreate, EpisodeUpdate, ProjectCreate, ProjectUpdate


class ProjectRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list(self, search: str | None = None, status: str | None = "active") -> list[Project]:
        query = select(Project).order_by(Project.updated_at.desc())
        if search:
            query = query.where(Project.name.ilike(f"%{search.strip()}%"))
        if status:
            query = query.where(Project.status == status)
        return list(self.session.scalars(query))

    def get(self, project_id: str) -> Project | None:
        return self.session.get(Project, project_id)

    def create(self, data: ProjectCreate) -> Project:
        project = Project(**data.model_dump())
        self.session.add(project)
        self.session.flush()
        return project

    def update(self, project: Project, data: ProjectUpdate) -> Project:
        for key, value in data.model_dump(exclude_unset=True).items():
            setattr(project, key, value)
        self.session.flush()
        return project

    def delete(self, project: Project) -> None:
        self.session.delete(project)


class EpisodeRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list(self, project_id: str) -> list[Episode]:
        return list(self.session.scalars(select(Episode).where(Episode.project_id == project_id).order_by(Episode.number)))

    def get(self, episode_id: str) -> Episode | None:
        return self.session.get(Episode, episode_id)

    def progress(self, episode_id: str) -> int:
        value = self.session.scalar(select(func.avg(Job.progress)).where(Job.episode_id == episode_id, Job.status != "cancelled"))
        return round(value or 0)

    def create(self, project_id: str, data: EpisodeCreate) -> Episode:
        episode = Episode(project_id=project_id, **data.model_dump())
        self.session.add(episode)
        self.session.flush()
        return episode

    def update(self, episode: Episode, data: EpisodeUpdate) -> Episode:
        for key, value in data.model_dump(exclude_unset=True).items():
            setattr(episode, key, value)
        self.session.flush()
        return episode

    def delete(self, episode: Episode) -> None:
        self.session.delete(episode)
