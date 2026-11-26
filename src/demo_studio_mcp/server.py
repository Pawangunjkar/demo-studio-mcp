"""
Demo Studio MCP Server — Main Entry Point.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Plans, animates, narrates and renders software demo videos.
Category 1 and 2 tools live here. Other groups register from their modules.

Usage:
    uv run demo-studio-mcp           # stdio (Cursor, Claude Desktop, Claude Code)
    uv run demo-studio-mcp --http    # streamable HTTP on PORT (default 8080)
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import ToolAnnotations
from pydantic import Field
from starlette.responses import JSONResponse

from demo_studio_mcp import __version__
from demo_studio_mcp.binaries import (
    browser_executable_info,
    chromium_executable,
    resolve_ffmpeg,
    resolve_ffprobe,
    tool_version,
)
from demo_studio_mcp.credential_store import CredentialStore
from demo_studio_mcp.flow_tools import register_flow_tools
from demo_studio_mcp.models import ALLOWED_RESOLUTIONS, THEMES
from demo_studio_mcp.project_store import ProjectStore, cache_clip_path, fmt_err, fmt_ok
from demo_studio_mcp.prompts_resources import register_prompts_resources
from demo_studio_mcp.recording_tools import register_recording_tools
from demo_studio_mcp.render_jobs import JobManager
from demo_studio_mcp.render_tools import register_render_tools
from demo_studio_mcp.scene_tools import register_scene_tools
from demo_studio_mcp.tts_engine import (
    TLS_INSPECTION_HINT,
    is_ssl_error,
    os_trust_ssl_context,
    use_os_trust_for_edge_tts,
)

mcp = MCPServer(
    "demo-studio",
    title="Demo Studio",
    version=__version__,
    instructions=(
        "Demo Studio MCP Server — plan, animate, narrate and render software demo videos. "
        "Run demo_check_environment first. Create a project with demo_create_project, add scenes "
        "with the demo_add_* tools, preview with demo_preview_frame, then call demo_render_project "
        "and poll demo_get_render_status. All tools take project_id; ids come from demo_list_projects."
    ),
)

use_os_trust_for_edge_tts()

_credentials = CredentialStore()
_store = ProjectStore()
_jobs = JobManager(_store)
register_scene_tools(mcp, _store)
register_flow_tools(mcp, _store)
register_recording_tools(mcp, _store)
register_render_tools(mcp, _store, _jobs)
register_prompts_resources(mcp, _store)

from demo_studio_mcp import flow_tools as _flow_tools
from demo_studio_mcp import recording_tools as _recording_tools
from demo_studio_mcp import render_tools as _render_tools
from demo_studio_mcp import scene_tools as _scene_tools

demo_add_title_scene = _scene_tools.demo_add_title_scene
demo_add_screenshot_scene = _scene_tools.demo_add_screenshot_scene
demo_add_summary_slide = _scene_tools.demo_add_summary_slide
demo_update_scene = _scene_tools.demo_update_scene
demo_reorder_scenes = _scene_tools.demo_reorder_scenes
demo_delete_scene = _scene_tools.demo_delete_scene
demo_validate_flow_spec = _flow_tools.demo_validate_flow_spec
demo_add_flow_diagram_scene = _flow_tools.demo_add_flow_diagram_scene
demo_record_web_clip = _recording_tools.demo_record_web_clip
demo_add_video_clip_scene = _recording_tools.demo_add_video_clip_scene
demo_import_audio_or_transcript = _recording_tools.demo_import_audio_or_transcript
demo_preview_frame = _render_tools.demo_preview_frame
demo_render_project = _render_tools.demo_render_project
demo_get_render_status = _render_tools.demo_get_render_status
demo_cancel_render = _render_tools.demo_cancel_render
demo_export_presentation = _render_tools.demo_export_presentation

_PROJECT = "Project id returned by demo_create_project or demo_list_projects."
_READ = ToolAnnotations(read_only_hint=True)
_DESTROY = ToolAnnotations(destructive_hint=True)

_VOICE_CACHE = "voices-edge.json"


# ============================================================
# CATEGORY 1: Environment & Setup (3 tools)
# ============================================================


@mcp.tool(annotations=_READ, structured_output=False)
def demo_check_environment() -> str:
    """
    Report whether this machine can render a demo.

    Checks Python, ffmpeg, ffprobe, Chromium, edge-tts reachability, and
    whether the data root is writable. Nothing is modified.

    Example:
        demo_check_environment()
    """
    lines: list[str] = []
    ok = True

    lines.append(f"✅ python: {sys.version.split()[0]} ({sys.executable})")

    ffmpeg = resolve_ffmpeg()
    if ffmpeg:
        lines.append(f"✅ ffmpeg: {ffmpeg}")
        lines.append(f"  version: {tool_version(ffmpeg)}")
    else:
        ok = False
        lines.append("❌ ffmpeg: not found")
        lines.append("  hint: install FFmpeg and put it on PATH, or set DEMO_STUDIO_FFMPEG")

    ffprobe = resolve_ffprobe()
    if ffprobe:
        lines.append(f"✅ ffprobe: {ffprobe}")
    else:
        lines.append("⚠️ ffprobe: not found. Durations will be parsed from ffmpeg -i stderr.")
        lines.append("  hint: install ffprobe or set DEMO_STUDIO_FFPROBE")

    chromium, browser_source = browser_executable_info()
    if chromium:
        lines.append(f"✅ chromium ({browser_source}): {chromium}")
    else:
        ok = False
        lines.append("❌ chromium: Playwright Chromium and system Chrome/Edge were not found")
        lines.append(
            "  hint: uv run playwright install chromium (or set DEMO_STUDIO_BROWSER_CHANNEL=chrome or msedge)"
        )

    voices_exc = _edge_reachability_error()
    if voices_exc is None:
        lines.append("✅ edge-tts: voice list reachable")
    else:
        ok = False
        lines.append(f"❌ edge-tts: {voices_exc}")
        hint = (
            TLS_INSPECTION_HINT
            if is_ssl_error(voices_exc)
            else "retry, or set an OpenAI/ElevenLabs key with demo_set_tts_credentials"
        )
        lines.append(f"  hint: {hint}")

    root = _writable_root()
    if root is None:
        ok = False
        lines.append("❌ data root: not writable")
        lines.append("  hint: set DEMO_STUDIO_HOME to a writable folder")
    else:
        lines.append(f"✅ data root: {root}")

    head = "✅ Environment is ready" if ok else "⚠️ Environment has problems"
    return head + "\n" + "\n".join(f"  {line}" if not line.startswith("  ") else line for line in lines)


@mcp.tool(structured_output=False)
def demo_set_tts_credentials(
    provider: Annotated[str, Field(description="TTS provider: openai or elevenlabs.")],
    api_key: Annotated[str, Field(description="API key. It is never echoed back.")],
    save_to_cache: Annotated[bool, Field(description="Persist the key in the local cache file.")] = False,
) -> str:
    """
    Store an optional TTS API key for OpenAI or ElevenLabs.

    The key is kept in memory. It is written to the cache file only when
    save_to_cache is true. The key is never printed.

    Example:
        demo_set_tts_credentials(provider="openai", api_key="sk-...", save_to_cache=False)
    """
    provider = provider.strip().lower()
    try:
        _credentials.set_key(provider, api_key, save_to_cache)
    except ValueError as exc:
        return fmt_err(str(exc), "use provider 'openai' or 'elevenlabs' and a non-empty api_key")
    persisted = "yes" if save_to_cache else "no"
    where = "this process and the local cache" if save_to_cache else "this process only"
    return fmt_ok(
        "TTS credentials saved",
        [f"provider: {provider}", f"persisted: {persisted}", f"scope: {where}"],
    )


@mcp.tool(annotations=_READ, structured_output=False)
def demo_list_voices(
    provider: Annotated[str, Field(description="edge, openai, or elevenlabs.")],
    language: Annotated[str | None, Field(description="Optional locale prefix such as en-US.")] = None,
) -> str:
    """
    List voices for a TTS provider.

    Edge voices are cached for 24 hours. OpenAI uses the public voice names.
    ElevenLabs needs a key from demo_set_tts_credentials.

    Example:
        demo_list_voices(provider="edge", language="en-US")
    """
    provider = provider.strip().lower()
    try:
        voices = _list_voices(provider, language)
    except Exception as exc:
        print(f"list voices failed: {exc}", file=sys.stderr)
        hint = TLS_INSPECTION_HINT if is_ssl_error(exc) else "retry, or pick provider edge, openai, or elevenlabs"
        return fmt_err(str(exc), hint)
    if not voices:
        return fmt_err("no voices matched", "drop the language filter or check the provider name")
    lines = [f"{item['name']}  locale={item['locale']}  gender={item['gender']}" for item in voices[:80]]
    return fmt_ok(f"{len(voices)} voice(s) for {provider}", lines, voices[:80])


# ============================================================
# CATEGORY 2: Projects (4 tools)
# ============================================================


@mcp.tool(structured_output=False)
def demo_create_project(
    name: Annotated[str, Field(description="Human-readable project name.")],
    theme: Annotated[str, Field(description="saas-dark, saas-light, terminal, or minimal.")] = "saas-dark",
    aspect_ratio: Annotated[str, Field(description="16:9, 9:16, or 1:1.")] = "16:9",
    fps: Annotated[int, Field(description="24, 30, or 60.")] = 30,
    output_dir: Annotated[str | None, Field(description="Existing folder to create the project in. Default is DEMO_STUDIO_HOME.")] = None,
    resolution: Annotated[str | None, Field(description="Optional WxH. Must match the aspect ratio.")] = None,
) -> str:
    """
    Create a project folder and an empty storyboard.

    The project id is the folder name. User files added later are copied
    into that folder. The original paths are not kept.

    Example:
        demo_create_project(name="Acme API Demo", theme="saas-dark", aspect_ratio="16:9", fps=30)
    """
    if theme not in THEMES:
        return fmt_err(f"unknown theme {theme}", "use saas-dark, saas-light, terminal, or minimal")
    if aspect_ratio not in ALLOWED_RESOLUTIONS:
        return fmt_err(f"unknown aspect_ratio {aspect_ratio}", "use 16:9, 9:16, or 1:1")
    pair = None
    if resolution:
        try:
            width, height = resolution.lower().replace(" ", "").split("x")
            pair = (int(width), int(height))
        except ValueError:
            return fmt_err(f"bad resolution {resolution}", "use a size such as 1920x1080")
    try:
        project = _store.create(name, output_dir, theme, aspect_ratio, pair, fps)
    except Exception as exc:
        return fmt_err(str(exc), "check theme, aspect_ratio, resolution, and output_dir")
    return fmt_ok(
        "Project created",
        [f"project_id: {project.project_id}", f"folder: {project.folder}", f"theme: {theme}", f"fps: {fps}"],
        {"project_id": project.project_id, "folder": project.folder},
    )


@mcp.tool(annotations=_READ, structured_output=False)
def demo_list_projects() -> str:
    """
    List projects under the data root and any indexed output folders.

    Example:
        demo_list_projects()
    """
    try:
        projects = _store.list_projects()
    except Exception as exc:
        return fmt_err(str(exc), "check DEMO_STUDIO_HOME")
    if not projects:
        return fmt_ok("No projects yet", ["hint: call demo_create_project"])
    rows = []
    lines = []
    for project in projects:
        rows.append(
            {
                "project_id": project.project_id,
                "name": project.name,
                "scenes": len(project.scenes),
                "updated_at": project.updated_at,
            }
        )
        lines.append(
            f"{project.project_id}  name={project.name}  scenes={len(project.scenes)}  updated={project.updated_at}"
        )
    return fmt_ok(f"{len(projects)} project(s)", lines, rows)


@mcp.tool(annotations=_READ, structured_output=False)
def demo_get_project(
    project_id: Annotated[str, Field(description=_PROJECT)],
) -> str:
    """
    Show project settings and the scene table, including cache status.

    Example:
        demo_get_project(project_id="acme-api-3f9a1c")
    """
    try:
        project = _store.load(project_id)
    except Exception as exc:
        return fmt_err(str(exc), "call demo_list_projects to see valid ids")
    scenes = []
    lines = [
        f"name: {project.name}",
        f"folder: {project.folder}",
        f"theme: {project.settings.theme}",
        f"resolution: {project.settings.resolution[0]}x{project.settings.resolution[1]}",
        f"fps: {project.settings.fps}",
    ]
    for index, scene in enumerate(project.scenes, start=1):
        cached = False
        if scene.content_hash:
            cached = cache_clip_path(project, scene.scene_id, scene.content_hash).is_file()
        scenes.append(
            {
                "order": index,
                "scene_id": scene.scene_id,
                "type": scene.type,
                "title": scene.title,
                "status": scene.status,
                "duration_sec": scene.duration_sec,
                "cached": cached,
            }
        )
        lines.append(
            f"{index}. {scene.scene_id}  {scene.type}  {scene.title}  status={scene.status}  cached={cached}"
        )
    payload = {
        "project_id": project.project_id,
        "settings": project.settings.model_dump(mode="json"),
        "scenes": scenes,
    }
    return fmt_ok(f"Project {project.project_id}", lines, payload)


@mcp.tool(annotations=_DESTROY, structured_output=False)
def demo_delete_project(
    project_id: Annotated[str, Field(description=_PROJECT)],
    confirm: Annotated[bool, Field(description="Must be true to delete the project folder.")] = False,
) -> str:
    """
    Delete a project folder.

    Without confirm=true this only describes the folder that would be removed.

    Example:
        demo_delete_project(project_id="acme-api-3f9a1c", confirm=True)
    """
    try:
        project = _store.load(project_id)
    except Exception as exc:
        return fmt_err(str(exc), "call demo_list_projects to see valid ids")
    if not confirm:
        return fmt_ok(
            "Confirmation required",
            [
                f"would delete project_id: {project.project_id}",
                f"folder: {project.folder}",
                f"scenes: {len(project.scenes)}",
                "pass confirm=true to delete this folder",
            ],
        )
    try:
        folder = _store.delete(project_id)
    except Exception as exc:
        return fmt_err(str(exc), "the folder was not deleted")
    return fmt_ok("Project deleted", [f"project_id: {project_id}", f"folder: {folder}"])


def _writable_root() -> str | None:
    from demo_studio_mcp.project_store import data_root

    try:
        root = data_root()
        probe = root / ".write-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return str(root)
    except OSError as exc:
        print(f"data root is not writable: {exc}", file=sys.stderr)
        return None


def _edge_reachability_error() -> Exception | None:
    try:
        _list_voices("edge", None, reachability=True)
        return None
    except Exception as exc:
        return exc


def _edge_reachability() -> str | None:
    exc = _edge_reachability_error()
    return str(exc) if exc is not None else None


def _list_voices(provider: str, language: str | None, reachability: bool = False) -> list[dict[str, str]]:
    if provider in ("edge", "edge-tts"):
        voices = _edge_voices()
    elif provider == "openai":
        voices = [
            {"name": name, "locale": "multilingual", "gender": "unspecified"}
            for name in ("alloy", "ash", "ballad", "coral", "echo", "fable", "onyx", "nova", "sage", "shimmer", "verse")
        ]
    elif provider == "elevenlabs":
        key = _credentials.get_key("elevenlabs")
        if not key:
            raise RuntimeError("ElevenLabs key is not set")
        voices = _elevenlabs_voices(key)
    else:
        raise RuntimeError(f"unknown provider {provider}")
    if language:
        prefix = language.lower()
        voices = [item for item in voices if item["locale"].lower().startswith(prefix) or prefix in item["name"].lower()]
    if reachability and provider in ("edge", "edge-tts") and not voices:
        raise RuntimeError("edge-tts returned no voices")
    return voices


def _edge_voices() -> list[dict[str, str]]:
    cache = _credentials.cache_dir / _VOICE_CACHE
    if cache.is_file():
        try:
            payload = json.loads(cache.read_text(encoding="utf-8"))
            age = __import__("time").time() - float(payload.get("fetched_at", 0))
            if age < 86400 and payload.get("voices"):
                return payload["voices"]
        except (OSError, json.JSONDecodeError, ValueError):
            pass
    import edge_tts

    async def _fetch():
        return await asyncio.wait_for(edge_tts.list_voices(), timeout=12)

    raw = asyncio.run(_fetch())
    voices = [
        {
            "name": item.get("ShortName", ""),
            "locale": item.get("Locale", ""),
            "gender": item.get("Gender", ""),
        }
        for item in raw
        if item.get("ShortName")
    ]
    try:
        cache.write_text(
            json.dumps({"fetched_at": __import__("time").time(), "voices": voices}),
            encoding="utf-8",
        )
    except OSError as exc:
        print(f"Could not cache edge voices: {exc}", file=sys.stderr)
    return voices


def _elevenlabs_voices(api_key: str) -> list[dict[str, str]]:
    import httpx

    response = httpx.get(
        "https://api.elevenlabs.io/v1/voices",
        headers={"xi-api-key": api_key},
        timeout=20,
        verify=os_trust_ssl_context(),
    )
    response.raise_for_status()
    voices = []
    for item in response.json().get("voices", []):
        labels = item.get("labels") or {}
        voices.append(
            {
                "name": item.get("voice_id", ""),
                "locale": labels.get("accent") or labels.get("language") or "",
                "gender": labels.get("gender") or "unspecified",
            }
        )
    return voices


# ============================================================
# Health and entry point
# ============================================================


@mcp.custom_route("/health", methods=["GET"])
async def health_check(_request):
    return JSONResponse({"status": "healthy", "server": "demo-studio-mcp"})


def main() -> None:
    """Console entry point for PyPI / uvx installs and hosted HTTP containers."""
    transport = os.environ.get("MCP_TRANSPORT", "").strip().lower()
    if not transport:
        if "--http" in sys.argv or os.environ.get("K_SERVICE"):
            transport = "streamable-http"
        else:
            transport = "stdio"

    if transport in ("http", "streamable-http"):
        mcp.run(
            "streamable-http",
            host=os.environ.get("HOST", "0.0.0.0"),
            port=int(os.environ.get("PORT", "8080")),
            stateless_http=True,
            json_response=True,
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        )
    elif transport == "sse":
        mcp.run("sse", host=os.environ.get("HOST", "0.0.0.0"), port=int(os.environ.get("PORT", "8080")))
    else:
        mcp.run("stdio")


if __name__ == "__main__":
    main()
