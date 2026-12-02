# StoryForge AI compatibility matrix

Updated: 2026-12-01. Hardware-specific results are provisional until `scripts/hardware_check.ps1` is run.

| Component or workload | Current evidence | Status | Guidance |
|---|---|---|---|
| Windows 11 / x64 | User specified Windows 11; exact build and architecture not collected | Unconfirmed | Run hardware inspection |
| CPU development | Intel i5 or Ryzen 5 estimated; exact model unknown | Provisional | Frontend, backend, SQLite, and editing workloads should be suitable; check cores and available memory |
| System memory | 16 GB estimated | Provisional | Keep concurrent applications limited; choose small local models and media previews |
| AMD GPU | Vendor known only from user notes | Unconfirmed | Need exact model, driver, API support, and memory before choosing accelerated workloads |
| Blender scene work | GPU details unknown | Limited / provisional | CPU rendering and low-resolution previews are the safe initial configuration; verify GPU backend before production |
| Ollama | CPU inference path may be possible | Conditional | Model size, quantization, speed and memory use depend on exact CPU and available RAM |
| ComfyUI | Windows path is possible; AMD backend is unknown | Unconfirmed | Check exact GPU and backend compatibility first; do not infer ROCm support |
| DirectX | Not collected | Unknown | Script attempts to read `dxdiag` output |
| Vulkan | `vulkaninfo` availability and output not collected | Unknown | Install nothing for this check; absence of the utility does not prove the driver lacks Vulkan |
| Storage for models and video | 100–250 GB free estimated | Provisional | Use `C:\StoryForgeData`; defer large model/checkpoint downloads until capacity is confirmed |

No AI models, ComfyUI checkpoints, ROCm packages, or Blender AI assets are installed as part of this inspection plan.
