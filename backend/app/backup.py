from pathlib import Path
from datetime import datetime, timezone

from sqlalchemy import Engine


def backup_database(engine: Engine, destination: Path) -> Path:
    """Create a consistent SQLite backup; media remains on disk outside SQLite."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    with engine.connect() as source:
        raw_source = source.connection.driver_connection
        target = __import__("sqlite3").connect(destination)
        try:
            raw_source.backup(target)
        finally:
            target.close()
    return destination


def timestamped_backup_path(directory: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return directory / f"storyforge-{stamp}.sqlite3"
