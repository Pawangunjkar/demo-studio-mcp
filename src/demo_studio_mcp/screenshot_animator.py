"""
Annotated screenshot scenes for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Ken Burns, window chrome, spotlight holes, and callouts are drawn in HTML
and captured with the shared frame pipeline.
"""

from __future__ import annotations

from pathlib import Path

from markupsafe import Markup
from PIL import Image

from demo_studio_mcp.flow_renderer import ENV, _write_html, theme_vars
from demo_studio_mcp.models import Project, ScreenshotScene


def render_screenshot_html(project: Project, scene: ScreenshotScene, duration: float, folder: Path) -> Path:
    settings = project.settings
    image = Path(project.folder) / scene.image_path
    with Image.open(image) as handle:
        source_w, source_h = handle.size
    frame_w, frame_h = settings.resolution
    scale = min(2.0, frame_w / source_w, frame_h / source_h)
    display_w = max(1, int(source_w * scale))
    display_h = max(1, int(source_h * scale))
    header = 36 if scene.window_frame == "macos" else 42 if scene.window_frame == "browser" else 0
    shot_w, shot_h = display_w, display_h + header
    image_scale = display_w / source_w
    start_scale, end_scale, pan_x0, pan_y0, pan_x1, pan_y1 = _ken_burns(
        scene, frame_w, frame_h, header, shot_w, shot_h, image_scale
    )
    pulse = None
    if scene.zoom_target is not None:
        pulse = (
            scene.zoom_target.x * scale + scene.zoom_target.w * scale / 2 - 14,
            scene.zoom_target.y * scale + scene.zoom_target.h * scale / 2 - 14,
        )
    highlights = [
        {
            "x": item.x * scale,
            "y": item.y * scale,
            "w": item.w * scale,
            "h": item.h * scale,
        }
        for item in scene.highlights
    ]
    looks = theme_vars(project, scene)
    for key in ("flow_style", "title_layout", "heading_font", "corner_radius"):
        looks.pop(key)
    callouts = [{"x": item.x * scale, "y": item.y * scale, "text": item.text} for item in scene.callouts]
    html = ENV.get_template("screenshot_annotated.html.j2").render(
        width=frame_w,
        height=frame_h,
        image_uri=Markup(image.resolve().as_uri()),
        display_w=display_w,
        display_h=display_h,
        frame=scene.window_frame,
        highlights=highlights,
        callouts=callouts,
        pulse=pulse,
        duration=duration,
        start_scale=start_scale,
        end_scale=end_scale,
        pan_x0=pan_x0,
        pan_y0=pan_y0,
        pan_x1=pan_x1,
        pan_y1=pan_y1,
        background_layer=False,
        transparent=False,
        **looks,
    )
    return _write_html(folder, html)


def _ken_burns(scene, frame_w, frame_h, header, shot_w, shot_h, image_scale):
    """Scale around the shot's top-left and translate so the target moves to center.

    transform-origin is 0 0. A point (ox, oy) in the shot lands at
    topleft + (pan_x, pan_y) + scale * (ox, oy).
    """
    burns = scene.ken_burns
    start = min(2.0, burns.start_scale if burns.mode == "manual" else 1.0)
    end = min(2.0, burns.end_scale if burns.mode == "manual" else 1.12)
    pan_x0 = shot_w / 2 * (1 - start)
    pan_y0 = shot_h / 2 * (1 - start)
    if scene.zoom_target is None:
        return start, end, pan_x0, pan_y0, shot_w / 2 * (1 - end), shot_h / 2 * (1 - end)
    ox = (scene.zoom_target.x + scene.zoom_target.w / 2) * image_scale
    oy = header + (scene.zoom_target.y + scene.zoom_target.h / 2) * image_scale
    topleft_x = (frame_w - shot_w) / 2
    topleft_y = (frame_h - shot_h) / 2
    pan_x1 = frame_w / 2 - topleft_x - end * ox
    pan_y1 = frame_h / 2 - topleft_y - end * oy
    return start, end, pan_x0, pan_y0, pan_x1, pan_y1
