"""
Title, screenshot, and storyboard editing tools.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Adding a scene always creates a new id. Deletes and reorders update project.json.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any

from mcp_types import ToolAnnotations
from pydantic import Field, ValidationError

from demo_studio_mcp.ffmpeg_composer import VIDEO_EXTS
from demo_studio_mcp.models import Callout, KenBurns, PixelRect, ScreenshotScene, SummaryScene, TitleScene, parse_scene
from demo_studio_mcp.project_store import ProjectStore, fmt_err, fmt_ok, insert_scene
from demo_studio_mcp.theme_tools import parse_json_object
from demo_studio_mcp.themes import resolve_theme

_PROJECT = "Project id returned by demo_create_project or demo_list_projects."
_READ = ToolAnnotations(read_only_hint=True)
_DESTROY = ToolAnnotations(destructive_hint=True)
_BADGE_CASE = "auto keeps deliberate mixed case such as cloudOS and uppercases the rest; upper; or as_typed."
_BACKGROUND = "Optional image (PNG, JPG, WebP) or video (MP4, MOV, WebM, MKV) behind the scene. It is copied into the project."
_DIM = "How strongly the theme background colour covers the background media, 0 to 0.95."
_THEME_OVERRIDE = (
    "Optional theme for this scene only (any name from demo_list_themes or a generated gen-/mood- name). "
    "It is used as designed, without the project's brand overrides."
)
_BACKDROP = 'Optional JSON override of the theme backdrop for this scene, e.g. {"style": "particles", "animated": true}.'
_INSERT = "Storyboard position: 0 = first scene. Omit to append at the end."

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
PATCH_LOCKED = {
    "scene_id", "type", "status", "content_hash", "clip_path", "word_timings", "duration_sec",
    "error", "narration_source", "audio_path", "transcript_path", "recording_path",
    "line_starts", "line_durations",
}
ASSET_FIELDS = {"image_path", "video_path", "background_path", "logo_path"}
VOICE_FIELDS = ("narration_script", "narration_lines", "voice", "voice_rate", "voice_pitch", "voice_volume", "lead_sec", "gap_sec", "tail_sec")


def copy_segment_assets(store: ProjectStore, project, segments: Any) -> Any:
    """Copy segment video_path files into the project (paths already inside it are kept)."""
    if not isinstance(segments, list):
        return segments
    folder = store.folder_of(project)
    copied = []
    for item in segments:
        if isinstance(item, dict) and item.get("video_path"):
            path = Path(item["video_path"])
            if path.is_absolute() or not (folder / path).is_file():
                item = {**item, "video_path": store.copy_asset(str(path), project)}
        copied.append(item)
    return copied


def background_asset(store: ProjectStore, project, path: str | None) -> str | None:
    """Copy a background image or video into the project and return its relative path."""
    if not path:
        return None
    suffix = Path(path).suffix.lower()
    if suffix not in IMAGE_EXTS | VIDEO_EXTS:
        raise ValueError(f"unsupported background type {suffix or '(none)'}; use an image or MP4/MOV/WebM/MKV video")
    return store.copy_asset(path, project)


def check_theme(name: str | None) -> str | None:
    """Return the theme name if it resolves; raise ValueError with suggestions otherwise."""
    if not name:
        return None
    resolve_theme(name)
    return name


def _deep_merge(base: dict, patch: dict) -> dict:
    merged = dict(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def apply_scene_patch(store: ProjectStore, project, scene, patch: dict[str, Any]):
    """Return a new, validated scene with patch deep-merged in. Lists are replaced, null clears a field."""
    if not isinstance(patch, dict):
        raise ValueError("patch must be a JSON object")
    locked = sorted(set(patch) & PATCH_LOCKED)
    if locked:
        raise ValueError(f"these fields are managed by Demo Studio and cannot be patched: {', '.join(locked)}")
    unknown = sorted(set(patch) - set(type(scene).model_fields))
    if unknown:
        allowed = sorted(set(type(scene).model_fields) - PATCH_LOCKED)
        raise ValueError(f"unknown field(s) for a {scene.type} scene: {', '.join(unknown)}. Allowed: {', '.join(allowed)}")
    patch = dict(patch)
    for key in ASSET_FIELDS & set(patch):
        if not patch[key]:
            continue
        patch[key] = background_asset(store, project, patch[key]) if key == "background_path" else store.copy_asset(patch[key], project)
    if "narration_script" in patch:
        patch["narration_script"] = (patch["narration_script"] or "").strip() or None
        if "narration_lines" not in patch:
            patch["narration_lines"] = None
    if "segments" in patch:
        patch["segments"] = copy_segment_assets(store, project, patch["segments"])
    if patch.get("theme_override"):
        check_theme(patch["theme_override"])
    merged = _deep_merge(scene.model_dump(mode="json", by_alias=True), patch)
    if "flow_spec" in patch:
        from demo_studio_mcp.flow_tools import validate_flow_payload

        _spec, errors, _warnings = validate_flow_payload(json.dumps(merged["flow_spec"]))
        if errors:
            raise ValueError("flow_spec is invalid: " + "; ".join(errors[:5]))
    updated = parse_scene(merged)
    if any(getattr(updated, name) != getattr(scene, name) for name in VOICE_FIELDS):
        if updated.narration_source != "imported":
            updated.narration_source = "tts" if updated.narration_script else "none"
        updated.audio_path = None if updated.narration_source != "imported" else updated.audio_path
        updated.word_timings = []
        updated.line_starts, updated.line_durations = [], []
    updated.status = "pending"
    updated.error = None
    return updated


def register_scene_tools(mcp, store: ProjectStore) -> None:
    """Register title, screenshot, reorder, and delete tools."""

    # ============================================================
    # CATEGORY 3: Title & Screenshot Scenes (2 tools)
    # ============================================================

    @mcp.tool(structured_output=False)
    def demo_add_title_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        title: Annotated[str, Field(description="Card headline.")],
        subtitle: Annotated[str | None, Field(description="Optional second line.")] = None,
        narration_script: Annotated[str | None, Field(description="Spoken script. One idea per sentence.")] = None,
        badge_text: Annotated[str | None, Field(description="Small label above the title.")] = None,
        style: Annotated[str, Field(description="intro, section, or outro.")] = "intro",
        duration_sec: Annotated[float | None, Field(description="Used only when there is no narration.")] = None,
        badge_case: Annotated[str, Field(description=_BADGE_CASE)] = "auto",
        background_path: Annotated[str | None, Field(description=_BACKGROUND)] = None,
        background_dim: Annotated[float, Field(description=_DIM)] = 0.55,
        layout: Annotated[str | None, Field(description="center, left, or split. Default comes from the theme.")] = None,
        theme_override: Annotated[str | None, Field(description=_THEME_OVERRIDE)] = None,
        backdrop: Annotated[str | None, Field(description=_BACKDROP)] = None,
        insert_at: Annotated[int | None, Field(description=_INSERT)] = None,
    ) -> str:
        """
        Append a title, section, or outro card.

        The scene is pending until a render. Narration is synthesized at render time.
        A background image or video can sit behind the card, dimmed toward the theme colour.

        Example:
            demo_add_title_scene(project_id="acme-api-3f9a1c", title="Order Service Walkthrough", style="intro")
        """
        if style not in ("intro", "section", "outro"):
            return fmt_err("style must be intro, section, or outro", "pick one of those three styles")
        try:
            project = store.load(project_id)
            scene = TitleScene(
                scene_id=store.new_scene_id(),
                title=title,
                subtitle=subtitle,
                badge_text=badge_text,
                badge_case=badge_case,  # type: ignore[arg-type]
                style=style,  # type: ignore[arg-type]
                narration_script=narration_script,
                narration_source="tts" if narration_script else "none",
                requested_duration_sec=duration_sec,
                background_path=background_asset(store, project, background_path),
                background_dim=background_dim,
                layout=layout,  # type: ignore[arg-type]
                theme_override=check_theme(theme_override),
                backdrop=parse_json_object(backdrop, "backdrop") or None,
            )
            position = insert_scene(project, scene, insert_at)
            store.save(project)
        except Exception as exc:
            return fmt_err(str(exc), "check project_id, badge_case, layout, theme_override, backdrop, and background_path")
        return fmt_ok(
            "Title scene added",
            [f"scene_id: {scene.scene_id}", f"style: {style}", f"position: {position}"],
            {"scene_id": scene.scene_id, "position": position},
        )

    @mcp.tool(structured_output=False)
    def demo_add_screenshot_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        image_path: Annotated[str, Field(description="Existing image file. It is copied into the project.")],
        narration_script: Annotated[str | None, Field(description="Optional spoken script.")] = None,
        zoom_target: Annotated[str | None, Field(description="JSON {x,y,w,h} in source pixels.")] = None,
        highlights: Annotated[str | None, Field(description="JSON list of {x,y,w,h,label?,color?}.")] = None,
        callouts: Annotated[str | None, Field(description="JSON list of {x,y,text}.")] = None,
        window_frame: Annotated[str, Field(description="macos, browser, or none.")] = "none",
        ken_burns: Annotated[str | None, Field(description="auto, or JSON {start_scale,end_scale}.")] = "auto",
        insert_at: Annotated[int | None, Field(description=_INSERT)] = None,
    ) -> str:
        """
        Append an annotated screenshot scene.

        The image is copied into the project assets folder.

        Example:
            demo_add_screenshot_scene(project_id="acme-api-3f9a1c", image_path="dashboard.png", window_frame="browser")
        """
        if window_frame not in ("macos", "browser", "none"):
            return fmt_err("window_frame must be macos, browser, or none", "pick one of those frames")
        try:
            project = store.load(project_id)
            relative = store.copy_asset(image_path, project)
            scene = ScreenshotScene(
                scene_id=store.new_scene_id(),
                title=PathName(image_path),
                image_path=relative,
                narration_script=narration_script,
                narration_source="tts" if narration_script else "none",
                window_frame=window_frame,  # type: ignore[arg-type]
                zoom_target=_rect(zoom_target),
                highlights=_rects(highlights),
                callouts=_callouts(callouts),
                ken_burns=_burns(ken_burns),
            )
            position = insert_scene(project, scene, insert_at)
            store.save(project)
        except Exception as exc:
            return fmt_err(str(exc), "check image_path and the JSON fields")
        return fmt_ok(
            "Screenshot scene added",
            [f"scene_id: {scene.scene_id}", f"image: {relative}", f"position: {position}"],
            {"scene_id": scene.scene_id, "image_path": relative, "position": position},
        )

    @mcp.tool(structured_output=False)
    def demo_add_summary_slide(
        project_id: Annotated[str, Field(description=_PROJECT)],
        title: Annotated[str, Field(description="Slide headline.")],
        bullets: Annotated[str, Field(description="JSON array of 1 to 8 bullet strings (or newline-separated lines).")],
        subtitle: Annotated[str | None, Field(description="Optional subtitle below headline.")] = None,
        badge_text: Annotated[str | None, Field(description="Small label above headline.")] = None,
        layout: Annotated[str, Field(description="list or cards.")] = "list",
        narration_script: Annotated[str | None, Field(description="Optional spoken script.")] = None,
        duration_sec: Annotated[float | None, Field(description="Used only when there is no narration.")] = None,
        badge_case: Annotated[str, Field(description=_BADGE_CASE)] = "auto",
        background_path: Annotated[str | None, Field(description=_BACKGROUND)] = None,
        background_dim: Annotated[float, Field(description=_DIM)] = 0.55,
        theme_override: Annotated[str | None, Field(description=_THEME_OVERRIDE)] = None,
        backdrop: Annotated[str | None, Field(description=_BACKDROP)] = None,
        insert_at: Annotated[int | None, Field(description=_INSERT)] = None,
    ) -> str:
        """
        Append a structured summary/bullet slide for both video renders and PowerPoint decks.

        Example:
            demo_add_summary_slide(project_id="acme-api-3f9a1c", title="Key Takeaways", bullets='["Zero downtime","Sub-50ms p99"]')
        """
        if layout not in ("list", "cards"):
            return fmt_err("layout must be list or cards", "pick one of those two layouts")
        try:
            items = _parse_bullets(bullets)
            project = store.load(project_id)
            scene = SummaryScene(
                scene_id=store.new_scene_id(),
                title=title,
                subtitle=subtitle,
                badge_text=badge_text,
                badge_case=badge_case,  # type: ignore[arg-type]
                bullets=items,
                layout=layout,  # type: ignore[arg-type]
                narration_script=narration_script,
                narration_source="tts" if narration_script else "none",
                requested_duration_sec=duration_sec,
                background_path=background_asset(store, project, background_path),
                background_dim=background_dim,
                theme_override=check_theme(theme_override),
                backdrop=parse_json_object(backdrop, "backdrop") or None,
            )
            position = insert_scene(project, scene, insert_at)
            store.save(project)
        except Exception as exc:
            return fmt_err(str(exc), "pass bullets as a JSON array of 1 to 8 strings and check badge_case and background_path")
        return fmt_ok(
            "Summary slide added",
            [f"scene_id: {scene.scene_id}", f"bullets: {len(items)}", f"layout: {layout}", f"position: {position}"],
            {"scene_id": scene.scene_id, "bullets": len(items), "position": position},
        )

    @mcp.tool(structured_output=False)
    def demo_update_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        scene_id: Annotated[str, Field(description="Scene id to edit.")],
        title: Annotated[str | None, Field(description="Optional new title.")] = None,
        subtitle: Annotated[str | None, Field(description="Optional new subtitle (title/summary scenes).")] = None,
        narration_script: Annotated[str | None, Field(description="Optional updated narration script.")] = None,
        duration_sec: Annotated[float | None, Field(description="Optional requested duration (used when un-narrated).")] = None,
        patch: Annotated[
            str | None,
            Field(description="JSON object of scene fields to change, deep-merged (lists replace, null clears)."),
        ] = None,
    ) -> str:
        """
        Edit any field of an existing scene without re-creating it.

        title, subtitle, narration_script, and duration_sec are shortcuts. patch
        changes anything else: nested objects merge, lists are replaced, and null
        clears an optional field. File fields (image_path, video_path,
        background_path) are copied into the project. The result is validated
        before saving, so a bad patch changes nothing. Changing the narration
        clears its cached audio so the next render re-times the scene.

        Examples:
            demo_update_scene(project_id="acme-api-3f9a1c", scene_id="scn_flow", patch='{"flow_spec": {"camera_mode": "static"}}')
            demo_update_scene(project_id="acme-api-3f9a1c", scene_id="scn_title", patch='{"badge_text": "cloudOS", "background_path": "C:/media/loop.mp4"}')
            demo_update_scene(project_id="acme-api-3f9a1c", scene_id="scn_title", patch='{"theme_override": "royal", "layout": "split", "backdrop": {"style": "bokeh", "animated": true}}')
            demo_update_scene(project_id="acme-api-3f9a1c", scene_id="scn_flow", patch='{"flow_spec": {"layout": "radial", "style": {"edge": {"curve": "elbow", "arrow": true}}}}')
            demo_update_scene(project_id="acme-api-3f9a1c", scene_id="scn_clip", patch='{"speed_mode": "fit", "zoom_regions": [{"start_sec": 2, "end_sec": 6, "x": 0, "y": 0, "w": 960, "h": 540}]}')
        """
        try:
            changes = json.loads(patch) if patch else {}
        except json.JSONDecodeError as exc:
            return fmt_err(f"patch is not valid JSON ({exc})", "pass a JSON object such as {\"title\": \"New title\"}")
        if not isinstance(changes, dict):
            return fmt_err("patch must be a JSON object", "wrap the fields in {...}")
        try:
            project = store.load(project_id)
            index = next((pos for pos, item in enumerate(project.scenes) if item.scene_id == scene_id), None)
            if index is None:
                return fmt_err(f"scene not found: {scene_id}", "call demo_get_project to list scene ids")
            scene = project.scenes[index]
            fields = type(scene).model_fields
            if title is not None:
                changes["title"] = title
            if subtitle is not None and "subtitle" in fields:
                changes["subtitle"] = subtitle
            if narration_script is not None:
                changes["narration_script"] = narration_script
            if duration_sec is not None and "requested_duration_sec" in fields:
                changes["requested_duration_sec"] = duration_sec
            if not changes:
                return fmt_err("nothing to change", "pass title, subtitle, narration_script, duration_sec, or patch")
            updated = apply_scene_patch(store, project, scene, changes)
            project.scenes[index] = updated
            store.save(project)
        except (ValueError, ValidationError) as exc:
            return fmt_err(str(exc), "fix the named field; nothing was saved")
        except Exception as exc:
            return fmt_err(str(exc), "check project_id and scene_id")
        return fmt_ok(
            "Scene updated",
            [f"scene_id: {scene_id}", f"title: {updated.title}", f"changed: {', '.join(sorted(changes))}"],
            {"scene_id": scene_id, "changed": sorted(changes)},
        )

    # ============================================================
    # CATEGORY 6: Storyboard Editing (2 tools)
    # ============================================================

    @mcp.tool(structured_output=False)
    def demo_reorder_scenes(
        project_id: Annotated[str, Field(description=_PROJECT)],
        ordered_scene_ids: Annotated[str, Field(description="JSON array of every scene id, in the new order.")],
    ) -> str:
        """
        Reorder scenes. The list must contain every scene id exactly once.

        Example:
            demo_reorder_scenes(project_id="acme-api-3f9a1c", ordered_scene_ids='["scn_b","scn_a"]')
        """
        try:
            project = store.load(project_id)
            ids = json.loads(ordered_scene_ids)
            if not isinstance(ids, list) or len(ids) != len(project.scenes):
                return fmt_err("ordered_scene_ids must list every scene once", "pass a JSON array of the current scene ids")
            current = [scene.scene_id for scene in project.scenes]
            if sorted(ids) != sorted(current) or len(set(ids)) != len(ids):
                return fmt_err("ordered_scene_ids does not match the storyboard", "include each scene id exactly once")
            by_id = {scene.scene_id: scene for scene in project.scenes}
            project.scenes = [by_id[scene_id] for scene_id in ids]
            store.save(project)
        except Exception as exc:
            return fmt_err(str(exc), "pass ordered_scene_ids as a JSON array")
        return fmt_ok("Scenes reordered", [f"order: {', '.join(ids)}"])

    @mcp.tool(annotations=_DESTROY, structured_output=False)
    def demo_delete_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        scene_id: Annotated[str, Field(description="Scene id to delete.")],
        confirm: Annotated[bool, Field(description="Must be true to delete the scene.")] = False,
    ) -> str:
        """
        Delete one scene. Without confirm=true this only describes it.

        Example:
            demo_delete_scene(project_id="acme-api-3f9a1c", scene_id="scn_abcd1234", confirm=true)
        """
        try:
            project = store.load(project_id)
            match = next((scene for scene in project.scenes if scene.scene_id == scene_id), None)
            if match is None:
                return fmt_err(f"scene not found: {scene_id}", "call demo_get_project to list scene ids")
            if not confirm:
                return fmt_ok(
                    "Confirmation required",
                    [f"would delete {scene_id}", f"type: {match.type}", f"title: {match.title}", "pass confirm=true to delete it"],
                )
            project.scenes = [scene for scene in project.scenes if scene.scene_id != scene_id]
            store.save(project)
            folder = store.folder_of(project)
            scene_dir = folder / "scenes" / scene_id
            if scene_dir.is_dir():
                import shutil
                shutil.rmtree(scene_dir, ignore_errors=True)
            for clip in (folder / "renders").glob(f"{scene_id}-*.mp4"):
                clip.unlink(missing_ok=True)
        except Exception as exc:
            return fmt_err(str(exc), "the scene was not deleted")
        return fmt_ok("Scene deleted", [f"scene_id: {scene_id}"])

    from demo_studio_mcp import scene_tools as _self
    _self.demo_add_title_scene = demo_add_title_scene
    _self.demo_add_screenshot_scene = demo_add_screenshot_scene
    _self.demo_add_summary_slide = demo_add_summary_slide
    _self.demo_update_scene = demo_update_scene
    _self.demo_reorder_scenes = demo_reorder_scenes
    _self.demo_delete_scene = demo_delete_scene


def _parse_bullets(raw: str) -> list[str]:
    stripped = (raw or "").strip()
    if not stripped:
        raise ValueError("bullets must not be empty")
    if stripped.startswith("["):
        data = json.loads(stripped)
        if not isinstance(data, list):
            raise ValueError("bullets JSON must be a list of strings")
        items = [str(item).strip() for item in data if str(item).strip()]
    else:
        items = [line.lstrip("-*• ").strip() for line in stripped.splitlines() if line.strip()]
    if not items or len(items) > 8:
        raise ValueError("bullets must contain between 1 and 8 non-empty items")
    return items


def PathName(path: str) -> str:
    from pathlib import Path
    return Path(path).stem or "Screenshot"


def _loads(raw: str | None, label: str):
    if raw is None or raw == "":
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{label} is not valid JSON") from exc


def _rect(raw: str | None) -> PixelRect | None:
    data = _loads(raw, "zoom_target")
    if data is None:
        return None
    return PixelRect.model_validate(data)


def _rects(raw: str | None) -> list[PixelRect]:
    data = _loads(raw, "highlights") or []
    if not isinstance(data, list):
        raise ValueError("highlights must be a JSON list")
    return [PixelRect.model_validate(item) for item in data]


def _callouts(raw: str | None) -> list[Callout]:
    data = _loads(raw, "callouts") or []
    if not isinstance(data, list):
        raise ValueError("callouts must be a JSON list")
    return [Callout.model_validate(item) for item in data]


def _burns(raw: str | None) -> KenBurns:
    if raw is None or raw == "" or raw == "auto":
        return KenBurns()
    data = _loads(raw, "ken_burns")
    if isinstance(data, dict):
        return KenBurns(mode="manual", start_scale=float(data.get("start_scale", 1)), end_scale=float(data.get("end_scale", 1.12)))
    raise ValueError("ken_burns must be auto or a JSON object")
