# StoryForge AI compatibility matrix

Updated: 2026-12-02 after `scripts/hardware_check.ps1 -Json` ran on the development PC. See [hardware report](HARDWARE_REPORT.md) for measured values and limitations.

| Component or workload | Current evidence | Status | Guidance |
|---|---|---|---|
| Windows 11 / x64 | Windows 11 Home Single Language, build 26300, 64-bit | Confirmed | Windows PowerShell inspection completed |
| CPU development | AMD Ryzen 5 5600H, 6 cores / 12 logical processors | Confirmed | Backend/frontend development and suites passed |
| System memory | 16 GB installed; 4.99 GB available at inspection | Confirmed | Limit concurrent media workloads; available RAM varies over time |
| AMD GPU | AMD Radeon(TM) Graphics, driver 31.0.21916.1002; effective dedicated/shared memory unknown | Partially confirmed | No GPU acceleration guarantee; CIM's 512 MiB adapter RAM field may be capped |
| Blender scene work | Blender absent; Vulkan utility reports a missing Steam overlay layer JSON; DirectX version unknown | Not verified | Install Blender only with authorization; start with CPU/small previews, then run a real smoke render |
| Ollama | CPU inference path may be possible | Conditional | Model size, quantization, speed and memory use depend on exact CPU and available RAM |
| ComfyUI | Windows path is possible; AMD backend is unknown | Unconfirmed | Check exact GPU and backend compatibility first; do not infer ROCm support |
| DirectX | Script returned unknown | Unknown | `dxdiag` output did not yield a version |
| Vulkan | `vulkaninfo.exe` found, loader warns about missing Steam overlay JSON; support not confirmed | Inconclusive | Resolve/ignore overlay configuration only after driver diagnostics; do not treat exit code 0 as successful device discovery |
| Storage for models and video | C: 375.29/87.25 GB total/free; D: 100/84.22 GB; physical media type not collected | Confirmed capacity/free space; SSD/HDD unknown | Use configured data directory, monitor free space, defer large models/checkpoints |

No AI models, ComfyUI checkpoints, ROCm packages, or Blender AI assets are installed as part of this inspection plan.
