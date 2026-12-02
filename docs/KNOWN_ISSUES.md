# Known Issues Register

**Reviewed:** 2026-12-02

| Priority | Issue | Impact | Evidence / next action |
|---|---|---|---|
| P1 | Backend tests do not collect when launched at repository root because `backend/app` is not on `sys.path`. | CI or developers using root-level pytest command see a collection failure. | `cd backend; ..\\.venv\\Scripts\\python.exe -m pytest tests -q` passes. Add a root pytest configuration or standardize the documented command. |
| P1 | Blender is absent on this machine. | No real `.blend` creation, animation or render validation was possible. | Install Blender only when authorized; rerun provider health, smoke scene, render, reopen and output validation. |
| P1 | Piper and a Hindi voice model are absent. | Real Hindi pronunciation, voice differentiation and timing are unverified. | Evaluate model/license, then configure locally and run the voice sample screen; no model was downloaded. |
| P2 | No full desktop session or forced process restart was executed. | Rust compilation and fixture-based recovery do not validate complete startup/shutdown/restart behavior. | Run an isolated-app smoke/restart test before release. |
| P2 | GPU memory, DirectX version and clean Vulkan capability were not confirmed. | GPU-dependent compatibility remains uncertain. | Use AMD/Windows diagnostics after correcting Vulkan layer configuration; do not infer ROCm support. |
| P2 | No rendering performance benchmark was run. | Export throughput and memory limits for production-length episodes remain unknown. | Benchmark representative short and long workloads after the Blender provider is available. |
| P3 | Starlette emits a `BlockingPortal` deprecation warning in tests. | Current tests pass, but a future dependency update may require adjustment. | Upgrade compatible Starlette/TestClient dependencies and rerun. |

No critical data-loss defect surfaced in this QA run. The list describes unverified areas and one test invocation issue, not proof of absence of other defects.
