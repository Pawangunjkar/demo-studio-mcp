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

from flow_renderer import ENV, _css, _write_html
from models import Project, ScreenshotScene


def render_screenshot_html(project: Project, scene: ScreenshotScene, duration: float, folder: Path) -> Path:
    settings = project.settings
    image = Path(project.folder) / scene.image_path
    with Image.open(image) as handle:
        source_w, source_h = handle.size
    frame_w, frame_h = settings.resolution
    scale = min(2.0, frame_w / source_w, frame_h / source_h)
    display_w = max(1, int(source_w * scale))
    display_h = max(1, int(source_h * scale))
    start_scale, end_scale, pan_x0, pan_y0, pan_x1, pan_y1 = _ken_burns(scene, display_w, display_h, frame_w, frame_h)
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
    callouts = [{"x": item.x * scale, "y": item.y * scale, "text": item.text} for item in scene.callouts]
    html = ENV.get_template("screenshot_annotated.html.j2").render(
        css=Markup(_css(settings.theme, settings.brand)),
        width=frame_w,
        height=frame_h,
        font=settings.font_family,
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
        origin_x=display_w / 2,
        origin_y=display_h / 2,
    )
    return _write_html(folder, html)


def _ken_burns(scene: ScreenshotScene, display_w: int, display_h: int, frame_w: int, frame_h: int):
    burns = scene.ken_burns
    start = burns.start_scale if burns.mode == "manual" else 1.0
    end = burns.end_scale if burns.mode == "manual" else 1.12
    end = min(end, 2.0)
    start = min(start, 2.0)
    pan_x1 = pan_y1 = 0.0
    if scene.zoom_target is not None and burns.mode == "auto":
        cx = scene.zoom_target.x + scene.zoom_target.w / 2
        cy = scene.zoom_target.y + scene.zoom_target.h / 2
        pan_x1 = (display_w / 2 - cx) * 0.15
        pan_y1 = (display_h / 2 - cy) * 0.15
    return start, end, 0.0, 0.0, pan_x1, pan_y1
