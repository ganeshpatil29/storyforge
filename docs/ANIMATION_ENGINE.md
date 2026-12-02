# Phase 14 — 3D animation engine

## Scope

The first workflow stores a short scene using one registered character asset version and one registered location asset version. It supports basic idle, walk, run, and gesture motion, character position/rotation, static/dolly/pan/orbit camera motion, lighting, and start/end still previews. Scene inputs are saved as immutable versions in SQLite. Each render job pins one scene version and its two exact source asset versions.

The application invokes only `backend/app/blender_scripts/animate_scene.py` with a structured JSON contract. Blender runs in background mode with factory startup, automatic script execution disabled, a bounded timeout, and argument-list subprocess invocation (`shell=False`). The script imports supported `.blend`, `.glb`, `.gltf`, `.fbx`, and `.obj` assets; builds a simple scene; animates; renders two PNG frames; saves a `.blend`; and reopens that file before reporting success. The backend validates the manifest, path containment, file signatures, image dimensions, and required imports before registering the outputs as disk assets with SQLite metadata.

Walk and run add a simple alternating cycle only when recognizable armature bone names are available. Otherwise, the character uses root motion. Gestures also use a root rotation fallback. Facial expressions are only keyed when the imported mesh has a matching shape key. Lip-sync is not implemented. These are basic blocking previews, not finished character animation or production-quality motion capture.

## API

- `GET /api/v1/projects/{project_id}/animation/scenes`
- `POST /api/v1/projects/{project_id}/animation/scenes`
- `GET /api/v1/animation/scenes/{scene_id}`
- `PUT /api/v1/animation/scenes/{scene_id}` — appends a scene version
- `GET /api/v1/animation/scenes/{scene_id}/versions`
- `POST /api/v1/animation/scenes/{scene_id}/render` — queues a persistent Blender job
- `GET /api/v1/animation/scenes/{scene_id}/renders`

Completed render jobs become `needs_review`. The `.blend`, start preview, and end preview each receive a pending approval for their exact asset version. No creative output is approved automatically. Logs and errors remain attached to the job.

The Animation workspace requires same-project, integrity-checked 3D assets. Image references are not accepted as character models. Blender must be installed and enabled through Providers; StoryForge does not download Blender or any models. Blender is not installed in the development environment used for this implementation, so the automated tests mock the subprocess and do not prove a real render. Run the render workflow on a machine with Blender and suitable character/location files to verify importer and rig compatibility there.

## Migration and verification

Apply migration `0011_3d_animation_scenes` with `alembic upgrade head`. Roll it back with `alembic downgrade 0010_hindi_voice_audio`. Backend tests cover scene versions, strict request fields, asset scoping/type/integrity, trusted script invocation, render-output validation, job errors, and pending output approvals. Frontend tests/build cover the integrated animation workspace.
