# Third-party runtime and license notices

StoryForge AI is distributed with third-party software. Preserve this notice and the package's Python `LICENSE.txt` and `runtime-packages.txt` when redistributing the installer.

| Component | Bundled/runtime role | License / notice |
|---|---|---|
| CPython 3.12.10 | Bundled backend interpreter and standard library | Python Software Foundation License 2.0; see `runtime/LICENSE.txt` |
| FastAPI 0.115.12 | Backend HTTP/API framework | MIT License |
| Uvicorn 0.34.2 | Local ASGI server | BSD 3-Clause |
| SQLAlchemy 2.0.41 | Database ORM | MIT License |
| Alembic 1.16.2 | Database migrations | MIT License |
| Pydantic 2.14.4 and pydantic-core 2.50.5 | API validation and serialization | MIT License |
| Starlette 0.46.2 | ASGI framework layer | BSD 3-Clause |
| AnyIO 4.16.0 | Async compatibility layer | MIT License |
| Mako 1.4.3 | Alembic template dependency | MIT License |
| MarkupSafe 3.0.4 | Template dependency | BSD 3-Clause |
| python-dotenv 1.2.4 | Local environment-file support | BSD 3-Clause |
| React and React DOM 19.3.1 | Bundled frontend | MIT License |
| Tauri 2.13.0 and `@tauri-apps/api` 2.13.0 | Windows desktop shell and frontend bridge | MIT OR Apache-2.0; choose either applicable license |
| Windows WebView2 Evergreen Runtime | Required target-machine web rendering runtime; not included in setup | Microsoft license terms apply to the installed runtime |

Exact Python environment inventory is written as `resources\backend\runtime-packages.txt` in each build. Package metadata for transitive dependencies is carried in their `.dist-info` directories, including available license texts. The frontend's production assets are built from the locked npm dependency graph; `package-lock.json` records the versions. Rust dependency versions are recorded in `src-tauri\Cargo.lock`; review each crate's license before redistribution. The Windows-only setup bootstrapper is compiled from `scripts\installer_bootstrap.rs` against the Rust standard library. This summary is not legal advice or a substitute for preserving upstream notices.

FFmpeg, Blender, Piper, Ollama, ComfyUI, and model files are not bundled and therefore do not form part of this installer's payload.
