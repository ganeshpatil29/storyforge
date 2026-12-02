# StoryForge AI hardware report

Updated: 2026-12-01

## Scope and confidence

The available notes provide estimated hardware values. The inspection script was run from the restricted Codex execution context on 2026-12-01, but Windows CIM returned unknown values for the OS, CPU, RAM, GPU, and disks. This is not evidence that those components are missing. Values below are separated into user-provided estimates and unconfirmed fields. Run `powershell -ExecutionPolicy Bypass -File .\scripts\hardware_check.ps1 -Json` in a normal PowerShell session on the Windows PC and copy its output into the collected-results section before treating host details as confirmed.

## Known estimates

| Item | Value | Confidence |
|---|---|---|
| RAM | 16 GB | User-provided estimate; not remeasured here |
| CPU family | Intel Core i5 or AMD Ryzen 5 | User-provided; exact model unknown |
| GPU vendor | AMD | User-provided; exact model unknown |
| Free SSD space | Approximately 100–250 GB | User-provided estimate; drive and current free space unknown |

## Unknown until inspection

- Windows edition, build and system architecture
- Exact CPU model, physical cores and logical processors
- Installed and currently available memory
- Exact AMD GPU model and driver version
- Dedicated and shared GPU memory budgets
- DirectX version and Vulkan runtime/device details
- SSD capacity, free space, and which drive holds project data
- Installed versions and PATH visibility for developer tools

The script records Windows CIM's `AdapterRAM` separately, but this value can be capped or incomplete. It deliberately labels dedicated/shared GPU memory as unknown unless a reliable value is available.

## Current software readiness

The environment verification run on 2026-12-01 found Git 2.56.0, Python 3.12.10 at the standard per-user install path, Node.js 26.13.1, npm 12.2.3, Rust/cargo 1.99.1, MSVC Build Tools 2022 with compiler `14.44.35207`, WebView2 158.0.4370.45, and FFmpeg 9.0.1. However, `python` on PATH resolves to Python 3.11.9 and `py` reports no installed Python. Use the explicit Python 3.12 path when creating a virtual environment. Blender is not confirmed installed. Re-run `scripts/verify_environment.ps1 -Json` for a fresh result.

## Compatibility guidance

- **Blender:** Until the GPU model and driver are known, use Blender for scene setup, low-resolution work, and CPU rendering. Do not assume GPU rendering or a particular Eevee graphics backend is supported. Confirm the GPU's graphics API support and memory before choosing a production renderer or texture sizes.
- **Ollama:** A CPU-only installation path is possible, but feasible model size and speed depend on available RAM and CPU. If later approved, keep model data under `C:\StoryForgeData\models\ollama` using Ollama's supported model-directory setting. No installation is performed by this report.
- **ComfyUI:** A Windows/Python environment can be placed under `C:\StoryForge\tools\ComfyUI`, with checkpoints and other large assets under `C:\StoryForgeData\models\comfyui`. AMD acceleration depends on the exact GPU, driver, operating system, and supported backend. ROCm support is not assumed. No installation is performed by this report.

## Storage guidance

Keep source, application environments, and databases separate from generated media. Store projects, renders, models and caches under `C:\StoryForgeData`. With only an estimated 100–250 GB free, reserve space for Windows and application updates and monitor free space before adding checkpoints or video. Prefer small test assets and short, low-resolution previews until actual drive capacity and free space are recorded.

## Workload fit before GPU identification

Reasonable starting workloads are application development, SQLite project management, scripting, story editing, and small local inference experiments if memory permits. Full-resolution video production, large local language models, high-resolution image generation, and GPU rendering should be treated as unverified or reduced-quality workloads until the hardware report is collected.

## Collected inspection output

The restricted execution returned no CIM hardware records and no usable DirectX output. Vulkan utility output included a Steam overlay loader warning, so Vulkan device support is not confirmed. Run the script above in a normal PowerShell session and add that JSON output here so results can be reproduced and reviewed.
