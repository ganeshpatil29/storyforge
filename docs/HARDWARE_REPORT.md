# StoryForge AI hardware report

**Collected:** 2026-12-02 18:08 local time

**Method:** `scripts/hardware_check.ps1 -Json`; read-only Windows CIM and installed-tool discovery.

## Confirmed system facts

| Item | Observed value |
|---|---|
| Operating system | Windows 11 Home Single Language, version 10.0.26300, 64-bit |
| CPU | AMD Ryzen 5 5600H with Radeon Graphics; 6 cores / 12 logical processors |
| Physical RAM | 16.00 GB |
| Available RAM at inspection | 4.99 GB |
| GPU | AMD Radeon(TM) Graphics; driver `31.0.21916.1002` |
| Windows-reported adapter RAM | 536,870,912 bytes (512 MiB); treated as possibly incomplete/capped, not confirmed usable VRAM |
| C: fixed NTFS volume | 375.29 GB capacity; 87.25 GB free |
| D: fixed NTFS volume | 100.00 GB capacity; 84.22 GB free |

The script enumerates fixed volumes but does not determine SSD versus HDD. Storage type is therefore unknown. Free-space values are a point-in-time measurement and will change.

## Unknown or inconclusive

- Reliable dedicated and shared GPU memory budgets are not exposed by the script; the CIM adapter RAM field is only a hint.
- DirectX version was not extracted from `dxdiag` output.
- `vulkaninfo.exe` exists, but reports a loader error because `C:\Program Files (x86)\Steam\SteamOverlayVulkanLayer64.json` could not be opened. The diagnostic command exits 0 despite the error. Vulkan device/backend support is not confirmed.
- Blender, Piper and the Python package/model data required for real generation were not detected by the available checks.
- The script checks command presence, not whether Ollama or ComfyUI endpoints are reachable.
- Physical disk type (SSD/HDD) is unknown.

## Software readiness observed

Environment verification passed. Git 2.56.0, Python 3.12.10, Node.js 26.13.1, npm 12.2.3, Rust/cargo 1.99.1, MSVC Build Tools 2022 (`14.44.35207`), WebView2 `158.0.4370.45`, and FFmpeg/ffprobe 9.0.1 were detected. The configured C:/StoryForge and C:/StoryForgeData directories and expected data subdirectories exist. Blender was not found. Vulkan utility is present but its diagnostic did not establish support.

## Workload guidance

- **Suitable now:** React/TypeScript development, Python/FastAPI and SQLite development, story editing, small test assets, and short FFmpeg exports. The Phase 17 frontend/backend tests and desktop Rust compile passed on this machine.
- **Possible with lower settings:** Short CPU-based Blender work if Blender is installed later; keep scenes, textures and previews small until a real render is benchmarked. Short 1080p exports may work, but available RAM and storage need monitoring.
- **Unverified or likely constrained:** GPU rendering, large Blender scenes, high-resolution image generation, long episode renders, large local language models, and sustained concurrent media work. Only 4.99 GB RAM was available during inspection and effective VRAM is unknown.
- **Ollama:** A CPU path may be feasible with a small quantized model, but speed and memory fit need an explicitly authorized model install and measured trial. No model was downloaded.
- **ComfyUI/AMD acceleration:** Compatibility cannot be determined from this inspection. Do not assume ROCm support. No ComfyUI, checkpoint or ROCm package was installed.

## Storage recommendation

The prior estimate of 100–250 GB free is not current: C: has 87.25 GB free and D: 84.22 GB free. Keep large media, renders, caches and exports on the configured data volume, maintain a free-space buffer for temporary intermediates, and monitor both drives. Defer model/checkpoint downloads and long renders until storage use and actual GPU support are understood.

## Reproduction

From the repository root in PowerShell, run `powershell -ExecutionPolicy Bypass -File .\scripts\hardware_check.ps1 -Json`. The script makes no installations and writes no persistent report; it may create and remove a temporary dxdiag text file.
