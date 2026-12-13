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
import re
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
    resolve_ffmpeg,
    resolve_ffprobe,
    tool_version,
)
from demo_studio_mcp.credential_store import CredentialStore
from demo_studio_mcp.flow_tools import register_flow_tools
from demo_studio_mcp.models import ALLOWED_RESOLUTIONS, COLOR_PATTERN, LOGO_SUFFIXES, Settings, transition_name
from demo_studio_mcp.plugins import load_plugins
from demo_studio_mcp.project_store import ProjectStore, cache_clip_path, fmt_err, fmt_ok
from demo_studio_mcp.prompts_resources import register_prompts_resources
from demo_studio_mcp.recording_tools import register_recording_tools
from demo_studio_mcp.render_jobs import JobManager
from demo_studio_mcp.render_tools import register_render_tools
from demo_studio_mcp.review_tools import register_review_tools
from demo_studio_mcp.scene_tools import register_scene_tools
from demo_studio_mcp.slide_tools import register_slide_tools
from demo_studio_mcp.theme_tools import parse_json_object, register_theme_tools
from demo_studio_mcp.themes import resolve_theme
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
        "Run demo_check_environment first. demo_list_scene_types shows every scene type with an example and recipes "
        "(product demo, exec update, tutorial, launch, explainer, data report, release notes, case study) that "
        "demo_import_storyboard(storyboard='recipe:<name>') turns into a starter video. Create a project with demo_create_project, add scenes "
        "with the demo_add_* tools, preview with demo_preview_frame, then call demo_render_project "
        "and poll demo_get_render_status. All tools take project_id; ids come from demo_list_projects. "
        "Slide templates: demo_add_hero_scene, demo_add_demo_split_scene (app window with live video), "
        "demo_add_story_scene, demo_add_timeline_scene, demo_add_process_kpi_scene, demo_add_tiles_scene, demo_add_multi_clip_scene. "
        "General-purpose slides: demo_add_bullets_scene (key points), demo_add_compare_scene (before/after, us vs them), "
        "demo_add_chart_scene (bar, column, line, donut), demo_add_quote_scene (testimonial), demo_add_code_scene (code walkthrough). "
        "Use narration_mode='lines' with {sentence, frac} anchors to sync animation to speech, render with draft=true "
        "first, then check the result with demo_contact_sheet and demo_verify_render."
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
register_theme_tools(mcp, _store)
register_slide_tools(mcp, _store)
register_review_tools(mcp, _store)
register_prompts_resources(mcp, _store)
load_plugins(mcp, _store, _jobs)

from demo_studio_mcp import flow_tools as _flow_tools
from demo_studio_mcp import recording_tools as _recording_tools
from demo_studio_mcp import render_tools as _render_tools
from demo_studio_mcp import review_tools as _review_tools
from demo_studio_mcp import scene_tools as _scene_tools
from demo_studio_mcp import slide_tools as _slide_tools
from demo_studio_mcp import theme_tools as _theme_tools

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
demo_list_themes = _theme_tools.demo_list_themes
demo_create_theme = _theme_tools.demo_create_theme
demo_preview_theme = _theme_tools.demo_preview_theme
demo_delete_theme = _theme_tools.demo_delete_theme
demo_set_project_theme = _theme_tools.demo_set_project_theme
demo_add_hero_scene = _slide_tools.demo_add_hero_scene
demo_add_demo_split_scene = _slide_tools.demo_add_demo_split_scene
demo_add_story_scene = _slide_tools.demo_add_story_scene
demo_add_timeline_scene = _slide_tools.demo_add_timeline_scene
demo_add_process_kpi_scene = _slide_tools.demo_add_process_kpi_scene
demo_add_tiles_scene = _slide_tools.demo_add_tiles_scene
demo_add_bullets_scene = _slide_tools.demo_add_bullets_scene
demo_add_compare_scene = _slide_tools.demo_add_compare_scene
demo_add_chart_scene = _slide_tools.demo_add_chart_scene
demo_add_quote_scene = _slide_tools.demo_add_quote_scene
demo_add_code_scene = _slide_tools.demo_add_code_scene
demo_add_multi_clip_scene = _slide_tools.demo_add_multi_clip_scene
demo_add_scene = _slide_tools.demo_add_scene
demo_duplicate_scene = _slide_tools.demo_duplicate_scene
demo_export_storyboard = _slide_tools.demo_export_storyboard
demo_import_storyboard = _slide_tools.demo_import_storyboard
demo_list_scene_types = _slide_tools.demo_list_scene_types
demo_contact_sheet = _review_tools.demo_contact_sheet
demo_verify_render = _review_tools.demo_verify_render

_PROJECT = "Project id returned by demo_create_project or demo_list_projects."
_THEME = (
    "Any theme from demo_list_themes (e.g. saas-dark, midnight-aurora, blueprint), a custom theme from "
    "demo_create_theme, or a generated name: gen-<rrggbb>[-dark|-light][-harmony][-backdrop] or mood-<mood>[-dark|-light]."
)
_BACKDROP = (
    'JSON backdrop override, e.g. {"style": "aurora", "animated": true, "intensity": 0.6}. Styles: solid, gradient, '
    "radial, mesh, aurora, grid, dots, blueprint, waves, particles, bokeh, noise, stripes. Also colors, angle, speed, vignette, grain."
)
_FLOW_STYLE = (
    'JSON flow style, e.g. {"node": {"shape": "pill", "fill": "glass"}, "edge": {"curve": "elbow", "dash": "dashed", '
    '"arrow": true, "flow": true}, "packet": {"shape": "diamond"}}.'
)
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
# CATEGORY 2: Projects (5 tools)
# ============================================================


@mcp.tool(structured_output=False)
def demo_create_project(
    name: Annotated[str, Field(description="Human-readable project name.")],
    theme: Annotated[str, Field(description=_THEME)] = "saas-dark",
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
        demo_create_project(name="Acme API Demo", theme="midnight-aurora", aspect_ratio="16:9", fps=30)
        demo_create_project(name="Acme API Demo", theme="gen-e6007e-dark-triadic-aurora")
    """
    try:
        resolve_theme(theme)
    except ValueError as exc:
        return fmt_err(str(exc), "call demo_list_themes")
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


_COLOR = re.compile(COLOR_PATTERN)
_UNSAFE_FONT = re.compile(r"[;{}<>\\]")
_RESET = "theme"


@mcp.tool(structured_output=False)
def demo_update_project_settings(
    project_id: Annotated[str, Field(description=_PROJECT)],
    theme: Annotated[str | None, Field(description=_THEME + " Changing it clears brand colour overrides unless colours are also passed.")] = None,
    primary_color: Annotated[str | None, Field(description="Colour for highlights, packets, and number chips, e.g. #E6007E. 'theme' clears the override.")] = None,
    accent_color: Annotated[str | None, Field(description="Colour for badges, edges, and icons. 'theme' clears the override.")] = None,
    text_color: Annotated[str | None, Field(description="Colour for main text. 'theme' clears the override.")] = None,
    background_color: Annotated[str | None, Field(description="Colour for the page background. 'theme' clears the override.")] = None,
    font_family: Annotated[str | None, Field(description="CSS font list, or sans, serif, mono, rounded, condensed, display. 'theme' uses the theme's font.")] = None,
    backdrop: Annotated[str | None, Field(description=_BACKDROP + " Applies to every scene on the project theme. '{}' or 'theme' clears it.")] = None,
    flow_style: Annotated[str | None, Field(description=_FLOW_STYLE + " Applies to every flow diagram on the project theme. '{}' or 'theme' clears it.")] = None,
    default_voice: Annotated[str | None, Field(description="Voice used when a render or preview does not name one (see demo_list_voices).")] = None,
    fps: Annotated[int | None, Field(description="24, 30, or 60.")] = None,
    transition_type: Annotated[str | None, Field(description=(
        "Default transition between scenes: fade, fadeblack, fadewhite, dissolve, zoomin, hblur, pixelize, radial, distance, "
        "wipeleft/right/up/down, slideleft/right/up/down, smoothleft/right/up/down, circleopen/close, vertopen/close, "
        "horzopen/close, diagtl/tr/bl/br, squeezeh/v, or none (aliases: cut, zoom, blur, push, iris). "
        'A scene can override it with {"transition_in": "...", "transition_sec": 0.8} (extra or demo_update_scene patch).'
    ))] = None,
    transition_sec: Annotated[float | None, Field(description="Transition length, 0.1 to 2 seconds.")] = None,
    scene_padding_before_sec: Annotated[float | None, Field(description="Silence before narration starts, 0 to 5 seconds.")] = None,
    scene_padding_after_sec: Annotated[float | None, Field(description="Hold after narration ends, 0 to 5 seconds.")] = None,
    min_scene_duration_sec: Annotated[float | None, Field(description="Shortest scene, 0.5 to 30 seconds.")] = None,
    narration_mode: Annotated[str | None, Field(description="scene: one TTS call per scene. lines: one call per sentence with silence trimmed, so animations can anchor to sentences.")] = None,
    line_gap_sec: Annotated[float | None, Field(description="Pause between sentences in lines mode, 0 to 5 seconds.")] = None,
    pronunciations: Annotated[str | None, Field(description='JSON map applied to all narration before TTS, e.g. {"CES": "C E S", "SQL": "sequel"}. \'{}\' clears it.')] = None,
    voice_rate: Annotated[str | None, Field(description="Speaking rate for every scene, e.g. +5% or -10%.")] = None,
    voice_pitch: Annotated[str | None, Field(description="Voice pitch for every scene, e.g. +0Hz or -2Hz.")] = None,
    voice_volume: Annotated[str | None, Field(description="Voice volume for every scene, e.g. +0% or -5%.")] = None,
    kicker: Annotated[str | None, Field(description="Small label at the top right of slide headers, e.g. 'ACME  ·  PRODUCT TOUR'. 'theme' uses the theme's kicker.")] = None,
    logo_path: Annotated[str | None, Field(description=(
        "Brand logo (PNG with transparency is best; JPG or WebP also work), copied into the project. It sits in a corner of the "
        "whole video and appears large above the kicker on hero cards (the corner logo is hidden on them). 'none' removes it."
    ))] = None,
    logo_position: Annotated[str | None, Field(description="Corner for the logo: top-left, top-right, bottom-left, or bottom-right (default).")] = None,
    logo_size: Annotated[float | None, Field(description="Corner logo height as a fraction of the video height, 0.02 to 0.25 (default 0.06).")] = None,
    logo_opacity: Annotated[float | None, Field(description="Corner logo opacity, 0.1 to 1 (default 0.9).")] = None,
    logo_corner: Annotated[bool | None, Field(description="false keeps the logo out of the corner, so it only appears on hero cards.")] = None,
) -> str:
    """
    Change project-wide look and timing: theme, brand colours, font, default voice, fps, transition, and padding.

    Only the arguments you pass change. These values are part of the render
    cache key, so affected scenes re-render on the next demo_render_project.
    Resolution and aspect ratio stay fixed after creation.

    Example (brand colours and voice):
        demo_update_project_settings(project_id="acme-api-3f9a1c", primary_color="#E6007E", accent_color="#00B4E6", default_voice="en-GB-SoniaNeural")
    Example (new look for the whole video):
        demo_update_project_settings(project_id="acme-api-3f9a1c", theme="neon-cyber", backdrop='{"style": "aurora", "animated": true}', flow_style='{"edge": {"curve": "elbow", "arrow": true}}')
    Example (brand logo in the top-left corner and on hero cards):
        demo_update_project_settings(project_id="acme-api-3f9a1c", logo_path="C:/brand/acme-logo.png", logo_position="top-left", logo_size=0.05)
    """
    try:
        project = _store.load(project_id)
    except Exception as exc:
        return fmt_err(str(exc), "call demo_list_projects to see valid ids")
    data = project.settings.model_dump(mode="json")
    changed: list[str] = []
    if theme is not None:
        try:
            resolve_theme(theme)
        except ValueError as exc:
            return fmt_err(str(exc), "call demo_list_themes")
        data["theme"] = theme
        data["brand"] = {}
        changed.append("theme")
    for key, value in (("primary", primary_color), ("accent", accent_color), ("text", text_color), ("background", background_color)):
        if value is None:
            continue
        value = value.strip()
        if value.lower() in (_RESET, ""):
            data["brand"][key] = None
        elif not _COLOR.match(value):
            return fmt_err(f"{key}_color must be a colour such as #E6007E, got {value!r}", "pass #RGB, #RRGGBB, #RRGGBBAA, rgb(), rgba(), or 'theme'")
        else:
            data["brand"][key] = value
        changed.append(f"{key}_color")
    if font_family is not None:
        value = font_family.strip()
        if value.lower() == _RESET:
            data["font_family"] = None
        elif not value or _UNSAFE_FONT.search(value):
            return fmt_err("font_family must be a plain CSS font list", "use names separated by commas, without ; { } < > or backslashes")
        else:
            data["font_family"] = value
        changed.append("font_family")
    for name, raw in (("backdrop", backdrop), ("flow_style", flow_style)):
        if raw is None:
            continue
        if raw.strip().lower() == _RESET:
            data[name] = None
        else:
            try:
                data[name] = parse_json_object(raw, name) or None
            except ValueError as exc:
                return fmt_err(str(exc), "pass a JSON object, for example " + ('{"style": "mesh"}' if name == "backdrop" else '{"edge": {"curve": "elbow"}}'))
        changed.append(name)
    if default_voice is not None:
        if not default_voice.strip():
            return fmt_err("default_voice must not be empty", "call demo_list_voices to pick one")
        data["default_voice"] = default_voice.strip()
        changed.append("default_voice")
    if fps is not None:
        data["fps"] = fps
        changed.append("fps")
    if transition_type is not None:
        try:
            data["transition"]["type"] = transition_name(transition_type)
        except ValueError as exc:
            return fmt_err(str(exc), "pick a listed transition")
        changed.append("transition_type")
    ranges = (
        ("transition_sec", transition_sec, 0.1, 2.0, ("transition", "duration_sec")),
        ("scene_padding_before_sec", scene_padding_before_sec, 0.0, 5.0, ("scene_padding_before_sec",)),
        ("scene_padding_after_sec", scene_padding_after_sec, 0.0, 5.0, ("scene_padding_after_sec",)),
        ("min_scene_duration_sec", min_scene_duration_sec, 0.5, 30.0, ("min_scene_duration_sec",)),
    )
    for name, value, low, high, path in ranges:
        if value is None:
            continue
        if not low <= value <= high:
            return fmt_err(f"{name} must be between {low} and {high}", "pick a value in that range")
        target = data
        for part in path[:-1]:
            target = target[part]
        target[path[-1]] = value
        changed.append(name)
    if narration_mode is not None:
        if narration_mode not in ("scene", "lines"):
            return fmt_err("narration_mode must be scene or lines", "use lines for sentence-anchored animation")
        data["narration_mode"] = narration_mode
        changed.append("narration_mode")
    if line_gap_sec is not None:
        data["line_gap_sec"] = line_gap_sec
        changed.append("line_gap_sec")
    if pronunciations is not None:
        try:
            parsed = parse_json_object(pronunciations, "pronunciations") if pronunciations.strip().lower() != _RESET else {}
        except ValueError as exc:
            return fmt_err(str(exc), 'pass a JSON object such as {"CES": "C E S"}')
        if any(not isinstance(value, str) for value in parsed.values()):
            return fmt_err("every pronunciation must be a string", 'for example {"SQL": "sequel"}')
        data["pronunciations"] = parsed
        changed.append("pronunciations")
    for name, value in (("voice_rate", voice_rate), ("voice_pitch", voice_pitch), ("voice_volume", voice_volume)):
        if value is not None:
            data[name] = value.strip()
            changed.append(name)
    if kicker is not None:
        data["kicker"] = None if kicker.strip().lower() in (_RESET, "") else kicker.strip()
        changed.append("kicker")
    if logo_path is not None:
        if logo_path.strip().lower() in ("none", _RESET, ""):
            data["logo"] = None
        elif not logo_path.strip().lower().endswith(LOGO_SUFFIXES):
            return fmt_err("logo_path must be a PNG, JPG, or WebP image", "convert an SVG logo to PNG first")
        else:
            try:
                data["logo"] = {**(data.get("logo") or {}), "path": _store.copy_asset(logo_path.strip(), project)}
            except ValueError as exc:
                return fmt_err(str(exc), "pass the full path of the logo file")
        changed.append("logo_path")
    logo_style = {key: value for key, value in (("position", logo_position), ("size", logo_size), ("opacity", logo_opacity), ("corner", logo_corner)) if value is not None}
    if logo_style:
        if not data.get("logo"):
            return fmt_err("the project has no logo yet", "pass logo_path too")
        data["logo"].update(logo_style)
        changed += [f"logo_{key}" for key in logo_style]
    if not changed:
        return fmt_err("nothing to change", "pass at least one setting")
    try:
        project.settings = Settings.model_validate(data)
        _store.save(project)
    except Exception as exc:
        return fmt_err(str(exc), "nothing was saved; check the values")
    settings = project.settings
    brand = settings.brand.model_dump()
    overrides = ", ".join(f"{key}={value}" for key, value in brand.items() if value) or "none (theme colours)"
    lines = [
        f"changed: {', '.join(changed)}",
        f"theme: {settings.theme}",
        f"brand overrides: {overrides}",
        f"font_family: {settings.font_family or 'theme default'}",
        f"backdrop: {json.dumps(settings.backdrop) if settings.backdrop else 'theme default'}",
        f"flow_style: {json.dumps(settings.flow_style) if settings.flow_style else 'theme default'}",
        f"default_voice: {settings.default_voice}",
        f"fps: {settings.fps}",
        f"transition: {settings.transition.type} {settings.transition.duration_sec}s",
        f"narration: {settings.narration_mode} mode, gap {settings.line_gap_sec}s, voice {settings.voice_rate} {settings.voice_pitch} {settings.voice_volume}",
        f"pronunciations: {len(settings.pronunciations)}",
        f"kicker: {settings.kicker or 'theme default'}",
    ]
    if settings.logo:
        logo = settings.logo
        where = f"{logo.position}, {logo.size:g} of the height, opacity {logo.opacity:g}" if logo.corner else "hero cards only"
        lines.append(f"logo: {logo.path} ({where})")
    return fmt_ok("Project settings updated", lines, {"changed": changed, "settings": settings.model_dump(mode="json")})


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
    return JSONResponse({"status": "healthy", "server": "demo-studio-mcp", "version": __version__})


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
