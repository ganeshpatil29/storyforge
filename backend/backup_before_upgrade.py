"""Take a consistent SQLite backup before the desktop app applies migrations."""

from __future__ import annotations

import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path


def main() -> int:
    database = Path(sys.argv[1])
    current_head = sys.argv[2]
    backup_dir = Path(sys.argv[3])
    if not database.is_file():
        return 0

    uri = f"file:{database.resolve().as_posix()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as source:
        try:
            revision = source.execute("SELECT version_num FROM alembic_version").fetchone()
        except sqlite3.Error:
            revision = None
        if revision and revision[0] == current_head:
            print(f"Database already at {current_head}; no pre-migration backup needed.")
            return 0

        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup_path = backup_dir / f"storyforge-pre-upgrade-{stamp}.sqlite3"
        with sqlite3.connect(backup_path) as destination:
            source.backup(destination)
            integrity = destination.execute("PRAGMA integrity_check").fetchone()
            if not integrity or integrity[0] != "ok":
                backup_path.unlink(missing_ok=True)
                raise RuntimeError(f"Pre-upgrade backup failed integrity check: {integrity}")

    print(f"Pre-migration database backup created: {backup_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
