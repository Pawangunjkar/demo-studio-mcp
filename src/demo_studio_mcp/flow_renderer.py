"""
HTML rendering and deterministic frame capture.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Title cards and flow diagrams share one Chromium seek-and-screenshot
pipeline. Playwright video recording is not used for these scenes.
"""

from __future__ import annotations

import io
import json
import shutil
import subprocess
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from demo_studio_mcp.binaries import ffmpeg_timeout, launch_browser, probe_media, resolve_ffmpeg
from demo_studio_mcp.ffmpeg_composer import VIDEO_EXTS, require_ffmpeg, run_ffmpeg
from demo_studio_mcp.flow_layout import layout_flow, radial_hub
from demo_studio_mcp.models import FlowScene, Project, SummaryScene, TitleScene, display_badge
from demo_studio_mcp.narration import anchor_time, line_clock
from demo_studio_mcp.themes import backdrop_payload, scene_theme

ROOT = Path(__file__).resolve().parent
TEMPLATES = ROOT / "templates"
ENV = Environment(
    loader=FileSystemLoader(TEMPLATES),
    autoescape=select_autoescape(["html", "j2"]),
)


class CaptureCancelled(Exception):
    """Raised when a render job is cancelled mid-capture."""


def background_video(project: Project, scene) -> Path | None:
    """Return the scene's background video, or None when it has an image or no background."""
    relative = getattr(scene, "background_path", None)
    if not relative or Path(relative).suffix.lower() not in VIDEO_EXTS:
        return None
    path = Path(project.folder) / relative
    return path if path.is_file() else None


def _background_vars(project: Project, scene, folder: Path, transparent: bool) -> dict:
    relative = getattr(scene, "background_path", None)
    plain = {"background_layer": False, "background_image": None, "background_dim": 0, "transparent": False}
    if not relative:
        return plain
    source = Path(project.folder) / relative
    if not source.is_file():
        return plain
    values = {"background_layer": True, "background_image": None, "background_dim": scene.background_dim, "transparent": False}
    if source.suffix.lower() in VIDEO_EXTS:
        values["transparent"] = transparent
    else:
        folder.mkdir(parents=True, exist_ok=True)
        name = "background" + source.suffix.lower()
        shutil.copyfile(source, folder / name)
        values["background_image"] = name
    return values


def theme_vars(project: Project, scene) -> dict:
    """Template variables for the scene's resolved theme."""
    theme = scene_theme(project, scene)
    width, height = project.settings.resolution
    return {
        "css": Markup(css_text(theme.css)),
        "font": Markup(theme.font),
        "heading_font": Markup(theme.heading_font),
        "title_layout": theme.title_layout,
        "corner_radius": theme.spec.corner_radius,
        "backdrop_json": Markup(json.dumps(backdrop_payload(theme, width, height))),
        "flow_style": theme.flow_style,
    }


def render_title_html(project: Project, scene: TitleScene, duration: float, folder: Path, transparent: bool = False) -> Path:
    settings = project.settings
    looks = theme_vars(project, scene)
    looks.pop("flow_style")
    html = ENV.get_template("title_card.html.j2").render(
        width=settings.resolution[0],
        height=settings.resolution[1],
        title=scene.title,
        subtitle=scene.subtitle or "",
        badge=display_badge(scene.badge_text or scene.style, scene.badge_case),
        style=scene.style,
        duration=duration,
        **looks,
        **_background_vars(project, scene, folder, transparent),
    )
    return _write_html(folder, html)


def render_summary_html(project: Project, scene: SummaryScene, duration: float, folder: Path, transparent: bool = False) -> Path:
    settings = project.settings
    looks = theme_vars(project, scene)
    looks.pop("flow_style")
    looks.pop("title_layout")
    html = ENV.get_template("summary_slide.html.j2").render(
        width=settings.resolution[0],
        height=settings.resolution[1],
        title=scene.title,
        subtitle=scene.subtitle or "",
        badge=display_badge(scene.badge_text or "SUMMARY", scene.badge_case),
        bullets=scene.bullets,
        layout=scene.layout,
        duration=duration,
        **looks,
        **_background_vars(project, scene, folder, transparent),
    )
    return _write_html(folder, html)


def render_slide_html(project: Project, scene, duration: float, folder: Path, transparent: bool = False, has_video: bool = False) -> Path:
    """Page for a slide scene (hero, demo_split, story, timeline, process_kpi), laid out on a 1920-wide stage."""
    from demo_studio_mcp import slides

    settings = project.settings
    width, height = settings.resolution
    theme = scene_theme(project, scene)
    k, design_h = slides.design_size(project)
    data = slides.render_payload(project, scene, duration, has_video, theme.spec)
    header = None
    if scene.type in slides.SLIDE_TYPES:
        header = slides.header_data(project, scene, theme.kicker, theme.spec.chapter_chip)
    static_from = data.get("static_from") if scene.type == "hero" else None
    background = _background_vars(project, scene, folder, transparent) if scene.type == "hero" and not has_video else {
        "background_layer": False, "background_image": None, "background_dim": 0, "transparent": False}
    html = ENV.get_template(f"{scene.type}.html.j2").render(
        width=width,
        height=height,
        k=round(k, 6),
        design_h=design_h,
        duration=duration,
        d=data,
        data_json=slides.json_markup(data),
        header=header,
        css=Markup(css_text(theme.css)),
        font=Markup(theme.font),
        heading_font=Markup(theme.heading_font),
        font_faces=Markup(theme.font_faces),
        backdrop_json=Markup(json.dumps(backdrop_payload(theme, width, height))),
        punch=scene.type == "demo_split",
        static_from=static_from,
        **{**background, "transparent": transparent or background.get("transparent", False)},
    )
    return _write_html(folder, html)


def camera_pose(cx: float, cy: float, box_w: float, box_h: float, zoom: float, frame_w: int, frame_h: int) -> dict[str, float]:
    """Place a node at the frame center without cutting its box off.

    The transform is translate(tx, ty) scale(z) with origin at 0, 0, so the
    node center lands on (z * cx + tx, z * cy + ty).
    """
    limit = min(zoom, frame_w * 0.9 / max(box_w, 1), frame_h * 0.9 / max(box_h, 1))
    scale = max(1.0, limit)
    return {
        "tx": round(frame_w / 2 - scale * cx, 2),
        "ty": round(frame_h / 2 - scale * cy, 2),
        "zoom": round(scale, 3),
    }


def render_flow_html(
    project: Project,
    scene: FlowScene,
    duration: float,
    folder: Path,
    show_step_captions: bool = True,
    transparent: bool = False,
) -> Path:
    settings = project.settings
    looks = theme_vars(project, scene)
    flow_style = looks.pop("flow_style")
    looks.pop("title_layout")
    laid = layout_flow(scene.flow_spec, settings.resolution[0], settings.resolution[1])
    starts, durations = line_clock(project, scene, duration)
    steps = []
    packets = []
    for step in scene.flow_spec.steps:
        start = anchor_time(step.at, starts, durations, duration) or 0.0
        steps.append(
            {
                "t": round(start, 3),
                "activate": step.activate,
                "reveal_edges": step.reveal_edges,
                "camera": step.camera,
                "caption": step.caption or "",
            }
        )
        for edge_id in step.send_packets:
            edge = next((item for item in laid.edges if item.id == edge_id), None)
            count = edge.packets if edge else 1
            for index in range(max(0, count)):
                packets.append({"id": f"{edge_id}-{index}", "edge": edge_id, "start": round(start + index * 0.25, 3)})
    fixed = {node.id for node in scene.flow_spec.nodes if node.position is not None}
    groups = _group_labels(scene, laid)
    order = {node.id: index for index, node in enumerate(scene.flow_spec.nodes)}
    group_colors = {group.id: group.color for group in scene.flow_spec.groups if group.color}
    data = {
        "width": laid.width,
        "height": laid.height,
        "duration": duration,
        "direction": laid.direction,
        "baseZoom": laid.zoom,
        "cameraMode": scene.flow_spec.camera_mode,
        "steps": steps,
        "cameras": {
            box.id: camera_pose(box.x, box.y, box.w, box.h, laid.cameras[box.id].zoom, laid.width, laid.height)
            for box in laid.nodes
        },
        "nodes": [
            {
                "id": box.id,
                "x": box.x,
                "y": box.y,
                "w": box.w,
                "h": box.h,
                "rank": box.rank,
                "group": box.group,
                "fixed": box.id in fixed,
                "order": order[box.id],
                "color": group_colors.get(box.group or ""),
            }
            for box in laid.nodes
        ],
        "style": flow_style,
        "radius": looks["corner_radius"],
        "hub": radial_hub(scene.flow_spec, set(laid.ignored_edge_ids)) if laid.direction == "radial" else None,
        "edges": [
            {"id": edge.id, "from": edge.source, "to": edge.target, "label": edge.label or ""}
            for edge in laid.edges
            if not edge.ignored
        ],
        "groups": [{"id": group["id"]} for group in groups],
        "packets": packets,
        "showCaptions": show_step_captions,
        "fit": {"tx": 0, "ty": 0, "zoom": 1},
    }
    html = ENV.get_template("flow_diagram.html.j2").render(
        width=laid.width,
        height=laid.height,
        nodes=laid.nodes,
        edges=[edge for edge in laid.edges if not edge.ignored],
        packets=packets,
        groups=groups,
        duration=duration,
        show_step_captions=show_step_captions,
        data_json=Markup(json.dumps(data)),
        **looks,
        **_background_vars(project, scene, folder, transparent),
    )
    return _write_html(folder, html)


def capture_html_to_mp4(
    html_path: Path,
    out_mp4: Path,
    width: int,
    height: int,
    fps: int,
    duration: float,
    log_path: Path,
    cancel=None,
    progress=None,
    background_video: Path | None = None,
) -> None:
    """Seek the page frame by frame and pipe PNG screenshots to ffmpeg.

    With background_video the page is captured with a transparent background and laid over the
    looping video, scaled to cover the frame.
    """
    ffmpeg = require_ffmpeg()
    frames = max(1, round(duration * fps))
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if background_video is None:
        cmd = [ffmpeg, "-y", "-f", "image2pipe", "-c:v", "png", "-framerate", str(fps), "-i", "-"]
    else:
        # Raw RGBA keeps one pixel format: Chrome writes RGB PNGs for fully opaque frames, and the
        # switch to RGBA when a hole opens makes ffmpeg rebuild the graph and drop frames.
        cmd = [ffmpeg, "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{width}x{height}", "-framerate", str(fps), "-i", "-"]
        cmd += [
            "-stream_loop",
            "-1",
            "-i",
            str(background_video),
            "-filter_complex",
            f"[1:v]{_cover(width, height)},fps={fps}[bg];[bg][0:v]overlay=0:0:shortest=1,format=yuv420p[v]",
            "-map",
            "[v]",
        ]
    cmd += [
        "-frames:v",
        str(frames),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "18",
        "-preset",
        "medium",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]
    log = log_path.open("ab")
    log.write(("\n$ " + " ".join(cmd) + "\n").encode())
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log)
    try:
        _pump_frames(html_path, width, height, fps, frames, proc, cancel, progress, transparent=background_video is not None)
    except Exception:
        if proc.poll() is None:
            proc.kill()
        raise
    finally:
        if proc.stdin and not proc.stdin.closed:
            proc.stdin.close()
        try:
            proc.wait(timeout=ffmpeg_timeout(duration))
        except subprocess.TimeoutExpired:
            proc.kill()
            raise
        log.close()
    if proc.returncode != 0:
        tail = log_path.read_text(encoding="utf-8", errors="replace")[-1200:]
        raise RuntimeError(f"ffmpeg frame encode failed: {tail}")


def capture_html_png(
    html_path: Path,
    png_path: Path,
    width: int,
    height: int,
    timestamp: float,
    background_video: Path | None = None,
) -> list[str]:
    """Screenshot the page at timestamp. Returns the page's layout warnings (overflow, overlap, small text), if it checks."""
    from playwright.sync_api import sync_playwright

    png_path.parent.mkdir(parents=True, exist_ok=True)
    target = png_path.with_name(png_path.stem + "-fg.png") if background_video is not None else png_path
    with sync_playwright() as playwright:
        browser = launch_browser(playwright, headless=True)
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        page.goto(html_path.as_uri())
        page.wait_for_function("() => window.__ready === true", timeout=20000)
        page.evaluate("(t) => window.seekTo(t)", timestamp)
        page.wait_for_function("() => window.__ready === true", timeout=10000)
        page.screenshot(path=str(target), type="png", omit_background=background_video is not None)
        issues = page.evaluate("() => (typeof window.__layoutCheck === 'function') ? window.__layoutCheck() : []")
        browser.close()
    if background_video is None:
        return issues
    length = probe_media(background_video).get("duration") or 0
    stamp = timestamp % length if length > 0 else 0
    cmd = [
        require_ffmpeg(),
        "-y",
        "-ss",
        f"{stamp:.3f}",
        "-i",
        str(background_video),
        "-i",
        str(target),
        "-filter_complex",
        f"[0:v]{_cover(width, height)}[bg];[bg][1:v]overlay=0:0",
        "-frames:v",
        "1",
        str(png_path),
    ]
    run_ffmpeg(cmd, png_path.with_name("preview.log"), 60)
    return issues


def _cover(width: int, height: int) -> str:
    return f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1"


def _rgba_bytes(png: bytes, width: int, height: int) -> bytes:
    from PIL import Image

    with Image.open(io.BytesIO(png)) as image:
        rgba = image.convert("RGBA")
    if rgba.size != (width, height):
        rgba = rgba.resize((width, height))
    return rgba.tobytes()


def _pump_frames(html_path, width, height, fps, frames, proc, cancel, progress, transparent: bool = False) -> None:
    """Pipe one screenshot per frame. Once the page reports window.__staticFrom, the last frame is reused."""
    from playwright.sync_api import sync_playwright

    if cancel and cancel():
        raise CaptureCancelled()
    with sync_playwright() as playwright:
        browser = launch_browser(playwright, headless=True)
        if cancel and cancel():
            browser.close()
            raise CaptureCancelled()
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        page.goto(html_path.as_uri())
        page.wait_for_function("() => window.__ready === true", timeout=20000)
        static_from = page.evaluate("() => (typeof window.__staticFrom === 'number') ? window.__staticFrom : null")
        assert proc.stdin is not None
        still: bytes | None = None
        for index in range(frames):
            if index % 10 == 0:
                if cancel and cancel():
                    proc.kill()
                    browser.close()
                    raise CaptureCancelled()
                if progress:
                    progress(index, frames)
            if still is not None:
                proc.stdin.write(still)
                continue
            stamp = index / fps
            page.evaluate("(t) => window.seekTo(t)", stamp)
            page.wait_for_function("() => window.__ready === true", timeout=10000)
            frame = page.screenshot(type="png", omit_background=transparent)
            if transparent:
                frame = _rgba_bytes(frame, width, height)
            if static_from is not None and stamp >= static_from:
                still = frame
            proc.stdin.write(frame)
        browser.close()


def _group_labels(scene: FlowScene, laid) -> list[dict[str, float | str]]:
    labels = []
    for group in scene.flow_spec.groups:
        members = [box for box in laid.nodes if box.group == group.id]
        if not members:
            continue
        anchor = min(members, key=lambda box: (box.x, box.y))
        labels.append(
            {
                "id": group.id,
                "text": group.label,
                "x": anchor.x - anchor.w / 2,
                "y": max(28, anchor.y - anchor.h / 2 - 18),
                "color": group.color or "var(--accent)",
            }
        )
    return labels


def _write_html(folder: Path, html: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "frame.html"
    target.write_text(html, encoding="utf-8")
    shutil.copyfile(TEMPLATES / "tween_timeline.js", folder / "tween_timeline.js")
    return target


def css_text(values: dict[str, str]) -> str:
    return "; ".join(f"{key}: {value}" for key, value in values.items())


def ffmpeg_available() -> str | None:
    return resolve_ffmpeg()
