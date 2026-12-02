import sqlite3
import sys

from backup_before_upgrade import main


def test_pre_upgrade_backup_uses_sqlite_backup_api_only_when_schema_moves(tmp_path, monkeypatch):
    database = tmp_path / "storyforge.sqlite3"
    connection = sqlite3.connect(database)
    connection.execute("CREATE TABLE alembic_version (version_num TEXT NOT NULL)")
    connection.execute("INSERT INTO alembic_version VALUES ('0012_video_editor_timeline')")
    connection.execute("CREATE TABLE projects (id TEXT PRIMARY KEY, name TEXT)")
    connection.execute("INSERT INTO projects VALUES ('p1', 'Keep me')")
    connection.commit()
    connection.close()

    backup_dir = tmp_path / "backups"
    monkeypatch.setattr(sys, "argv", ["backup_before_upgrade.py", str(database), "0013_video_rendering_exports", str(backup_dir)])
    assert main() == 0

    backups = list(backup_dir.glob("storyforge-pre-upgrade-*.sqlite3"))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as backup:
        assert backup.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert backup.execute("SELECT name FROM projects WHERE id='p1'").fetchone()[0] == "Keep me"

    monkeypatch.setattr(sys, "argv", ["backup_before_upgrade.py", str(database), "0012_video_editor_timeline", str(backup_dir)])
    assert main() == 0
    assert len(list(backup_dir.glob("storyforge-pre-upgrade-*.sqlite3"))) == 1
