"""
Project store for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Creates project folders, saves project.json atomically, copies assets into
the project, and computes the scene content hash used by the render cache.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from demo_studio_mcp.models import (
    RENDERER_VERSION,
    SLIDE_TYPES,
    Brand,
    Project,
    Scene,
    Settings,
    default_resolution,
    parse_scene,
)

HASH_EXCLUDE = {
    "status", "clip_path", "duration_sec", "word_timings", "content_hash", "error", "line_starts", "line_durations",
    "transition_in", "transition_sec", "corner_logo",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def data_root() -> Path:
    raw = os.environ.get("DEMO_STUDIO_HOME")
    root = Path(raw).expanduser() if raw else Path.home() / "demo-studio"
    root.mkdir(parents=True, exist_ok=True)
    return root.resolve()


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return (slug or "demo")[:40]


def fmt_ok(title: str, lines: list[str] | None = None, payload: Any = None) -> str:
    body = [f"✅ {title}"]
    for line in lines or []:
        body.append(f"  {line}")
    if payload is not None:
        body.append("```json")
        body.append(json.dumps(payload, indent=2, default=str))
        body.append("```")
    return "\n".join(body)


def fmt_warn(title: str, lines: list[str] | None = None, payload: Any = None) -> str:
    text = fmt_ok(title, lines, payload)
    return "⚠️" + text[1:]


def fmt_err(message: str, hint: str) -> str:
    return f"❌ {message}\n  hint: {hint}"


def _index_path() -> Path:
    return data_root() / "index.json"


def _read_index() -> dict[str, str]:
    path = _index_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    projects = data.get("projects", {})
    return {str(k): str(v) for k, v in projects.items()}


def _write_index(projects: dict[str, str]) -> None:
    path = _index_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, json.dumps({"projects": projects}, indent=2))


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    delay = 0.05
    for attempt in range(8):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 0.4)


def inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


class ProjectStore:
    """Load and save demo projects under DEMO_STUDIO_HOME or a project output_dir."""

    def create(
        self,
        name: str,
        output_dir: str | None,
        theme: str,
        aspect_ratio: str,
        resolution: tuple[int, int] | None,
        fps: int,
    ) -> Project:
        if output_dir:
            parent = Path(output_dir).expanduser().resolve()
            if not parent.is_dir():
                raise ValueError(f"output_dir does not exist or is not a directory: {parent}")
            if parent == Path(parent.anchor):
                raise ValueError("output_dir must be a folder, not a drive root")
        else:
            parent = data_root()
        project_id = f"{slugify(name)}-{secrets.token_hex(3)}"
        folder = parent / project_id
        if folder.exists():
            project_id = f"{slugify(name)}-{secrets.token_hex(3)}"
            folder = parent / project_id
        for sub in ("assets", "audio", "scenes", "renders", "out", "jobs"):
            (folder / sub).mkdir(parents=True, exist_ok=True)
        pair = resolution or default_resolution(aspect_ratio)
        settings = Settings(
            theme=theme,
            brand=Brand(),
            aspect_ratio=aspect_ratio,  # type: ignore[arg-type]
            resolution=pair,
            fps=fps,  # type: ignore[arg-type]
        )
        now = utc_now()
        project = Project(
            project_id=project_id,
            name=name,
            created_at=now,
            updated_at=now,
            settings=settings,
            folder=str(folder),
        )
        self.save(project)
        index = _read_index()
        index[project_id] = str(folder)
        _write_index(index)
        return project

    def folder_of(self, project: Project) -> Path:
        return Path(project.folder)

    def save(self, project: Project) -> None:
        project.updated_at = utc_now()
        folder = self.folder_of(project)
        if not inside(folder / "project.json", folder):
            raise ValueError("refusing to write project.json outside the project folder")
        payload = project.model_dump(mode="json")
        _atomic_write(folder / "project.json", json.dumps(payload, indent=2))

    def load(self, project_id: str) -> Project:
        folder = self._resolve_folder(project_id)
        path = folder / "project.json"
        if not path.is_file():
            raise ValueError(f"project not found: {project_id}")
        data = json.loads(path.read_text(encoding="utf-8"))
        scenes = [parse_scene(item) for item in data.get("scenes", [])]
        data["scenes"] = [scene.model_dump(mode="json", by_alias=True) for scene in scenes]
        project = Project.model_validate(data)
        project.folder = str(folder)
        return project

    def _resolve_folder(self, project_id: str) -> Path:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,80}", project_id):
            raise ValueError(f"invalid project_id: {project_id}")
        index = _read_index()
        if project_id in index:
            folder = Path(index[project_id])
            if (folder / "project.json").is_file():
                return folder
        candidate = data_root() / project_id
        if (candidate / "project.json").is_file():
            return candidate
        raise ValueError(f"project not found: {project_id}")

    def list_projects(self) -> list[Project]:
        found: dict[str, Path] = {}
        root = data_root()
        if root.is_dir():
            for child in root.iterdir():
                if (child / "project.json").is_file():
                    found[child.name] = child
        for project_id, folder in _read_index().items():
            path = Path(folder)
            if (path / "project.json").is_file():
                found[project_id] = path
        projects = []
        for project_id in sorted(found):
            try:
                projects.append(self.load(project_id))
            except (OSError, ValueError, json.JSONDecodeError):
                continue
        return projects

    def delete(self, project_id: str) -> Path:
        project = self.load(project_id)
        folder = self.folder_of(project)
        allowed = inside(folder, data_root()) or folder.parent.is_dir()
        if not allowed or not (folder / "project.json").is_file():
            raise ValueError("refusing to delete a folder that is not a demo project")
        shutil.rmtree(folder)
        index = _read_index()
        index.pop(project_id, None)
        _write_index(index)
        return folder

    def new_scene_id(self) -> str:
        return f"scn_{secrets.token_hex(4)}"

    def copy_asset(self, source: str, project: Project) -> str:
        src = Path(source).expanduser().resolve()
        if not src.is_file():
            raise ValueError(f"file not found: {source}")
        folder = self.folder_of(project)
        assets = folder / "assets"
        assets.mkdir(parents=True, exist_ok=True)
        dest = assets / f"{secrets.token_hex(4)}-{src.name}"
        if not inside(dest, folder):
            raise ValueError("refusing to copy an asset outside the project")
        shutil.copy2(src, dest)
        return dest.relative_to(folder).as_posix()

    def abs_path(self, project: Project, relative: str | None) -> Path | None:
        if not relative:
            return None
        folder = self.folder_of(project)
        path = (folder / relative).resolve()
        if not inside(path, folder):
            raise ValueError(f"path escapes the project folder: {relative}")
        return path


def insert_scene(project: Project, scene: Scene, insert_at: int | None = None) -> int:
    """Insert a scene at a storyboard position (0 = first; None or past the end appends). Returns the position."""
    position = len(project.scenes) if insert_at is None else max(0, min(int(insert_at), len(project.scenes)))
    project.scenes.insert(position, scene)
    return position


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def scene_asset_paths(project: Project, scene: Scene) -> list[Path]:
    folder = Path(project.folder)
    relative: list[str | None] = [
        getattr(scene, "image_path", None),
        getattr(scene, "video_path", None),
        getattr(scene, "recording_path", None),
        getattr(scene, "background_path", None),
        getattr(scene, "logo_path", None),
        scene.audio_path,
        scene.transcript_path,
    ]
    if scene.type == "hero" and scene.show_logo and not scene.logo_path and project.settings.logo:
        relative.append(project.settings.logo.path)
    for segment in getattr(scene, "segments", None) or []:
        relative.append(segment.video_path)
    paths = []
    for rel in relative:
        if not rel:
            continue
        path = (folder / rel).resolve()
        if path.is_file() and inside(path, folder):
            paths.append(path)
    return paths


def _look(project: Project, scene: Scene) -> Any:
    """The resolved theme, so editing a custom theme file re-renders the scenes that use it."""
    if scene.type in ("video_clip", "web_recording", "multi_clip"):
        return None
    from demo_studio_mcp.themes import scene_theme

    try:
        return scene_theme(project, scene).fingerprint()
    except ValueError as exc:
        return {"error": str(exc)}


def content_hash(
    project: Project,
    scene: Scene,
    voice: str,
    tts_provider: str,
    show_step_captions: bool = True,
) -> str:
    payload = scene.model_dump(mode="json", by_alias=True)
    for key in HASH_EXCLUDE:
        payload.pop(key, None)
    assets = {path.name: sha256_file(path) for path in scene_asset_paths(project, scene)}
    settings = project.settings
    blob = {
        "scene": payload,
        "assets": assets,
        "resolution": list(settings.resolution),
        "fps": settings.fps,
        "look": _look(project, scene),
        "voice": voice,
        "tts_provider": tts_provider,
        "renderer_version": RENDERER_VERSION,
        "timing": [
            settings.scene_padding_before_sec,
            settings.scene_padding_after_sec,
            settings.min_scene_duration_sec,
            settings.line_gap_sec,
            settings.narration_mode,
        ],
    }
    if scene.type in SLIDE_TYPES or scene.type == "hero":
        from demo_studio_mcp.slides import chapter_label, logo_room

        blob["header"] = [settings.kicker, chapter_label(project, scene), logo_room(project, scene)]
    if scene.type == "flow":
        blob["show_step_captions"] = show_step_captions
    raw = json.dumps(blob, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def cache_clip_path(project: Project, scene_id: str, digest: str) -> Path:
    return Path(project.folder) / "renders" / f"{scene_id}-{digest[:12]}.mp4"


def cached_clip(project: Project, scene: Scene, voice: str, tts_provider: str) -> Path | None:
    digest = content_hash(project, scene, voice, tts_provider)
    path = cache_clip_path(project, scene.scene_id, digest)
    if path.is_file() and path.stat().st_size > 0:
        return path
    return None
