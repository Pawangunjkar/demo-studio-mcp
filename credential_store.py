"""
Credential store for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Optional TTS API keys only. Lookup order is environment, then memory,
then ~/.demo-studio-mcp-cache/credentials.json. Keys are never returned
to tool callers.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

PROVIDERS = {
    "openai": "OPENAI_API_KEY",
    "elevenlabs": "ELEVENLABS_API_KEY",
}


class CredentialStore:
    """Layered store for OpenAI and ElevenLabs TTS keys."""

    def __init__(self, cache_dir: str | None = None):
        self._memory: dict[str, str] = {}
        if cache_dir:
            self._cache_dir = Path(cache_dir)
        else:
            env_dir = os.environ.get("DEMO_STUDIO_CACHE_DIR")
            self._cache_dir = Path(env_dir) if env_dir else Path.home() / ".demo-studio-mcp-cache"
        self._cache_file = self._cache_dir / "credentials.json"
        self._ensure_cache_dir()
        self._load_file_cache()

    @property
    def cache_dir(self) -> Path:
        return self._cache_dir

    def _ensure_cache_dir(self) -> None:
        try:
            self._cache_dir.mkdir(parents=True, exist_ok=True)
            if sys.platform != "win32":
                os.chmod(self._cache_dir, 0o700)
        except OSError as exc:
            print(f"Warning: Could not create cache directory: {exc}", file=sys.stderr)

    def _load_file_cache(self) -> None:
        if not self._cache_file.exists():
            return
        try:
            data = json.loads(self._cache_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"Warning: Could not load credential cache: {exc}", file=sys.stderr)
            return
        if not isinstance(data, dict):
            return
        for provider, key in data.items():
            if provider in PROVIDERS and isinstance(key, str) and key and provider not in self._memory:
                self._memory[provider] = key
        print(f"Loaded TTS credential cache from {self._cache_file}", file=sys.stderr)

    def _save_file_cache(self) -> None:
        try:
            self._cache_file.write_text(json.dumps(self._memory, indent=2), encoding="utf-8")
            if sys.platform != "win32":
                os.chmod(self._cache_file, 0o600)
        except OSError as exc:
            print(f"Warning: Could not save credential cache: {exc}", file=sys.stderr)

    def get_key(self, provider: str) -> str | None:
        env_name = PROVIDERS.get(provider)
        if env_name is None:
            return None
        env_value = os.environ.get(env_name, "").strip()
        if env_value:
            return env_value
        return self._memory.get(provider)

    def set_key(self, provider: str, api_key: str, save_to_cache: bool) -> None:
        if provider not in PROVIDERS:
            raise ValueError("provider must be openai or elevenlabs")
        key = api_key.strip()
        if not key:
            raise ValueError("api_key is empty")
        self._memory[provider] = key
        if save_to_cache:
            self._save_file_cache()

    def has_saved(self, provider: str) -> bool:
        return provider in self._memory
