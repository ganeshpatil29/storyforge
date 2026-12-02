# Security Review

**Date:** 2026-12-02

**Scope:** Source inspection and existing automated tests; not a penetration test.

## Checks observed

- Backend default host is `127.0.0.1`; app settings allow the host to be overridden by environment, so deployment must retain loopback per project rules.
- CORS origins are limited to local frontend/Tauri origins; credentialed CORS is disabled.
- Provider URLs are restricted to local hostnames by validation.
- Blender, Piper and FFmpeg calls use argument arrays with `shell=False`, timeouts, and bundled trusted Blender scripts. Story text is passed as structured data rather than evaluated as code.
- File storage resolves paths under the configured asset root; tests cover traversal rejection and mismatched file content. Restore checks archive paths before extraction.
- Media bytes remain outside SQLite; the current live DB passes SQLite integrity and foreign-key checks.
- Human approval is tied to immutable asset versions; no automatic creative-output approval was observed in the covered paths.

## Limits and follow-up

- This review did not perform fuzzing, dependency vulnerability scanning, network port scanning, race testing or adversarial review of every API route.
- Upload size/resource exhaustion and simultaneous file/database failure recovery deserve dedicated stress tests.
- Tauri CSP still permits Google Fonts origins even though no Google Fonts use was found under `frontend/src`; consider removing those allowances to reduce the policy surface.
- Environment-overridden API host is configurable. Keep it loopback and consider rejecting non-loopback values unless a deliberate supported use case exists.
- Real Blender/Piper executable behavior was not tested on this machine.

No critical security issue was demonstrated by the scoped checks. This does not constitute a security certification.
