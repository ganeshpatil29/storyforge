# Recovery Test Report

**Date:** 2026-12-02

## Verified

- Test suite verifies SQLite migration rollback and re-upgrade, FK enforcement, and persistence across separate database sessions.
- Job tests exercise interrupted-job recovery, preserve job history, and verify safe reclaim behavior.
- Backup/restore test restores both a SQLite database and asset bytes, then verifies restored metadata and content.
- Restore rejects an archive containing a `../` traversal path.
- Configured user database `C:\StoryForgeData\storyforge.sqlite3` was opened read-only: `PRAGMA integrity_check` returned `ok`, `PRAGMA foreign_key_check` returned no rows, Alembic version is `0013_video_rendering_exports`.
- Low-space warning is covered by a simulated disk-usage fixture; physical storage was not consumed.
- Isolated API process restart passed: a project created before stopping the first API process was returned after a second process started with the same disposable database. Health recovered after restart.

## Not verified

- The API was not forcibly terminated and relaunched against the actual user database; the restart check used a disposable database.
- No power-loss/process-kill test was performed during a live asset write or export.
- The live database was checked for integrity but not restored from a newly created QA backup in this run.
- Simulated low-space behavior does not test Windows filesystem errors, volume exhaustion or cleanup under actual pressure.

No critical data-loss failure was reproduced in the covered fixture tests. Before release, exercise app restart and backup restoration using a disposable copy of real project data.
