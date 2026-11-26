"""
Title, screenshot, and storyboard editing tools.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Adding a scene always creates a new id. Deletes and reorders update project.json.
"""

from __future__ import annotations

import json
from typing import Annotated

from mcp_types import ToolAnnotations
from pydantic import Field, ValidationError

from demo_studio_mcp.models import Callout, KenBurns, PixelRect, ScreenshotScene, SummaryScene, TitleScene
from demo_studio_mcp.project_store import ProjectStore, fmt_err, fmt_ok

_PROJECT = "Project id returned by demo_create_project or demo_list_projects."
_READ = ToolAnnotations(read_only_hint=True)
_DESTROY = ToolAnnotations(destructive_hint=True)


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
    ) -> str:
        """
        Append a title, section, or outro card.

        The scene is pending until a render. Narration is synthesized at render time.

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
                style=style,  # type: ignore[arg-type]
                narration_script=narration_script,
                narration_source="tts" if narration_script else "none",
                requested_duration_sec=duration_sec,
            )
            project.scenes.append(scene)
            store.save(project)
        except Exception as exc:
            return fmt_err(str(exc), "check project_id and try again")
        return fmt_ok("Title scene added", [f"scene_id: {scene.scene_id}", f"style: {style}"], {"scene_id": scene.scene_id})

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
            project.scenes.append(scene)
            store.save(project)
        except Exception as exc:
            return fmt_err(str(exc), "check image_path and the JSON fields")
        return fmt_ok(
            "Screenshot scene added",
            [f"scene_id: {scene.scene_id}", f"image: {relative}"],
            {"scene_id": scene.scene_id, "image_path": relative},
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
                bullets=items,
                layout=layout,  # type: ignore[arg-type]
                narration_script=narration_script,
                narration_source="tts" if narration_script else "none",
                requested_duration_sec=duration_sec,
            )
            project.scenes.append(scene)
            store.save(project)
        except Exception as exc:
            return fmt_err(str(exc), "pass bullets as a JSON array of 1 to 8 strings")
        return fmt_ok(
            "Summary slide added",
            [f"scene_id: {scene.scene_id}", f"bullets: {len(items)}", f"layout: {layout}"],
            {"scene_id": scene.scene_id, "bullets": len(items)},
        )

    @mcp.tool(structured_output=False)
    def demo_update_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        scene_id: Annotated[str, Field(description="Scene id to edit.")],
        title: Annotated[str | None, Field(description="Optional new title.")] = None,
        subtitle: Annotated[str | None, Field(description="Optional new subtitle (title/summary scenes).")] = None,
        narration_script: Annotated[str | None, Field(description="Optional updated narration script.")] = None,
        duration_sec: Annotated[float | None, Field(description="Optional requested duration (used when un-narrated).")] = None,
    ) -> str:
        """
        Update title, subtitle, narration script, or duration on an existing scene.

        Resets cached narration timings if narration_script changes so the next
        render re-synthesizes and re-times the scene cleanly.
        """
        try:
            project = store.load(project_id)
            scene = next((item for item in project.scenes if item.scene_id == scene_id), None)
            if scene is None:
                return fmt_err(f"scene not found: {scene_id}", "call demo_get_project to list scene ids")
            if title is not None:
                scene.title = title
            if subtitle is not None and hasattr(scene, "subtitle"):
                scene.subtitle = subtitle
            if narration_script is not None and narration_script != scene.narration_script:
                scene.narration_script = narration_script or None
                scene.narration_source = "tts" if scene.narration_script else "none"
                scene.audio_path = None
                scene.word_timings = []
            if duration_sec is not None and hasattr(scene, "requested_duration_sec"):
                scene.requested_duration_sec = duration_sec
            scene.status = "pending"
            store.save(project)
        except Exception as exc:
            return fmt_err(str(exc), "check project_id and scene_id")
        return fmt_ok("Scene updated", [f"scene_id: {scene_id}", f"title: {scene.title}"], {"scene_id": scene_id})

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
