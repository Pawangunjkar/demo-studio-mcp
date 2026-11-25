"""
Binary resolution for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Finds ffmpeg, ffprobe, and Chromium. Duration falls back to parsing
`ffmpeg -i` stderr when ffprobe is not installed.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

_DURATION = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


def resolve_ffmpeg() -> str | None:
    env = _env_path("DEMO_STUDIO_FFMPEG")
    if env:
        return env
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
    except ImportError:
        return None
    try:
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # pragma: no cover - binary lookup
        print(f"imageio-ffmpeg lookup failed: {exc}", file=sys.stderr)
        return None


def resolve_ffprobe() -> str | None:
    env = _env_path("DEMO_STUDIO_FFPROBE")
    if env:
        return env
    return shutil.which("ffprobe")


def _env_path(name: str) -> str | None:
    raw = os_environ_get(name)
    if not raw:
        return None
    path = Path(raw).expanduser()
    return str(path) if path.is_file() else None


def os_environ_get(name: str) -> str:
    import os

    return os.environ.get(name, "").strip()


def chromium_executable() -> str | None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None
    try:
        with sync_playwright() as playwright:
            executable = playwright.chromium.executable_path
    except Exception as exc:
        print(f"Chromium lookup failed: {exc}", file=sys.stderr)
        return None
    if executable and Path(executable).is_file():
        return executable
    return None


def tool_version(executable: str) -> str:
    try:
        completed = subprocess.run(
            [executable, "-version"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"unknown ({exc})"
    text = (completed.stdout or completed.stderr or "").strip().splitlines()
    return text[0] if text else "unknown"


def probe_duration(path: Path, ffmpeg: str | None = None, ffprobe: str | None = None) -> float:
    """Return media duration in seconds."""
    ffprobe = ffprobe if ffprobe is not None else resolve_ffprobe()
    if ffprobe:
        completed = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        raw = (completed.stdout or "").strip()
        if completed.returncode == 0 and raw:
            return float(raw)
    ffmpeg = ffmpeg or resolve_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("ffmpeg was not found, so the duration cannot be read")
    completed = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(path)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    match = _DURATION.search(completed.stderr or "")
    if not match:
        raise RuntimeError(f"could not read duration from ffmpeg stderr for {path.name}")
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def ffmpeg_timeout(duration_sec: float) -> float:
    return max(30.0, duration_sec * 4 + 60)
