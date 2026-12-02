from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Provider


@dataclass(frozen=True)
class ProviderSpec:
    key: str
    name: str
    category: str
    description: str
    default_url: str | None = None


class ProviderAdapter(Protocol):
    spec: ProviderSpec

    def check(self, base_url: str | None, timeout_seconds: int) -> tuple[str, list[str], str, list[str]]: ...


def _local_url(url: str | None, fallback: str) -> str:
    value = (url or fallback).rstrip("/")
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"} or parts.hostname not in {"127.0.0.1", "localhost", "::1"} or parts.username or parts.password:
        raise ValueError("Provider URLs must use HTTP(S) on this computer (localhost or loopback only).")
    return value


def _get_json(url: str, timeout_seconds: int) -> dict:
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "StoryForge-AI/0.1"})
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        payload = json.loads(response.read(1024 * 1024))
    if not isinstance(payload, dict):
        raise ValueError("Provider returned an unexpected response format.")
    return payload


class OllamaAdapter:
    spec = ProviderSpec("ollama", "Ollama", "language_model", "Local language models", "http://127.0.0.1:11434")

    def check(self, base_url: str | None, timeout_seconds: int) -> tuple[str, list[str], str, list[str]]:
        root = _local_url(base_url, self.spec.default_url or "")
        version = _get_json(f"{root}/api/version", timeout_seconds).get("version")
        if not isinstance(version, str):
            raise ValueError("Ollama did not return its version.")
        tags = _get_json(f"{root}/api/tags", timeout_seconds).get("models", [])
        if not isinstance(tags, list):
            raise ValueError("Ollama returned an invalid model list.")
        models = [str(item.get("name") or item.get("model")) for item in tags if isinstance(item, dict) and (item.get("name") or item.get("model"))]
        capabilities = ["chat"] if models else []
        return version, capabilities, f"Connected; {len(models)} local model(s) detected. No model was downloaded.", models

    def generate(self, base_url: str | None, model: str, prompt: str, output_schema: dict, timeout_seconds: int) -> dict:
        root = _local_url(base_url, self.spec.default_url or "")
        available = self.check(root, min(timeout_seconds, 20))[3]
        if model not in available:
            raise ValueError("The selected Ollama model is not installed locally. Choose a model reported by the provider check.")
        payload = json.dumps({"model": model, "stream": False, "format": output_schema, "messages": [
            {"role": "system", "content": "You are a screenwriting assistant. Follow the user's language, constraints, and exact JSON schema. Return only the structured JSON response. Do not add markdown fences."},
            {"role": "user", "content": prompt},
        ], "options": {"temperature": 0.7}}, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(f"{root}/api/chat", data=payload, headers={"Accept": "application/json", "Content-Type": "application/json", "User-Agent": "StoryForge-AI/0.1"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                body = json.loads(response.read(8 * 1024 * 1024))
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Ollama generation request failed: {str(exc)[:400]}") from exc
        content = body.get("message", {}).get("content") if isinstance(body, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("Ollama returned no structured story content.")
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise RuntimeError("Ollama returned malformed JSON for the requested story structure.") from exc
        if not isinstance(parsed, dict):
            raise RuntimeError("Ollama returned a non-object story response.")
        return parsed


class ComfyUIAdapter:
    spec = ProviderSpec("comfyui", "ComfyUI", "image_generation", "Local ComfyUI server", "http://127.0.0.1:8188")

    def check(self, base_url: str | None, timeout_seconds: int) -> tuple[str, list[str], str, list[str]]:
        root = _local_url(base_url, self.spec.default_url or "")
        stats = _get_json(f"{root}/system_stats", timeout_seconds)
        system = stats.get("system", {})
        version = system.get("comfyui_version") or system.get("version") or "reachable (version not reported)"
        capabilities = ["workflow_api"]
        return str(version), capabilities, "ComfyUI API responded; no workflow was executed.", []


class ExecutableAdapter:
    def __init__(self, spec: ProviderSpec, executable: str, capability: str) -> None:
        self.spec, self.executable, self.capability = spec, executable, capability

    def check(self, base_url: str | None, timeout_seconds: int) -> tuple[str, list[str], str, list[str]]:
        del base_url
        executable = shutil.which(self.executable)
        if not executable:
            raise FileNotFoundError(f"{self.executable} was not found on PATH.")
        result = subprocess.run([executable, "--version"], capture_output=True, text=True, timeout=timeout_seconds, check=False, shell=False)
        text = (result.stdout or result.stderr).strip()
        if result.returncode != 0 or not text:
            raise RuntimeError(f"{self.executable} version check failed (exit {result.returncode}).")
        return text.splitlines()[0][:200], [self.capability], f"{self.executable} is installed and responded to its version check.", []


class PiperAdapter:
    spec = ProviderSpec("piper", "Piper", "text_to_speech", "Local Piper TTS engine; voice models must be installed and licensed separately")

    @staticmethod
    def discover(configured_path: str | None = None) -> Path | None:
        candidates: list[Path] = []
        if configured_path:
            candidates.append(Path(configured_path).expanduser())
        found = shutil.which("piper")
        if found:
            candidates.append(Path(found))
        for candidate in candidates:
            try:
                result = candidate.resolve(strict=True)
                if result.is_file() and result.name.casefold() in {"piper", "piper.exe"}:
                    return result
            except (OSError, RuntimeError):
                continue
        return None

    def check(self, executable_path: str | None, timeout_seconds: int) -> tuple[str, list[str], str, list[str]]:
        executable = self.discover(executable_path)
        if executable is None:
            raise FileNotFoundError("Piper was not found on PATH or at the configured executable path.")
        version_result = subprocess.run([str(executable), "--version"], capture_output=True, text=True, timeout=timeout_seconds, check=False, shell=False)
        version_output = (version_result.stdout or version_result.stderr).strip()
        help_result = subprocess.run([str(executable), "--help"], capture_output=True, text=True, timeout=timeout_seconds, check=False, shell=False)
        help_output = (help_result.stdout or help_result.stderr).strip()
        if help_result.returncode != 0 or not help_output or not any(flag in help_output for flag in ("--model", "-m")):
            raise RuntimeError("Detected Piper executable did not expose the expected local model CLI.")
        version = version_output.splitlines()[0][:200] if version_result.returncode == 0 and version_output else "Piper CLI (version unavailable)"
        return version, ["synthesize_wav", "local_model", "voice_profile"], "Piper CLI is available. Configure an installed voice model profile to synthesize audio; StoryForge will not download models.", []


class BlenderAdapter:
    spec = ProviderSpec("blender", "Blender", "blender_automation", "Local Blender scene creation, asset import, and preview rendering")

    @staticmethod
    def _registered_candidates() -> list[Path]:
        candidates: list[Path] = []
        if os.name == "nt":
            try:
                import winreg
                key_roots = (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE)
                app_paths = (r"Software\Microsoft\Windows\CurrentVersion\App Paths\blender.exe",)
                uninstall = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
                for hive in key_roots:
                    for subkey in app_paths:
                        try:
                            with winreg.OpenKey(hive, subkey) as key:
                                candidates.append(Path(winreg.QueryValue(key, None)))
                        except OSError:
                            pass
                    try:
                        with winreg.OpenKey(hive, uninstall) as root:
                            for index in range(winreg.QueryInfoKey(root)[0]):
                                try:
                                    name = winreg.EnumKey(root, index)
                                    with winreg.OpenKey(root, name) as item:
                                        display_name = str(winreg.QueryValueEx(item, "DisplayName")[0])
                                        install = Path(str(winreg.QueryValueEx(item, "InstallLocation")[0]))
                                    if "blender" in display_name.casefold():
                                        candidates.extend((install / "blender.exe", install / "Blender.exe"))
                                except OSError:
                                    continue
                    except OSError:
                        pass
            except ImportError:
                pass
        roots = [os.environ.get(name) for name in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA", "APPDATA")]
        for raw_root in roots:
            if not raw_root:
                continue
            root = Path(raw_root)
            candidates.extend((root / "Blender Foundation" / "Blender" / "blender.exe", root / "Programs" / "Blender" / "blender.exe"))
            try:
                for folder in root.glob("Blender*/*/blender.exe"):
                    candidates.append(folder)
                for folder in (root / "Blender Foundation" / "Blender").glob("*/blender.exe"):
                    candidates.append(folder)
            except OSError:
                continue
        for app_paths in os.environ.get("PATH", "").split(os.pathsep):
            if app_paths:
                candidates.append(Path(app_paths) / ("blender.exe" if os.name == "nt" else "blender"))
        return candidates

    @classmethod
    def discover(cls, configured_path: str | None = None) -> Path | None:
        candidates: list[Path] = []
        if configured_path:
            candidates.append(Path(configured_path).expanduser())
        on_path = shutil.which("blender")
        if on_path:
            candidates.append(Path(on_path))
        candidates.extend(cls._registered_candidates())
        seen: set[str] = set()
        for candidate in candidates:
            try:
                resolved = candidate.resolve(strict=True)
                key = str(resolved).casefold()
                if key in seen or not resolved.is_file() or resolved.name.casefold() not in {"blender", "blender.exe"}:
                    continue
                seen.add(key)
                return resolved
            except (OSError, RuntimeError):
                continue
        return None

    def check(self, executable_path: str | None, timeout_seconds: int) -> tuple[str, list[str], str, list[str]]:
        executable = self.discover(executable_path)
        if executable is None:
            raise FileNotFoundError("Blender was not found on PATH, in registered installations, or at the configured executable path.")
        result = subprocess.run([str(executable), "--version"], capture_output=True, text=True, timeout=timeout_seconds, check=False, shell=False, env=os.environ.copy())
        output = (result.stdout or result.stderr).strip()
        if result.returncode != 0 or not output:
            raise RuntimeError(f"Blender version check failed (exit {result.returncode}).")
        version = next((line.strip() for line in output.splitlines() if line.strip()), "Blender version unknown")[:200]
        return version, ["trusted_script_execution", "test_scene", "blend_save", "preview_render", "asset_import"], f"Detected Blender at {executable}; version check succeeded.", []


class ProviderRegistry:
    def __init__(self) -> None:
        self.adapters: dict[str, ProviderAdapter] = {
            "ollama": OllamaAdapter(),
            "comfyui": ComfyUIAdapter(),
            "piper": PiperAdapter(),
            "blender": BlenderAdapter(),
            "ffmpeg": ExecutableAdapter(ProviderSpec("ffmpeg", "FFmpeg", "audio_processing", "Local FFmpeg media processing command"), "ffmpeg", "transcode"),
        }

    def _record(self, session: Session, key: str) -> Provider:
        row = session.scalar(select(Provider).where(Provider.key == key))
        if row is None:
            spec = self.adapters[key].spec
            row = Provider(key=spec.key, kind=spec.category, enabled=False, configuration={})
            session.add(row)
            session.flush()
        return row

    def list_status(self, session: Session) -> list[dict]:
        return [self.check(session, key) for key in self.adapters]

    def check(self, session: Session, key: str) -> dict:
        if key not in self.adapters:
            raise HTTPException(status_code=404, detail="Unknown provider.")
        adapter = self.adapters[key]
        row = self._record(session, key)
        config = dict(row.configuration or {})
        timeout = int(config.get("timeout_seconds", 3))
        if not 1 <= timeout <= 20:
            timeout = 3
        version = None
        capabilities: list[str] = []
        models: list[str] = []
        try:
            target = config.get("executable_path") if key in {"blender", "piper"} else config.get("base_url")
            version, capabilities, message, models = adapter.check(target, timeout)
            status = "available"
            error = None
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, urllib.error.URLError, json.JSONDecodeError) as exc:
            status = "unavailable"
            message = str(exc)[:500] or type(exc).__name__
            error = message
        runtime = dict(config.get("runtime", {}))
        checked_at = datetime.now(timezone.utc).isoformat()
        runtime.update({"status": status, "last_checked_at": checked_at, "last_seen_version": version or runtime.get("last_seen_version"), "last_error": error})
        row.configuration = {**config, "runtime": runtime}
        session.commit()
        return {
            "key": adapter.spec.key, "name": adapter.spec.name, "category": adapter.spec.category,
            "description": adapter.spec.description, "enabled": row.enabled, "status": status,
            "version": version, "last_seen_version": runtime.get("last_seen_version"),
            "last_checked_at": checked_at, "capabilities": capabilities, "message": message,
            "base_url": config.get("base_url", adapter.spec.default_url), "models": models,
            "executable_path": config.get("executable_path"),
            "timeout_seconds": timeout,
        }

    def configure(self, session: Session, key: str, enabled: bool, base_url: str | None, timeout_seconds: int, executable_path: str | None = None) -> dict:
        if key not in self.adapters:
            raise HTTPException(status_code=404, detail="Unknown provider.")
        if not 1 <= timeout_seconds <= 20:
            raise HTTPException(status_code=422, detail="Timeout must be between 1 and 20 seconds.")
        spec = self.adapters[key].spec
        if key in {"ollama", "comfyui"}:
            try:
                _local_url(base_url, spec.default_url or "")
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
        if key in {"blender", "piper"} and executable_path:
            resolver = BlenderAdapter if key == "blender" else PiperAdapter
            resolved = resolver.discover(executable_path)
            if resolved is None:
                raise HTTPException(status_code=422, detail=f"Configured {spec.name} path is not a valid executable.")
            executable_path = str(resolved)
        row = self._record(session, key)
        prior = dict(row.configuration or {})
        prior.update({"base_url": base_url.rstrip("/") if base_url and key in {"ollama", "comfyui"} else None, "timeout_seconds": timeout_seconds})
        if key in {"blender", "piper"}:
            prior["executable_path"] = executable_path
        row.configuration = prior
        row.enabled = enabled
        row.kind = spec.category
        session.commit()
        return self.check(session, key)

    def require_available(self, session: Session, key: str) -> dict:
        result = self.check(session, key)
        if not result["enabled"]:
            raise HTTPException(status_code=409, detail=f"Provider '{key}' is disabled.")
        if result["status"] != "available":
            raise HTTPException(status_code=503, detail=f"Provider '{key}' is unavailable: {result['message']}")
        return result


provider_registry = ProviderRegistry()
