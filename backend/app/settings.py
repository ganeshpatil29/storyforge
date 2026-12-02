import os
from pathlib import Path
from pydantic import BaseModel, Field
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


class Settings(BaseModel):
    app_name: str = Field(default_factory=lambda: os.getenv("STORYFORGE_APP_NAME", "StoryForge AI API"))
    host: str = Field(default_factory=lambda: os.getenv("STORYFORGE_API_HOST", "127.0.0.1"))
    port: int = Field(default_factory=lambda: int(os.getenv("STORYFORGE_API_PORT", "8000")))
    database_path: Path = Field(default_factory=lambda: Path(os.getenv("STORYFORGE_DATABASE", r"C:\StoryForgeData\storyforge.sqlite3")))
    data_root: Path = Field(default_factory=lambda: Path(os.getenv("STORYFORGE_DATA_DIR", r"C:\StoryForgeData")))
    low_storage_warning_gb: float = Field(default_factory=lambda: float(os.getenv("STORYFORGE_LOW_STORAGE_WARNING_GB", "5")), gt=0)
    max_asset_size_bytes: int = Field(default_factory=lambda: int(os.getenv("STORYFORGE_MAX_ASSET_SIZE_BYTES", str(20 * 1024 * 1024 * 1024))), gt=0)
    log_level: str = Field(default_factory=lambda: os.getenv("STORYFORGE_LOG_LEVEL", "INFO"))

    @property
    def projects_directory(self) -> Path:
        return Path(os.getenv("STORYFORGE_PROJECTS_DIR", str(self.data_root / "projects")))

    @property
    def assets_directory(self) -> Path:
        return Path(os.getenv("STORYFORGE_ASSETS_DIR", str(self.data_root / "assets")))

    @property
    def temporary_directory(self) -> Path:
        return Path(os.getenv("STORYFORGE_TEMP_DIR", str(self.data_root / "temp")))

    @property
    def backups_directory(self) -> Path:
        return Path(os.getenv("STORYFORGE_BACKUPS_DIR", str(self.data_root / "backups")))


settings = Settings()
