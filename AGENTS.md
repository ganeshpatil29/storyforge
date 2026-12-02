# StoryForge AI project rules

- Keep the application local-first and usable without paid APIs, subscriptions, cloud services, or hosted infrastructure.
- Bind the local API to `127.0.0.1` only. Do not expose it on all interfaces.
- Never install or download AI models, ROCm, ComfyUI checkpoints, or other large model files without explicit user authorization.
- Keep frontend and backend dependencies isolated and pinned; do not mix ComfyUI dependencies into the backend environment.
- Keep shared request/response contracts explicit and version API routes under `/api/v1`.
- Use migrations for database schema changes. Keep media files on disk and metadata in SQLite.
- Do not execute user story text as code or pass untrusted strings to a shell.
- Blender automation must use bundled, trusted application scripts and a validated versioned JSON contract; never execute user-provided Blender/Python script text.
- Animation scenes must pin exact character and location asset versions; validate Blender `.blend` and preview outputs before registering them, and keep completed creative outputs pending human approval. Describe rig-dependent motion and facial controls only when detected; do not claim lip-sync or advanced animation.
- Never download voice models automatically. Review and record each voice model's own license and training provenance; evaluate Hindi pronunciation and audio quality by listening instead of assuming support means natural speech.
- Preserve user work and existing installations. Do not overwrite project data or reinstall working software unnecessarily.
- Report failed checks honestly; never claim a feature or provider works without evidence.
- Require explicit approval before final export or external data transfer. No automatic publishing.
- Keep UI flows monitoring and approval focused; do not make manual asset editing a required workflow.
