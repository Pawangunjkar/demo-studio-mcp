"""
Binary resolution for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Finds ffmpeg, ffprobe, and Chromium. Duration falls back to parsing
`ffmpeg -i` stderr when ffprobe is not installed.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

_CHANNEL_ALIASES = {"edge": "msedge"}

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


def _browser_channel_preference() -> str:
    raw = os.environ.get("DEMO_STUDIO_BROWSER_CHANNEL") or os.environ.get("BROWSER_CHANNEL") or "auto"
    norm = raw.strip().lower()
    return _CHANNEL_ALIASES.get(norm, norm)


def _system_browser_candidates(channel: str) -> list[Path]:
    candidates: list[Path] = []
    if channel == "msedge":
        names = ("microsoft-edge", "microsoft-edge-stable")
        win_suffix = Path("Microsoft/Edge/Application/msedge.exe")
        mac_app = Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")
    elif channel == "chrome":
        names = ("google-chrome", "chromium", "chromium-browser")
        win_suffix = Path("Google/Chrome/Application/chrome.exe")
        mac_app = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    else:
        return []
    for env_key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        root = os.environ.get(env_key)
        if root:
            candidates.append(Path(root) / win_suffix)
    candidates.append(mac_app)
    for name in names:
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    return candidates


def _find_system_browser(channel: str) -> str | None:
    for candidate in _system_browser_candidates(channel):
        if candidate.is_file():
            return str(candidate)
    return None


def _bundled_chromium_path() -> str | None:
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


def browser_executable_info() -> tuple[str | None, str | None]:
    """Return ``(executable_path, source_label)`` honoring ``DEMO_STUDIO_BROWSER_CHANNEL``."""
    pref = _browser_channel_preference()
    if pref in ("chrome", "msedge"):
        exe = _find_system_browser(pref)
        return (exe, f"system {pref}") if exe else (None, None)
    if pref == "chromium":
        exe = _bundled_chromium_path()
        return (exe, "playwright chromium") if exe else (None, None)
    exe = _bundled_chromium_path()
    if exe:
        return exe, "playwright chromium"
    for channel in ("chrome", "msedge"):
        sys_exe = _find_system_browser(channel)
        if sys_exe:
            return sys_exe, f"system {channel}"
    return None, None


def chromium_executable() -> str | None:
    return browser_executable_info()[0]


def launch_browser(playwright, headless: bool = True):
    """Launch Playwright Chromium or an installed Chrome/Edge browser based on channel config."""
    pref = _browser_channel_preference()
    if pref in ("chrome", "msedge"):
        exe = _find_system_browser(pref)
        if exe:
            return playwright.chromium.launch(headless=headless, executable_path=exe)
        return playwright.chromium.launch(headless=headless, channel=pref)
    if pref == "chromium":
        return playwright.chromium.launch(headless=headless)
    try:
        bundled = playwright.chromium.executable_path
    except Exception:
        bundled = ""
    if bundled and Path(bundled).is_file():
        return playwright.chromium.launch(headless=headless)
    for channel in ("chrome", "msedge"):
        sys_exe = _find_system_browser(channel)
        if sys_exe:
            return playwright.chromium.launch(headless=headless, executable_path=sys_exe)
    return playwright.chromium.launch(headless=headless)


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


_VIDEO_SIZE = re.compile(r"Stream #\S+.*?: Video: .*?\b(\d{2,5})x(\d{2,5})\b")
_AUDIO_STREAM = re.compile(r"Stream #\S+.*?: Audio: ")
_MEDIA_CACHE: dict[tuple[str, int, int], dict] = {}


def probe_media(path: Path, ffmpeg: str | None = None) -> dict:
    """Return duration, width, height, and has_audio for a media file. Results are cached per file version."""
    path = Path(path)
    stat = path.stat()
    key = (str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    if key in _MEDIA_CACHE:
        return _MEDIA_CACHE[key]
    ffmpeg = ffmpeg or resolve_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("ffmpeg was not found, so the media cannot be inspected")
    completed = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )
    stderr = completed.stderr or ""
    info: dict = {"duration": None, "width": None, "height": None, "has_audio": bool(_AUDIO_STREAM.search(stderr))}
    match = _DURATION.search(stderr)
    if match:
        hours, minutes, seconds = match.groups()
        info["duration"] = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    size = _VIDEO_SIZE.search(stderr)
    if size:
        info["width"], info["height"] = int(size.group(1)), int(size.group(2))
    _MEDIA_CACHE[key] = info
    return info


def ffmpeg_timeout(duration_sec: float) -> float:
    return max(30.0, duration_sec * 4 + 60)
