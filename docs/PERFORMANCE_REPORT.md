# Performance Report

**Date:** 2026-12-02

## Machine snapshot

- AMD Ryzen 5 5600H, 6 cores / 12 logical processors
- 16 GB RAM; 4.99 GB reported available during inspection
- C: 375.29 GB total / 87.25 GB free; D: 100.00 GB total / 84.22 GB free
- AMD Radeon(TM) Graphics detected; usable VRAM amount not confirmed

## Measurements from this run

- Backend suite: 37 tests in 17.54 seconds.
- Frontend suite: 5 tests in 2.31 seconds.
- Vite production build: 1.03 seconds; JS 368.11 kB (104.11 kB gzip), CSS 58.16 kB (11.81 kB gzip).
- Offline Rust/Tauri check: 17.97 seconds on the first compile.

These are local verification timings, not application throughput or rendering benchmarks. The FFmpeg integration fixture is short and cannot predict episode export time. Blender rendering and long-duration video performance remain unmeasured.

## Storage and workload guidance

The system volume has about 87 GB free at inspection; that is below the previously anticipated 100–250 GB. Keep media, render cache and exports on the data volume where configured, monitor both volumes, and retain free space for temporary encode intermediates. A 16 GB system with under 5 GB available at the instant of measurement is suitable for frontend/backend work and short FFmpeg exports, but large local models, high-resolution Blender scenes and long renders may require reduced resolution/quality or a future RAM/GPU/storage upgrade. GPU VRAM remains unknown.
