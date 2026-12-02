# Blender integration

StoryForge detects Blender from a saved executable path, `PATH`, Windows install registration, and common user/program install directories. No fixed install path is assumed. In **Settings → Providers**, configure Blender's `blender.exe` path if automatic detection misses it, then check its live status/version. Blender is an optional local program; StoryForge does not install it or download assets.

## Run a preview scene

Start the FastAPI backend and confirm `GET http://127.0.0.1:8000/api/v1/blender/status` reports Blender as available. Choose a project ID from `GET http://127.0.0.1:8000/api/v1/projects`, then submit a test-scene request from PowerShell:

```powershell
$projectId = "<project-id>"
$body = @{
  template = "test_scene"
  width = 640
  height = 360
  timeout_seconds = 300
  asset_imports = @()
} | ConvertTo-Json -Depth 5

$job = Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/api/v1/projects/$projectId/blender/test-scene" `
  -ContentType "application/json" `
  -Body $body
$job.data
```

The request runs synchronously until Blender exits and the response contains the persisted job. The job record has `completed` status when its `.blend` and PNG were validated and stored, or `failed` status with captured errors. Successful outputs are registered as versioned project assets and enter human review as pending approvals. Use `GET /api/v1/jobs/{job_id}` for job state and `GET /api/v1/blender/jobs/{job_id}/logs` for bounded stdout/stderr tails.

`studio_stage` selects the second bundled template. Optional `asset_imports` entries have exactly these fields: `asset_version_id`, `role` (`character`, `location`, or `prop`), and `display_name`. They must refer to asset versions in the selected project. Supported source formats are `.blend`, `.glb`, `.gltf`, `.fbx`, and `.obj`.

## Trust and compatibility

The backend constructs a schema-versioned JSON contract. Blender receives only the bundled `backend/app/blender_scripts/run_scene.py` script, runs in background/factory mode with automatic execution of embedded Blender scripts disabled, and has a bounded timeout. User story text is never treated as Python or shell input. Asset paths are resolved from registered project asset versions and validated before import. Output paths, `.blend` and PNG signatures, and PNG dimensions are checked before asset registration.

Templates use Blender's CPU-compatible Eevee renderer and make no ROCm or AMD GPU-rendering assumption. The actual Blender version, renderer behavior, and asset importer availability should be validated by running a preview on the target PC. If Blender reports an operator/importer error, the job captures its logs and does not create approved output.
