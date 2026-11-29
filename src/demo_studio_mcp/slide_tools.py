"""
Slide scene tools, scene duplication, and storyboard import/export for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Slide scenes (hero, demo_split, story, timeline, process_kpi, tiles, bullets, compare, chart,
quote, code) and multi_clip take
nested JSON for cards, segments, and steps. Every add tool takes insert_at, and
narration_lines turns on the per-line narration clock that anchors refer to.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any

from mcp_types import ToolAnnotations
from pydantic import Field, ValidationError

from demo_studio_mcp.catalog import ANCHORS, COMMON, GROUPS, RECIPES, SCENE_TYPES, SLIDE_COMMON, recipe_storyboard, scene_fields
from demo_studio_mcp.models import SLIDE_TYPES, Settings, parse_scene
from demo_studio_mcp.project_store import ProjectStore, fmt_err, fmt_ok, insert_scene
from demo_studio_mcp.scene_tools import (
    ASSET_FIELDS,
    PATCH_LOCKED,
    apply_scene_patch,
    background_asset,
    check_theme,
    copy_segment_assets,
)
from demo_studio_mcp.slides import unknown_icons
from demo_studio_mcp.theme_tools import parse_json_object

_PROJECT = "Project id returned by demo_create_project or demo_list_projects."
_DESTROY = ToolAnnotations(destructive_hint=True)
_READ = ToolAnnotations(read_only_hint=True)
_INSERT = "Storyboard position: 0 = first scene. Omit to append at the end."
_LINES = (
    "JSON array of narration lines, one sentence each. Each line is synthesized separately, trimmed of silence, "
    "and placed lead_sec + previous lines + gap_sec apart; anchors such as {\"sentence\": 2, \"frac\": 0.5} refer to these lines."
)
_SCRIPT = "Plain narration instead of narration_lines (split into sentences for anchors)."
_ANCHOR = 'Anchors: {"sentence": k} (0-based line), {"sentence": k, "frac": 0.5}, {"time_sec": 3.2}, plus "offset_sec".'
_COLORS = "Colours are theme tokens (primary, secondary, accent, success, warning, danger, text, muted) or CSS colours."
_SUBTITLE = "Optional line under the slide title."
_CHAPTER = 'Chapter chip: "auto" numbers slides 01, 02, ... (consecutive slides with the same title share a number), a fixed label, or "" for none.'
_EXTRA = (
    "Optional JSON object of any other scene fields, e.g. {\"lead_sec\": 0.8, \"voice_rate\": \"+5%\", \"theme_override\": \"neon-dark\", "
    "\"backdrop\": {\"style\": \"orbs\"}, \"transition_in\": \"circleopen\", \"transition_sec\": 0.8} (transition_in is the "
    "transition from the previous scene into this one; \"none\" is a hard cut)."
)
STORYBOARD_SETTINGS = (
    "theme", "brand", "font_family", "backdrop", "flow_style", "default_voice", "transition", "scene_padding_before_sec",
    "scene_padding_after_sec", "min_scene_duration_sec", "narration_mode", "line_gap_sec", "pronunciations",
    "voice_rate", "voice_pitch", "voice_volume", "kicker", "logo",
)


def json_list(raw: str | list | None, label: str) -> list | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, list):
        return raw
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{label} is not valid JSON ({exc})") from exc
    if not isinstance(value, list):
        raise ValueError(f"{label} must be a JSON array")
    return value


def json_value(raw: str | dict | None, label: str) -> dict | None:
    return parse_json_object(raw, label) or None


def prepare_payload(store: ProjectStore, project, payload: dict[str, Any]) -> dict[str, Any]:
    """Copy referenced files into the project and fill managed fields for a new scene."""
    data = {key: value for key, value in payload.items() if value is not None and key not in PATCH_LOCKED - {"type"}}
    for key in ASSET_FIELDS & set(data):
        path = data[key]
        if not path or (not Path(path).is_absolute() and (Path(project.folder) / path).is_file()):
            continue
        data[key] = background_asset(store, project, path) if key == "background_path" else store.copy_asset(path, project)
    if "segments" in data:
        data["segments"] = copy_segment_assets(store, project, data["segments"])
    if data.get("theme_override"):
        check_theme(data["theme_override"])
    data["scene_id"] = store.new_scene_id()
    return data


def build_scene(store: ProjectStore, project, payload: dict[str, Any]):
    scene = parse_scene(prepare_payload(store, project, payload))
    scene.narration_source = "tts" if scene.narration_script else "none"
    return scene


def _summary(scene, position: int) -> tuple[list[str], dict[str, Any]]:
    lines = [f"scene_id: {scene.scene_id}", f"type: {scene.type}", f"position: {position}"]
    if scene.narration_lines:
        lines.append(f"narration lines: {len(scene.narration_lines)}")
    unknown = unknown_icons(scene)
    if unknown:
        lines.append(f"warning: unknown icon(s) {', '.join(unknown)} are drawn as the default icon")
    return lines, {"scene_id": scene.scene_id, "type": scene.type, "position": position, "unknown_icons": unknown}


def add_scene(store: ProjectStore, project_id: str, payload: dict[str, Any], insert_at: int | None, extra: str | dict | None = None) -> str:
    try:
        project = store.load(project_id)
        merged = {**payload, **(json_value(extra, "extra") or {})}
        scene = build_scene(store, project, merged)
        position = insert_scene(project, scene, insert_at)
        store.save(project)
    except (ValueError, ValidationError) as exc:
        return fmt_err(str(exc), "fix the named field; nothing was saved")
    except Exception as exc:
        return fmt_err(str(exc), "check project_id and the file paths")
    lines, payload_out = _summary(scene, position)
    return fmt_ok(f"{scene.type} scene added", lines, payload_out)


def export_scene(project, scene) -> dict[str, Any]:
    """A scene as portable storyboard data: no managed fields, file paths absolute."""
    data = scene.model_dump(mode="json", by_alias=True, exclude_none=True, exclude=PATCH_LOCKED - {"type"})
    folder = Path(project.folder)
    for key in ASSET_FIELDS & set(data):
        data[key] = str((folder / data[key]).resolve())
    for segment in data.get("segments", []) or []:
        if segment.get("video_path"):
            segment["video_path"] = str((folder / segment["video_path"]).resolve())
    if data.get("narration_lines"):
        data.pop("narration_script", None)
    return data


def export_storyboard(project) -> dict[str, Any]:
    settings = project.settings.model_dump(mode="json", exclude_none=True)
    if settings.get("logo"):
        settings["logo"]["path"] = str((Path(project.folder) / settings["logo"]["path"]).resolve())
    return {
        "storyboard_version": 1,
        "name": project.name,
        "settings": {key: settings[key] for key in STORYBOARD_SETTINGS if key in settings},
        "scenes": [export_scene(project, scene) for scene in project.scenes],
    }


def load_storyboard_text(text: str, suffix: str = "") -> dict[str, Any]:
    stripped = text.strip()
    if suffix in (".yaml", ".yml") or (stripped and stripped[0] not in "{["):
        try:
            import yaml
        except ImportError as exc:
            raise ValueError("YAML storyboards need PyYAML: pip install 'demo-studio-mcp[yaml]', or use JSON") from exc
        data = yaml.safe_load(stripped)
    else:
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValueError(f"storyboard is not valid JSON ({exc})") from exc
    if isinstance(data, list):
        data = {"scenes": data}
    if not isinstance(data, dict) or not isinstance(data.get("scenes"), list):
        raise ValueError("a storyboard is an object with a scenes array (or just the array)")
    return data


def dump_storyboard(data: dict[str, Any], fmt: str) -> str:
    if fmt == "yaml":
        try:
            import yaml
        except ImportError as exc:
            raise ValueError("YAML export needs PyYAML: pip install 'demo-studio-mcp[yaml]', or use format=json") from exc
        return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=120)
    return json.dumps(data, indent=2, ensure_ascii=False)


def register_slide_tools(mcp, store: ProjectStore) -> None:
    """Register slide scene adds, duplicate, and storyboard import/export."""

    # ============================================================
    # CATEGORY 9: Slide scenes (7 tools)
    # ============================================================

    @mcp.tool(structured_output=False)
    def demo_add_hero_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        title: Annotated[str, Field(description="First title line, large.")],
        title_line2: Annotated[str | None, Field(description="Second title line, drawn in the theme gradient.")] = None,
        kicker: Annotated[str | None, Field(description="Small spaced capitals above the title, e.g. 'AMDOCS  ·  COGNITIVE CORE'.")] = None,
        subtitle: Annotated[str | None, Field(description="Light line under the title.")] = None,
        chips: Annotated[str | None, Field(description='JSON list of pills: [{"text": "Billing Care", "color": "primary", "icon": "card", "filled": false, "at": {...}}]. ' + _COLORS)] = None,
        badge: Annotated[str | None, Field(description='JSON pill under the chips, e.g. {"text": "NO CHANGE TO THE CORE", "icon": "lock", "color": "success"}.')] = None,
        footer: Annotated[str | None, Field(description="Closing line, e.g. 'Thank you'.")] = None,
        align: Annotated[str, Field(description="left (opening card) or center (closing card).")] = "left",
        background_path: Annotated[str | None, Field(description="Image or video behind the card, darkened on the text side.")] = None,
        video_start_sec: Annotated[float, Field(description="Background video in-point.")] = 0,
        video_end_sec: Annotated[float | None, Field(description="Background video out-point. The range is stretched to the scene length; omit to loop.")] = None,
        fade_out_sec: Annotated[float, Field(description="Fade to the theme background at the end, 0 to 3 s.")] = 0,
        logo_path: Annotated[str | None, Field(description="Logo above the kicker on this card (PNG/JPG/WebP, copied into the project). Default: the project logo, if set.")] = None,
        show_logo: Annotated[bool, Field(description="false draws no logo on this card.")] = True,
        narration_lines: Annotated[str | None, Field(description=_LINES)] = None,
        narration_script: Annotated[str | None, Field(description=_SCRIPT)] = None,
        duration_sec: Annotated[float | None, Field(description="Length when there is no narration.")] = None,
        insert_at: Annotated[int | None, Field(description=_INSERT)] = None,
        extra: Annotated[str | None, Field(description=_EXTRA + " Also title_at, title2_at, subtitle_at, footer_at anchors, overlay (left, center, none), and corner_logo (true shows the corner logo on this card too).")] = None,
    ) -> str:
        """
        Add an opening or closing hero card: kicker, two-line title, subtitle, chips, and a badge over a video or the theme backdrop.

        Elements appear on the narration clock: the title right away, the subtitle on line 1,
        the chips on line 2 (left) or line 1 (center), the footer on the last line.

        Example:
            demo_add_hero_scene(project_id="acme-3f9a1c", title="AI Agents", title_line2="for CES Classic",
                kicker="AMDOCS  ·  COGNITIVE CORE", background_path="C:/media/aos.mp4", video_start_sec=42, video_end_sec=57,
                chips='[{"text": "Billing Care"}, {"text": "Sales"}]', narration_lines='["Our customers are asking for AI.", "Today, we have an answer."]')
        """
        try:
            payload = {
                "type": "hero", "title": title, "title_line2": title_line2, "kicker": kicker, "subtitle": subtitle,
                "chips": json_list(chips, "chips"), "badge": json_value(badge, "badge"), "footer": footer, "align": align,
                "background_path": background_path, "video_start_sec": video_start_sec, "video_end_sec": video_end_sec,
                "fade_out_sec": fade_out_sec, "narration_lines": json_list(narration_lines, "narration_lines"),
                "narration_script": narration_script, "requested_duration_sec": duration_sec,
                "logo_path": logo_path, "show_logo": show_logo,
            }
        except ValueError as exc:
            return fmt_err(str(exc), "pass chips as a JSON array and badge as a JSON object")
        return add_scene(store, project_id, payload, insert_at, extra)

    @mcp.tool(structured_output=False)
    def demo_add_demo_split_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        title: Annotated[str, Field(description="Slide title (also the window label unless window_label is set).")],
        video_path: Annotated[str, Field(description="Source screen recording. It is copied into the project.")],
        segments: Annotated[str, Field(description=(
            'JSON list of 1-12 pieces: [{"start_sec": 58, "end_sec": 76, "crop": {"x": 590, "y": 225, "w": 960, "h": 810}}]. '
            "Segment k starts 0.3 s before narration line k and is retimed to fill its slot (fit=false plays at 1x and holds). "
            "crop is in source pixels; video_path per segment mixes sources; at overrides the start. "
            'focus {"box": {"x": 632, "y": 527, "w": 480, "h": 122}, "at_frac": 0.5, "zoom_max": 1.55, "color": null} plays the footage '
            "in the first at_frac of the slot, then freezes, zooms into box (source pixels) and outlines it in the card's colour. " + _ANCHOR
        ))],
        cards: Annotated[str | None, Field(description=(
            'JSON list of up to 4 key-message cards: [{"title": "Customer asks", "text": "...", "icon": "chat", "color": "accent"}]; '
            'value replaces text with a bold coloured line, e.g. "▼ $80.27 lower" (value_color sets its colour, default the card colour). Card k lights up with segment k. ' + _COLORS
        ))] = None,
        subtitle: Annotated[str | None, Field(description=_SUBTITLE)] = None,
        window_label: Annotated[str | None, Field(description="Text in the window title bar.")] = None,
        window_status: Annotated[str | None, Field(description="Status at the right of the title bar, with a green dot. Empty hides it.")] = "LIVE",
        window_side: Annotated[str, Field(description="left or right: which side the app window sits on.")] = "left",
        crossfade_sec: Annotated[float, Field(description="Crossfade between segments, 0 to 1.5 s.")] = 0.35,
        narration_lines: Annotated[str | None, Field(description=_LINES)] = None,
        narration_script: Annotated[str | None, Field(description=_SCRIPT)] = None,
        chapter: Annotated[str | None, Field(description=_CHAPTER)] = "auto",
        insert_at: Annotated[int | None, Field(description=_INSERT)] = None,
        extra: Annotated[str | None, Field(description=_EXTRA)] = None,
    ) -> str:
        """
        Add a live-demo slide: an app window playing cropped clip segments, with key-message cards that light up one by one.

        This is the "show the product working" layout: the recording is cut into segments, each
        retimed to its narration line and crossfaded, inside a macOS-style window; the matching
        card glows while its segment plays.

        Example:
            demo_add_demo_split_scene(project_id="acme-3f9a1c", title="Billing Care Agent", video_path="C:/rec/demo.mp4",
                segments='[{"start_sec": 58, "end_sec": 76, "crop": {"x": 590, "y": 225, "w": 960, "h": 810}}, {"start_sec": 197, "end_sec": 225}]',
                cards='[{"title": "Customer asks", "text": "Quick bill summary", "icon": "chat"}, {"title": "Bill explained", "icon": "doc"}]',
                narration_lines='["A customer asks for a bill summary.", "Moments later, the bill is explained."]')
        """
        try:
            payload = {
                "type": "demo_split", "title": title, "video_path": video_path, "segments": json_list(segments, "segments"),
                "cards": json_list(cards, "cards"), "subtitle": subtitle, "window_label": window_label,
                "window_status": window_status, "window_side": window_side, "crossfade_sec": crossfade_sec,
                "narration_lines": json_list(narration_lines, "narration_lines"), "narration_script": narration_script, "chapter": chapter,
            }
        except ValueError as exc:
            return fmt_err(str(exc), "pass segments and cards as JSON arrays")
        return add_scene(store, project_id, payload, insert_at, extra)

    @mcp.tool(structured_output=False)
    def demo_add_story_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        title: Annotated[str, Field(description="Slide title.")],
        cards: Annotated[str, Field(description=(
            'JSON list of 1-5 cards left to right: [{"id": "cust", "title": "Customer", "subtitle": "chat · app", "icon": "user", "color": "accent"}, '
            '{"id": "core", "title": "AI Core", "items": [{"text": "Billing Agent", "icon": "robot", "tag": "NEW", "muted": false}], '
            '"badge": {"text": "CORE UNCHANGED", "icon": "lock"}}]. Cards with items are drawn taller.'
        ))],
        links: Annotated[str | None, Field(description='JSON list joining neighbouring cards: [{"id": "l1", "from": "cust", "to": "core", "response": true}]. Each link has a request lane and a dashed response lane.')] = None,
        steps: Annotated[str | None, Field(description=(
            'JSON list of timed steps: [{"at": {"sentence": 1}, "focus": ["cust"], "show": ["q"], "hide": [], "thinking": "core", '
            '"send": [{"link": "l1", "direction": "request", "count": 1, "interval_sec": 0.32, "travel_sec": 0.6, "delay_sec": 0, "color": "accent", "counter": "calls"}]}]. '
            "focus glows cards until the next focus step; send launches glowing dots along a lane. " + _ANCHOR
        ))] = None,
        bubbles: Annotated[str | None, Field(description='JSON list of speech bubbles: [{"id": "q", "text": "“Has my bill gone up?”", "card": "cust", "position": "above", "color": "accent"}]. Shown and hidden by steps.')] = None,
        counters: Annotated[str | None, Field(description='JSON list of counting pills above a link: [{"id": "calls", "template": "{n} Classic calls", "final_text": "7–8 Classic calls", "link": "l3"}]. Bursts with counter=id add to it.')] = None,
        banner: Annotated[str | None, Field(description='JSON list of takeaway chips shown at the bottom: [{"text": "One question", "color": "accent"}]. Appears on the last line, or when a step shows "banner".')] = None,
        zoom: Annotated[str | None, Field(description=(
            'JSON camera zoom into one card with a detail panel: {"card": "core", "tag": "APS OFFERING", "heading": "Integration & REST", '
            '"items": [{"title": "Integration layer", "text": "Secure, governed access", "icon": "shield", "at": null}], '
            '"at": null, "out_at": null, "scale": 1.6, "side": "auto"}. Up to 4 items light up in turn while the rest dims. '
            "By default the camera moves on the line before the last len(items) lines, after the last step, and each item takes one of those lines."
        ))] = None,
        subtitle: Annotated[str | None, Field(description=_SUBTITLE)] = None,
        narration_lines: Annotated[str | None, Field(description=_LINES)] = None,
        narration_script: Annotated[str | None, Field(description=_SCRIPT)] = None,
        chapter: Annotated[str | None, Field(description=_CHAPTER)] = "auto",
        insert_at: Annotated[int | None, Field(description=_INSERT)] = None,
        extra: Annotated[str | None, Field(description=_EXTRA)] = None,
    ) -> str:
        """
        Add a story diagram: a row of cards joined by request/response lanes, with dot bursts, counters, speech bubbles, and a takeaway banner.

        Use it for "how it works" explanations: a question travels from a user to a system,
        the system thinks, calls fan out, and the answer comes back. zoom then moves the camera
        into one card and lists what is inside it.

        Example:
            demo_add_story_scene(project_id="acme-3f9a1c", title="How it works",
                cards='[{"id": "cust", "title": "Customer", "icon": "user"}, {"id": "ai", "title": "AI Agent", "icon": "robot"}]',
                links='[{"id": "l1", "from": "cust", "to": "ai"}]',
                steps='[{"at": {"sentence": 1}, "focus": ["cust"], "send": [{"link": "l1"}]}, {"at": {"sentence": 2}, "focus": ["ai"], "thinking": "ai"}]',
                narration_lines='["Here is how it works.", "A customer asks.", "The agent works it out."]')
        """
        try:
            payload = {
                "type": "story", "title": title, "cards": json_list(cards, "cards"), "links": json_list(links, "links"),
                "steps": json_list(steps, "steps"), "bubbles": json_list(bubbles, "bubbles"), "counters": json_list(counters, "counters"),
                "banner": json_list(banner, "banner"), "subtitle": subtitle, "chapter": chapter, "zoom": json_value(zoom, "zoom"),
                "narration_lines": json_list(narration_lines, "narration_lines"), "narration_script": narration_script,
            }
        except ValueError as exc:
            return fmt_err(str(exc), "pass cards, links, steps, bubbles, counters, and banner as JSON arrays, and zoom as a JSON object")
        return add_scene(store, project_id, payload, insert_at, extra)

    @mcp.tool(structured_output=False)
    def demo_add_timeline_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        title: Annotated[str, Field(description="Slide title.")],
        milestones: Annotated[str, Field(description=(
            'JSON list of 2-7 milestones: [{"title": "Billing Care", "status": "ADOPTED", "text": "Live in Classic BSS", "color": null, "at": {"sentence": 1}}]. '
            "Status words pick a colour (ADOPTED/LIVE green, PILOT/BUILD amber, ...) unless color is set; the theme's status_colors win. " + _ANCHOR
        ))],
        today: Annotated[float | None, Field(description="Position of the TODAY marker in milestone units, e.g. 1.5 = between the 2nd and 3rd. The line is solid up to it, dashed after.")] = None,
        today_label: Annotated[str, Field(description="Marker text.")] = "TODAY",
        subtitle: Annotated[str | None, Field(description=_SUBTITLE)] = None,
        narration_lines: Annotated[str | None, Field(description=_LINES)] = None,
        narration_script: Annotated[str | None, Field(description=_SCRIPT)] = None,
        chapter: Annotated[str | None, Field(description=_CHAPTER)] = "auto",
        insert_at: Annotated[int | None, Field(description=_INSERT)] = None,
        extra: Annotated[str | None, Field(description=_EXTRA + " Also today_at.")] = None,
    ) -> str:
        """
        Add a roadmap timeline: milestones alternate above and below a line, each pulsing while it is narrated.

        Without anchors, milestone k appears on narration line k+1 (line 0 introduces the slide)
        when there are enough lines, or spread evenly otherwise.

        Example:
            demo_add_timeline_scene(project_id="acme-3f9a1c", title="Where we are", today=1.5,
                milestones='[{"title": "Billing", "status": "ADOPTED"}, {"title": "Sales", "status": "ADOPTED"}, {"title": "Ordering", "status": "JANUARY 2027"}]')
        """
        try:
            payload = {
                "type": "timeline", "title": title, "milestones": json_list(milestones, "milestones"), "today": today,
                "today_label": today_label, "subtitle": subtitle, "chapter": chapter,
                "narration_lines": json_list(narration_lines, "narration_lines"), "narration_script": narration_script,
            }
        except ValueError as exc:
            return fmt_err(str(exc), "pass milestones as a JSON array")
        return add_scene(store, project_id, payload, insert_at, extra)

    @mcp.tool(structured_output=False)
    def demo_add_process_kpi_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        title: Annotated[str, Field(description="Slide title.")],
        steps: Annotated[str | None, Field(description='JSON list of up to 4 process steps: [{"title": "AI code generation", "text": "generates the REST API", "icon": "spark", "color": "primary", "highlight": true}].')] = None,
        stats: Annotated[str | None, Field(description=(
            'JSON list of up to 3 big-number tiles: [{"value": "1 week", "label": "per production-ready API", "color": "warning", '
            '"blocks": 5, "blocks_optional": 1, "block_label": "API", "count_up": false}].'
        ))] = None,
        footnote: Annotated[str | None, Field(description="Small pill under the tiles, e.g. 'APS CORE ESTIMATE'.")] = None,
        subtitle: Annotated[str | None, Field(description=_SUBTITLE)] = None,
        narration_lines: Annotated[str | None, Field(description=_LINES)] = None,
        narration_script: Annotated[str | None, Field(description=_SCRIPT)] = None,
        chapter: Annotated[str | None, Field(description=_CHAPTER)] = "auto",
        insert_at: Annotated[int | None, Field(description=_INSERT)] = None,
        extra: Annotated[str | None, Field(description=_EXTRA + " Also footnote_at.")] = None,
    ) -> str:
        """
        Add a process + KPI slide: a strip of steps joined by arrows with moving dots, then big gradient numbers.

        Steps appear on line 1 (0.75 s apart), stats on the last line, the footnote just after.

        Example:
            demo_add_process_kpi_scene(project_id="acme-3f9a1c", title="Built for speed",
                steps='[{"title": "Classic service", "icon": "server"}, {"title": "AI code generation", "icon": "spark", "highlight": true}, {"title": "Production API", "icon": "check"}]',
                stats='[{"value": "1 week", "label": "per API"}, {"value": "1 month", "label": "per agent", "blocks": 5, "block_label": "API"}]')
        """
        try:
            payload = {
                "type": "process_kpi", "title": title, "steps": json_list(steps, "steps"), "stats": json_list(stats, "stats"),
                "footnote": footnote, "subtitle": subtitle, "chapter": chapter,
                "narration_lines": json_list(narration_lines, "narration_lines"), "narration_script": narration_script,
            }
        except ValueError as exc:
            return fmt_err(str(exc), "pass steps and stats as JSON arrays")
        return add_scene(store, project_id, payload, insert_at, extra)

    @mcp.tool(structured_output=False)
    def demo_add_tiles_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        title: Annotated[str, Field(description="Slide title.")],
        tiles: Annotated[str, Field(description=(
            'JSON list of 2-6 tiles: [{"title": "Instant answers, 24×7", "text": "Accurate, in plain language", "icon": "bolt", "color": "accent", "at": null}]. '
            + _COLORS + " " + _ANCHOR
        ))],
        columns: Annotated[int | None, Field(description="Tiles per row, 1-3. Default: 2 for 2 or 4 tiles, else 3.")] = None,
        subtitle: Annotated[str | None, Field(description=_SUBTITLE)] = None,
        narration_lines: Annotated[str | None, Field(description=_LINES)] = None,
        narration_script: Annotated[str | None, Field(description=_SCRIPT)] = None,
        chapter: Annotated[str | None, Field(description=_CHAPTER)] = "auto",
        insert_at: Annotated[int | None, Field(description=_INSERT)] = None,
        extra: Annotated[str | None, Field(description=_EXTRA)] = None,
    ) -> str:
        """
        Add a value slide: a grid of icon tiles that light up one by one as each is narrated, the others dimmed.

        Without anchors the last len(tiles) narration lines light the tiles in order, so the first
        lines can introduce the slide ("Why does this matter?").

        Example:
            demo_add_tiles_scene(project_id="acme-3f9a1c", title="Why it matters",
                tiles='[{"title": "Instant answers", "icon": "bolt"}, {"title": "Fewer calls", "icon": "headset"}, {"title": "Right offers", "icon": "cart"}, {"title": "Low risk", "icon": "lock"}]',
                narration_lines='["Why does this matter?", "Instant answers.", "Fewer calls.", "The right offer.", "And low risk."]')
        """
        try:
            payload = {
                "type": "tiles", "title": title, "tiles": json_list(tiles, "tiles"), "columns": columns,
                "subtitle": subtitle, "chapter": chapter,
                "narration_lines": json_list(narration_lines, "narration_lines"), "narration_script": narration_script,
            }
        except ValueError as exc:
            return fmt_err(str(exc), "pass tiles as a JSON array")
        return add_scene(store, project_id, payload, insert_at, extra)

    @mcp.tool(structured_output=False)
    def demo_add_bullets_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        title: Annotated[str, Field(description="Slide title.")],
        items: Annotated[str, Field(description=(
            'JSON list of 1-8 points: [{"text": "Set up in minutes", "sub": "No code, no install", "icon": "bolt", "color": null, "at": null}]. '
            "sub, icon, colour, and anchor are optional. " + _COLORS + " " + _ANCHOR
        ))],
        style: Annotated[str, Field(description='"list" (icon or dot markers), "numbered" (01, 02, ...), or "cards" (a grid of cards).')] = "list",
        image_path: Annotated[str | None, Field(description="Optional picture beside the points (screenshot, product shot, photo). It is copied into the project.")] = None,
        image_side: Annotated[str, Field(description='"right" or "left" of the points.')] = "right",
        dim_previous: Annotated[bool, Field(description="Dim each point once the next one comes in, so the current point stands out.")] = False,
        subtitle: Annotated[str | None, Field(description=_SUBTITLE)] = None,
        narration_lines: Annotated[str | None, Field(description=_LINES)] = None,
        narration_script: Annotated[str | None, Field(description=_SCRIPT)] = None,
        chapter: Annotated[str | None, Field(description=_CHAPTER)] = "auto",
        insert_at: Annotated[int | None, Field(description=_INSERT)] = None,
        extra: Annotated[str | None, Field(description=_EXTRA)] = None,
    ) -> str:
        """
        Add a key-points slide: points come in one by one as they are narrated (agenda, features, takeaways, steps).

        Without anchors the last len(items) narration lines reveal the points in order; with fewer lines than
        points they are spread over the narration.

        Example:
            demo_add_bullets_scene(project_id="acme-3f9a1c", title="What you get", style="numbered",
                items='[{"text": "Set up in minutes"}, {"text": "Works with your stack"}, {"text": "Enterprise-grade security"}]',
                narration_lines='["Here is what you get.", "Set up in minutes.", "It works with your stack.", "And it is secure."]')
        """
        try:
            payload = {
                "type": "bullets", "title": title, "items": json_list(items, "items"), "style": style,
                "image_path": image_path, "image_side": image_side, "dim_previous": dim_previous,
                "subtitle": subtitle, "chapter": chapter,
                "narration_lines": json_list(narration_lines, "narration_lines"), "narration_script": narration_script,
            }
        except ValueError as exc:
            return fmt_err(str(exc), "pass items as a JSON array")
        return add_scene(store, project_id, payload, insert_at, extra)

    @mcp.tool(structured_output=False)
    def demo_add_compare_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        title: Annotated[str, Field(description="Slide title.")],
        columns: Annotated[str, Field(description=(
            'JSON list of 2-3 columns: [{"title": "Before", "subtitle": "Manual", "icon": "clock", "color": "muted"}, {"title": "After", "icon": "bolt", "color": "primary"}]. '
            + _COLORS
        ))],
        rows: Annotated[str, Field(description=(
            'JSON list of 1-7 rows: [{"label": "Setup time", "cells": ["2 weeks", "10 minutes"], "at": null}]. One cell per column; '
            '"yes", "no", and "partial" draw a check, cross, or half mark. ' + _ANCHOR
        ))],
        highlight: Annotated[int | None, Field(description="Index of the winning column; it glows once every row is in.")] = None,
        subtitle: Annotated[str | None, Field(description=_SUBTITLE)] = None,
        narration_lines: Annotated[str | None, Field(description=_LINES)] = None,
        narration_script: Annotated[str | None, Field(description=_SCRIPT)] = None,
        chapter: Annotated[str | None, Field(description=_CHAPTER)] = "auto",
        insert_at: Annotated[int | None, Field(description=_INSERT)] = None,
        extra: Annotated[str | None, Field(description=_EXTRA)] = None,
    ) -> str:
        """
        Add a comparison slide (before/after, us vs them, plan A/B/C): 2-3 columns, rows revealed as they are narrated.

        Example:
            demo_add_compare_scene(project_id="acme-3f9a1c", title="Before and after", highlight=1,
                columns='[{"title": "Before", "icon": "clock"}, {"title": "With Acme", "icon": "bolt"}]',
                rows='[{"label": "Setup", "cells": ["2 weeks", "10 minutes"]}, {"label": "Self-service", "cells": ["no", "yes"]}]',
                narration_lines='["Setup took two weeks; now it takes ten minutes.", "And customers can serve themselves."]')
        """
        try:
            payload = {
                "type": "compare", "title": title, "columns": json_list(columns, "columns"), "rows": json_list(rows, "rows"),
                "highlight": highlight, "subtitle": subtitle, "chapter": chapter,
                "narration_lines": json_list(narration_lines, "narration_lines"), "narration_script": narration_script,
            }
        except ValueError as exc:
            return fmt_err(str(exc), "pass columns and rows as JSON arrays")
        return add_scene(store, project_id, payload, insert_at, extra)

    @mcp.tool(structured_output=False)
    def demo_add_chart_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        title: Annotated[str, Field(description="Slide title.")],
        points: Annotated[str, Field(description=(
            'JSON list of 1-12 data points: [{"label": "Q1", "value": 120, "color": null, "at": null}]. '
            + _COLORS + " " + _ANCHOR
        ))],
        kind: Annotated[str, Field(description='"column" (vertical bars), "bar" (horizontal bars), "line", or "donut" (shares, at most 8 points).')] = "column",
        unit: Annotated[str, Field(description='Unit shown with each value, e.g. "%", "$", "ms", "k".')] = "",
        unit_position: Annotated[str, Field(description='"suffix" (120 ms) or "prefix" ($120).')] = "suffix",
        decimals: Annotated[int, Field(description="Decimal places, 0-2.")] = 0,
        highlight: Annotated[int | None, Field(description="Index of the point to emphasise; it glows and the others dim after the last point.")] = None,
        caption: Annotated[str | None, Field(description="Optional takeaway shown as a pill under the chart at the end.")] = None,
        max_value: Annotated[float | None, Field(description="Top of the scale (default: a round number above the largest value).")] = None,
        subtitle: Annotated[str | None, Field(description=_SUBTITLE)] = None,
        narration_lines: Annotated[str | None, Field(description=_LINES)] = None,
        narration_script: Annotated[str | None, Field(description=_SCRIPT)] = None,
        chapter: Annotated[str | None, Field(description=_CHAPTER)] = "auto",
        insert_at: Annotated[int | None, Field(description=_INSERT)] = None,
        extra: Annotated[str | None, Field(description=_EXTRA)] = None,
    ) -> str:
        """
        Add an animated chart: columns or bars grow, a line draws, or a donut fills, point by point with the narration.

        Values count up as they grow. Without anchors the points follow the last len(points) narration lines,
        or are spread over the narration when there are fewer lines.

        Example:
            demo_add_chart_scene(project_id="acme-3f9a1c", title="Resolution time", kind="column", unit="min",
                points='[{"label": "2023", "value": 42}, {"label": "2024", "value": 18}, {"label": "2025", "value": 6}]',
                highlight=2, caption="7x faster in two years")
        """
        try:
            payload = {
                "type": "chart", "title": title, "points": json_list(points, "points"), "kind": kind, "unit": unit,
                "unit_position": unit_position, "decimals": decimals, "highlight": highlight, "caption": caption,
                "max_value": max_value, "subtitle": subtitle, "chapter": chapter,
                "narration_lines": json_list(narration_lines, "narration_lines"), "narration_script": narration_script,
            }
        except ValueError as exc:
            return fmt_err(str(exc), "pass points as a JSON array")
        return add_scene(store, project_id, payload, insert_at, extra)

    @mcp.tool(structured_output=False)
    def demo_add_quote_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        title: Annotated[str, Field(description="Slide title, e.g. \"What customers say\".")],
        quote: Annotated[str, Field(description="The quote, up to 280 characters (without quotation marks).")],
        author: Annotated[str | None, Field(description="Who said it.")] = None,
        role: Annotated[str | None, Field(description="Role and company, e.g. \"CTO, Acme Corp\".")] = None,
        image_path: Annotated[str | None, Field(description="Optional avatar or logo, drawn in a circle. It is copied into the project.")] = None,
        emphasis: Annotated[str | None, Field(description='JSON list of up to 6 words or phrases from the quote to colour, e.g. ["cut costs by 40%"].')] = None,
        subtitle: Annotated[str | None, Field(description=_SUBTITLE)] = None,
        narration_lines: Annotated[str | None, Field(description=_LINES)] = None,
        narration_script: Annotated[str | None, Field(description=_SCRIPT)] = None,
        chapter: Annotated[str | None, Field(description=_CHAPTER)] = "auto",
        insert_at: Annotated[int | None, Field(description=_INSERT)] = None,
        extra: Annotated[str | None, Field(description=_EXTRA)] = None,
    ) -> str:
        """
        Add a quote or testimonial slide: the words light up in reading order with the narration, then the author appears.

        Example:
            demo_add_quote_scene(project_id="acme-3f9a1c", title="What customers say",
                quote="We cut our support costs by 40% in the first quarter.", author="Dana Lee", role="COO, Northwind",
                emphasis='["cut our support costs by 40%"]', narration_lines='["We cut our support costs by forty percent in the first quarter."]')
        """
        try:
            payload = {
                "type": "quote", "title": title, "quote": quote, "author": author, "role": role, "image_path": image_path,
                "emphasis": json_list(emphasis, "emphasis"), "subtitle": subtitle, "chapter": chapter,
                "narration_lines": json_list(narration_lines, "narration_lines"), "narration_script": narration_script,
            }
        except ValueError as exc:
            return fmt_err(str(exc), "pass emphasis as a JSON array of strings")
        return add_scene(store, project_id, payload, insert_at, extra)

    @mcp.tool(structured_output=False)
    def demo_add_code_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        title: Annotated[str, Field(description="Slide title.")],
        code: Annotated[str, Field(description="The code, at most 22 lines (split longer code over several scenes).")],
        language: Annotated[str, Field(description='Language for highlighting and the window tab, e.g. "python", "javascript", "java", "sql", "bash".')] = "",
        file_name: Annotated[str | None, Field(description='Name in the window tab, e.g. "app.py" (default: the language).')] = None,
        typing: Annotated[bool, Field(description="Type the code in character by character; false shows it at once.")] = True,
        typing_sec: Annotated[float | None, Field(description="How long the typing takes (default: about 0.02 s per character, at most 8 s).")] = None,
        steps: Annotated[str | None, Field(description=(
            'JSON list of up to 10 highlight steps: [{"lines": [3, 4], "note": "Authenticate once", "at": null}]. Lines are 1-based; '
            "the rest of the code dims while a step is active, and its note appears beside the code. " + _ANCHOR
        ))] = None,
        subtitle: Annotated[str | None, Field(description=_SUBTITLE)] = None,
        narration_lines: Annotated[str | None, Field(description=_LINES)] = None,
        narration_script: Annotated[str | None, Field(description=_SCRIPT)] = None,
        chapter: Annotated[str | None, Field(description=_CHAPTER)] = "auto",
        insert_at: Annotated[int | None, Field(description=_INSERT)] = None,
        extra: Annotated[str | None, Field(description=_EXTRA)] = None,
    ) -> str:
        """
        Add a code walkthrough slide: an editor window types the code in, then highlights lines step by step with notes.

        Without anchors each step follows one of the last len(steps) narration lines (never before the typing ends).

        Example:
            demo_add_code_scene(project_id="acme-3f9a1c", title="Three lines to integrate", language="python", file_name="app.py",
                code="from acme import Client\\n\\nclient = Client(api_key=KEY)\\nclient.send(order)",
                steps='[{"lines": [3], "note": "Authenticate once"}, {"lines": [4], "note": "Send the order"}]',
                narration_lines='["Integration takes three lines.", "Create a client with your key.", "Then send the order."]')
        """
        try:
            payload = {
                "type": "code", "title": title, "code": code, "language": language, "file_name": file_name,
                "typing": typing, "typing_sec": typing_sec, "steps": json_list(steps, "steps"),
                "subtitle": subtitle, "chapter": chapter,
                "narration_lines": json_list(narration_lines, "narration_lines"), "narration_script": narration_script,
            }
        except ValueError as exc:
            return fmt_err(str(exc), "pass steps as a JSON array")
        return add_scene(store, project_id, payload, insert_at, extra)

    @mcp.tool(structured_output=False)
    def demo_add_multi_clip_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        title: Annotated[str, Field(description="Scene title (not drawn).")],
        video_path: Annotated[str, Field(description="Default source video. It is copied into the project.")],
        segments: Annotated[str, Field(description=(
            'JSON list of 1-20 pieces: [{"start_sec": 12, "end_sec": 20, "crop": {"x": 0, "y": 0, "w": 1280, "h": 720}, "video_path": null, "fit": true}]. '
            "Each piece is cropped, retimed to its narration line (fit) and crossfaded, full frame. " + _ANCHOR
        ))],
        crossfade_sec: Annotated[float, Field(description="Crossfade between pieces, 0 to 1.5 s.")] = 0.35,
        narration_lines: Annotated[str | None, Field(description=_LINES)] = None,
        narration_script: Annotated[str | None, Field(description=_SCRIPT)] = None,
        duration_sec: Annotated[float | None, Field(description="Length when there is no narration (default: the total footage).")] = None,
        insert_at: Annotated[int | None, Field(description=_INSERT)] = None,
        extra: Annotated[str | None, Field(description=_EXTRA)] = None,
    ) -> str:
        """
        Add a full-frame montage of several clip pieces, each with its own crop and timing, joined by crossfades.

        Example:
            demo_add_multi_clip_scene(project_id="acme-3f9a1c", title="Highlights", video_path="C:/rec/demo.mp4",
                segments='[{"start_sec": 10, "end_sec": 16}, {"start_sec": 40, "end_sec": 48, "crop": {"x": 400, "y": 200, "w": 960, "h": 540}}]')
        """
        try:
            payload = {
                "type": "multi_clip", "title": title, "video_path": video_path, "segments": json_list(segments, "segments"),
                "crossfade_sec": crossfade_sec, "narration_lines": json_list(narration_lines, "narration_lines"),
                "narration_script": narration_script, "requested_duration_sec": duration_sec,
            }
        except ValueError as exc:
            return fmt_err(str(exc), "pass segments as a JSON array")
        return add_scene(store, project_id, payload, insert_at, extra)

    @mcp.tool(structured_output=False)
    def demo_add_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        scene: Annotated[str, Field(description=(
            'One scene as JSON with a "type": title, summary, flow, screenshot, video_clip, hero, demo_split, story, timeline, '
            "process_kpi, tiles, multi_clip, bullets, compare, chart, quote, or code, and that type's fields (the same names the "
            "demo_add_* tools and demo_export_storyboard use). demo_list_scene_types(scene_type=...) gives a ready example of each."
        ))],
        insert_at: Annotated[int | None, Field(description=_INSERT)] = None,
    ) -> str:
        """
        Add any scene type from one JSON object, for example a scene copied out of an exported storyboard.

        File paths (image_path, video_path, background_path, segment video_path) are copied into the project.

        Example:
            demo_add_scene(project_id="acme-3f9a1c", scene='{"type": "timeline", "title": "Roadmap", "milestones": [{"title": "Now"}, {"title": "Next"}]}', insert_at=2)
        """
        try:
            payload = parse_json_object(scene, "scene")
        except ValueError as exc:
            return fmt_err(str(exc), "pass one scene as a JSON object with a type field")
        if not payload.get("type"):
            return fmt_err("scene needs a type", "add \"type\": \"hero\" (or another scene type)")
        if payload["type"] == "flow" and "flow_spec" in payload:
            from demo_studio_mcp.flow_tools import validate_flow_payload

            _spec, errors, _warnings = validate_flow_payload(json.dumps(payload["flow_spec"]))
            if errors:
                return fmt_err("flow_spec is invalid: " + "; ".join(errors[:5]), "call demo_validate_flow_spec for details")
        return add_scene(store, project_id, payload, insert_at)

    @mcp.tool(structured_output=False)
    def demo_duplicate_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        scene_id: Annotated[str, Field(description="Scene to copy.")],
        insert_at: Annotated[int | None, Field(description="Position of the copy. Default: right after the original.")] = None,
        patch: Annotated[str | None, Field(description="Optional JSON object of fields to change on the copy (same rules as demo_update_scene).")] = None,
    ) -> str:
        """
        Copy a scene (its look, layout, and narration) under a new id, optionally changing fields on the copy.

        Rendered audio and clips are not shared: the copy renders on its own.

        Example:
            demo_duplicate_scene(project_id="acme-3f9a1c", scene_id="scn_ab12cd34", patch='{"title": "Sales Agent", "segments": [{"start_sec": 254, "end_sec": 270}]}')
        """
        try:
            project = store.load(project_id)
            index = next((pos for pos, item in enumerate(project.scenes) if item.scene_id == scene_id), None)
            if index is None:
                return fmt_err(f"scene not found: {scene_id}", "call demo_get_project to list scene ids")
            source = project.scenes[index]
            data = source.model_dump(mode="json", by_alias=True, exclude=PATCH_LOCKED - {"type"})
            copy = parse_scene({**data, "scene_id": store.new_scene_id()})
            copy.narration_source = "tts" if copy.narration_script else "none"
            if source.narration_source == "imported":
                copy.narration_source, copy.audio_path, copy.transcript_path = source.narration_source, source.audio_path, source.transcript_path
            changes = parse_json_object(patch, "patch") if patch else {}
            if changes:
                copy = apply_scene_patch(store, project, copy, changes)
            position = insert_scene(project, copy, index + 1 if insert_at is None else insert_at)
            store.save(project)
        except (ValueError, ValidationError) as exc:
            return fmt_err(str(exc), "fix the named field; nothing was saved")
        except Exception as exc:
            return fmt_err(str(exc), "check project_id and scene_id")
        lines, payload_out = _summary(copy, position)
        return fmt_ok("Scene duplicated", [f"from: {scene_id}", *lines], {"from": scene_id, **payload_out})

    # ============================================================
    # CATEGORY 10: Storyboards (2 tools)
    # ============================================================

    @mcp.tool(annotations=_READ, structured_output=False)
    def demo_export_storyboard(
        project_id: Annotated[str, Field(description=_PROJECT)],
        path: Annotated[str | None, Field(description="File to write (.json, .yaml, .yml). Default: storyboard.json in the project folder.")] = None,
        format: Annotated[str | None, Field(description="json or yaml. Default: from the file extension, else json.")] = None,
    ) -> str:
        """
        Write the storyboard (look and timing settings plus every scene) as an editable JSON or YAML file.

        Managed fields (ids, audio, timings, render state) are left out and file paths are absolute,
        so the file can be edited by hand or by an LLM and imported into any project.

        Example:
            demo_export_storyboard(project_id="acme-3f9a1c", path="C:/work/ceo-video.yaml")
        """
        try:
            project = store.load(project_id)
            target = Path(path).expanduser() if path else Path(project.folder) / "storyboard.json"
            fmt = (format or ("yaml" if target.suffix.lower() in (".yaml", ".yml") else "json")).lower()
            if fmt not in ("json", "yaml"):
                return fmt_err("format must be json or yaml", "pick one of those")
            text = dump_storyboard(export_storyboard(project), fmt)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        except Exception as exc:
            return fmt_err(str(exc), "check project_id and that the folder is writable")
        return fmt_ok("Storyboard exported", [f"path: {target}", f"format: {fmt}", f"scenes: {len(project.scenes)}"], {"path": str(target), "scenes": len(project.scenes)})

    @mcp.tool(annotations=_DESTROY, structured_output=False)
    def demo_import_storyboard(
        project_id: Annotated[str, Field(description=_PROJECT)],
        storyboard: Annotated[str, Field(description=(
            "Path to a .json/.yaml storyboard file, the storyboard text itself (an object with scenes, or just the scenes array), "
            "or recipe:<name> for a ready starter video (see demo_list_scene_types)."
        ))],
        mode: Annotated[str, Field(description="append adds the scenes at the end (or at insert_at); replace swaps the whole scene list and needs confirm=true.")] = "append",
        apply_settings: Annotated[bool, Field(description="Also apply the storyboard's settings (theme, voice, kicker, pronunciations, ...). Resolution and fps are never changed.")] = True,
        insert_at: Annotated[int | None, Field(description="With mode=append: position of the first imported scene.")] = None,
        confirm: Annotated[bool, Field(description="Must be true for mode=replace, which removes the current scenes from the storyboard.")] = False,
    ) -> str:
        """
        Build or extend a storyboard from a JSON or YAML file in one call.

        Every scene is validated before anything is saved, so a bad storyboard changes nothing.
        Media files are copied into the project.

        Example:
            demo_import_storyboard(project_id="acme-3f9a1c", storyboard="C:/work/ceo-video.yaml", mode="append")
        Example (starter video to edit with demo_update_scene):
            demo_import_storyboard(project_id="acme-3f9a1c", storyboard="recipe:product_demo")
        """
        if mode not in ("append", "replace"):
            return fmt_err("mode must be append or replace", "pick one of those")
        try:
            project = store.load(project_id)
            candidate = Path(storyboard.strip()).expanduser() if len(storyboard) < 1000 and "\n" not in storyboard else None
            if storyboard.strip().lower().startswith("recipe:"):
                name = storyboard.strip()[7:].strip().lower().replace("-", "_")
                if name not in RECIPES:
                    raise ValueError(f"unknown recipe {name!r}; use one of {', '.join(RECIPES)}")
                data = json.loads(json.dumps(recipe_storyboard(name)))
            elif candidate is not None and candidate.is_file():
                data = load_storyboard_text(candidate.read_text(encoding="utf-8"), candidate.suffix.lower())
            else:
                data = load_storyboard_text(storyboard)
            if mode == "replace" and not confirm:
                return fmt_ok(
                    "Confirmation required",
                    [f"would replace {len(project.scenes)} scene(s) with {len(data['scenes'])}", "pass confirm=true to replace them"],
                )
            settings = project.settings
            if apply_settings and isinstance(data.get("settings"), dict):
                incoming = {key: value for key, value in data["settings"].items() if key in STORYBOARD_SETTINGS}
                logo = incoming.get("logo")
                if isinstance(logo, dict) and logo.get("path") and (Path(logo["path"]).is_absolute() or not (Path(project.folder) / logo["path"]).is_file()):
                    incoming["logo"] = {**logo, "path": store.copy_asset(logo["path"], project)}
                settings = Settings.model_validate({**project.settings.model_dump(mode="json"), **incoming})
                if "theme" in incoming:
                    check_theme(settings.theme)
            scenes = []
            for index, item in enumerate(data["scenes"]):
                if not isinstance(item, dict) or not item.get("type"):
                    raise ValueError(f"scenes[{index}] needs a type")
                try:
                    scenes.append(build_scene(store, project, item))
                except (ValueError, ValidationError) as exc:
                    raise ValueError(f"scenes[{index}] ({item.get('type')} {item.get('title', '')!r}): {exc}") from exc
            project.settings = settings
            if mode == "replace":
                project.scenes = scenes
            else:
                position = len(project.scenes) if insert_at is None else max(0, min(insert_at, len(project.scenes)))
                project.scenes[position:position] = scenes
            store.save(project)
        except (ValueError, ValidationError) as exc:
            return fmt_err(str(exc), "fix the named scene or field; nothing was saved")
        except Exception as exc:
            return fmt_err(str(exc), "check project_id and the storyboard path")
        warnings = [f"{scene.scene_id}: unknown icon(s) {', '.join(unknown_icons(scene))}" for scene in scenes if unknown_icons(scene)]
        lines = [f"mode: {mode}", f"imported: {len(scenes)}", f"scenes now: {len(project.scenes)}"]
        lines += [f"{scene.scene_id}  {scene.type}  {scene.title}" for scene in scenes]
        lines += [f"warning: {item}" for item in warnings]
        return fmt_ok("Storyboard imported", lines, {"imported": [scene.scene_id for scene in scenes], "scenes": len(project.scenes), "warnings": warnings})

    @mcp.tool(annotations=_READ, structured_output=False)
    def demo_list_scene_types(
        scene_type: Annotated[str | None, Field(description="One scene type (e.g. chart) for its fields and a ready example scene.")] = None,
        recipe: Annotated[str | None, Field(description="One recipe (e.g. product_demo) for its scene outline and importable storyboard.")] = None,
    ) -> str:
        """
        What kinds of scenes and videos Demo Studio can make, so you can plan any video.

        With no arguments: every scene type (what it is for and the tool that adds it) and every recipe.
        scene_type gives that type's fields and an example scene for demo_add_scene or a storyboard.
        recipe gives a complete starter storyboard; import it with
        demo_import_storyboard(storyboard="recipe:<name>") and edit the scenes with demo_update_scene.

        Examples:
            demo_list_scene_types()
            demo_list_scene_types(scene_type="compare")
            demo_list_scene_types(recipe="exec_update")
        """
        if scene_type:
            key = scene_type.strip().lower()
            if key not in SCENE_TYPES:
                return fmt_err(f"unknown scene type {scene_type!r}", f"use one of {', '.join(SCENE_TYPES)}")
            info = SCENE_TYPES[key]
            lines = [
                f"type: {key}", f"use for: {info['use']}", f"add with: {info['tool']} (or demo_add_scene with the example)",
                f"fields (* required): {', '.join(scene_fields(key))}", f"common fields: {COMMON}",
            ]
            if key in SLIDE_TYPES:
                lines.append(f"slide fields: {SLIDE_COMMON}")
            lines += [f"tips: {info['tips']}", f"timing: {ANCHORS}"]
            return fmt_ok(f"Scene type {key}", lines, {"type": key, "tool": info["tool"], "fields": scene_fields(key), "example": info["example"]})
        if recipe:
            key = recipe.strip().lower().replace("-", "_")
            if key not in RECIPES:
                return fmt_err(f"unknown recipe {recipe!r}", f"use one of {', '.join(RECIPES)}")
            info = RECIPES[key]
            lines = [f"recipe: {key} ({info['title']}, {info['length']})", f"use for: {info['use']}", f"settings: {json.dumps(info['settings'])}"]
            lines += [f"{index}. {scene['type']}: {scene['title']}" for index, scene in enumerate(info["scenes"])]
            lines += [
                f"media: {info['media']}",
                f'import: demo_import_storyboard(project_id=..., storyboard="recipe:{key}"), then rewrite titles and narration with demo_update_scene',
            ]
            return fmt_ok(f"Recipe {key}", lines, recipe_storyboard(key))
        lines = []
        for group in GROUPS:
            lines.append(f"{group}:")
            lines += [f"  {name}: {info['use']} ({info['tool']})" for name, info in SCENE_TYPES.items() if info["group"] == group]
        lines.append("Recipes (demo_import_storyboard(storyboard=\"recipe:<name>\")):")
        lines += [f"  {name}: {info['title']}, {info['length']}. {info['use']}" for name, info in RECIPES.items()]
        lines.append("Every scene also takes: transition_in, corner_logo, theme_override, voice settings (demo_list_scene_types(scene_type=...) for details).")
        return fmt_ok(
            "Scene types and recipes", lines,
            {
                "scene_types": [{"type": name, "group": info["group"], "tool": info["tool"], "use": info["use"]} for name, info in SCENE_TYPES.items()],
                "recipes": [{"name": name, "title": info["title"], "length": info["length"], "use": info["use"]} for name, info in RECIPES.items()],
            },
        )

    from demo_studio_mcp import slide_tools as _self

    _self.demo_list_scene_types = demo_list_scene_types
    _self.demo_add_hero_scene = demo_add_hero_scene
    _self.demo_add_demo_split_scene = demo_add_demo_split_scene
    _self.demo_add_story_scene = demo_add_story_scene
    _self.demo_add_timeline_scene = demo_add_timeline_scene
    _self.demo_add_process_kpi_scene = demo_add_process_kpi_scene
    _self.demo_add_tiles_scene = demo_add_tiles_scene
    _self.demo_add_bullets_scene = demo_add_bullets_scene
    _self.demo_add_compare_scene = demo_add_compare_scene
    _self.demo_add_chart_scene = demo_add_chart_scene
    _self.demo_add_quote_scene = demo_add_quote_scene
    _self.demo_add_code_scene = demo_add_code_scene
    _self.demo_add_multi_clip_scene = demo_add_multi_clip_scene
    _self.demo_add_scene = demo_add_scene
    _self.demo_duplicate_scene = demo_duplicate_scene
    _self.demo_export_storyboard = demo_export_storyboard
    _self.demo_import_storyboard = demo_import_storyboard
