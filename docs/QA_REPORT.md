# StoryForge AI Quality Assurance Report

**Run date:** 2026-12-02

**Machine:** Windows 11 Home Single Language, x64

**Scope:** Phases 0–16 repository, current installed hardware and software

## Result

Core automated checks pass. This is a scoped QA run, not a claim that every production workflow has been exercised on this PC. The backend and frontend suites pass; TypeScript/Vite and the Tauri Rust crate compile. Real Blender and Piper synthesis could not be tested because those programs are not installed. The API passed an isolated process restart smoke test; the desktop shell UI was not launched.

## Executed checks

| Check | Result |
|---|---|
| Backend pytest suite (`cd backend; ..\\.venv\\Scripts\\python.exe -m pytest tests -q`) | 37 tests pass (see final test output; one Starlette deprecation warning) |
| Frontend (`npm test -- --run`) | 5 tests pass |
| Frontend production build (`npm run build`) | Pass; TypeScript check and Vite build |
| Desktop shell (`cargo check --manifest-path src-tauri\\Cargo.toml --locked --offline`) | Pass |
| Environment readiness script | Pass; required tools and directories found |
| Hardware inspection script | Completed; DirectX/Vulkan details remain partly unknown (see hardware report) |
| Configured SQLite database | `integrity_check=ok`, no foreign-key violations, migration `0013_video_rendering_exports` |
| Isolated API restart smoke test | Pass; health returned after restart and a test project persisted across two API processes using disposable SQLite/data directories |
| Full backend suite from repository root | Fails collection because `app` is not importable from that working directory; run from `backend` as above |

## Coverage and limitations

Automated tests cover database migrations and foreign keys, API response shape, projects/episodes, storage path and MIME validation, checksums and asset versions, backup/restore, jobs and interrupted-job recovery, approvals, storyboard and timeline persistence, simulated Blender/TTS subprocess behavior, and FFmpeg export. The FFmpeg export test creates a short media fixture on this machine and validates it with ffprobe.

Low-space behavior and missing-provider reporting are tested with simulated conditions; the physical drive was not filled and the API was not stress-tested with concurrent writers. Blender/Piper subprocesses are mocked because the tools are absent. Ollama/ComfyUI real endpoints are not certified. The API restart check used a disposable database and does not verify a full desktop restart or a crash during a live media write. See the detailed integration and recovery reports.

## Acceptance assessment

- Automated critical paths exercised by the repository pass, including backup/restore fixtures and interrupted-job recovery logic.
- No unresolved critical data-loss issue was identified in this scoped run: backup/restore fixtures pass, isolated API restart preserves a test project, and the live database is consistent. This is not a formal guarantee; see known issues and recovery limits.
- Known failures and hardware/provider gaps are documented.
- Performance measurements here are build/test timings, not production rendering benchmarks.

## Detailed reports

- [Integration test report](INTEGRATION_TEST_REPORT.md)
- [Known issues register](KNOWN_ISSUES.md)
- [Performance report](PERFORMANCE_REPORT.md)
- [Security review](SECURITY_REVIEW.md)
- [Recovery test report](RECOVERY_TEST_REPORT.md)
