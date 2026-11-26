"""
HTML rendering and deterministic frame capture.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Title cards and flow diagrams share one Chromium seek-and-screenshot
pipeline. Playwright video recording is not used for these scenes.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from demo_studio_mcp.binaries import ffmpeg_timeout, launch_browser, resolve_ffmpeg
from demo_studio_mcp.ffmpeg_composer import require_ffmpeg
from demo_studio_mcp.flow_layout import layout_flow
from demo_studio_mcp.models import FlowScene, Project, SummaryScene, TitleScene, theme_css
from demo_studio_mcp.subtitles import sentence_start_times, step_time

ROOT = Path(__file__).resolve().parent
TEMPLATES = ROOT / "templates"
ENV = Environment(
    loader=FileSystemLoader(TEMPLATES),
    autoescape=select_autoescape(["html", "j2"]),
)


class CaptureCancelled(Exception):
    """Raised when a render job is cancelled mid-capture."""


def render_title_html(project: Project, scene: TitleScene, duration: float, folder: Path) -> Path:
    settings = project.settings
    css = _css(settings.theme, settings.brand)
    html = ENV.get_template("title_card.html.j2").render(
        css=Markup(css),
        width=settings.resolution[0],
        height=settings.resolution[1],
        font=settings.font_family,
        title=scene.title,
        subtitle=scene.subtitle or "",
        badge=scene.badge_text or scene.style,
        style=scene.style,
        duration=duration,
    )
    return _write_html(folder, html)


def render_summary_html(project: Project, scene: SummaryScene, duration: float, folder: Path) -> Path:
    settings = project.settings
    css = _css(settings.theme, settings.brand)
    html = ENV.get_template("summary_slide.html.j2").render(
        css=Markup(css),
        width=settings.resolution[0],
        height=settings.resolution[1],
        font=settings.font_family,
        title=scene.title,
        subtitle=scene.subtitle or "",
        badge=scene.badge_text or "SUMMARY",
        bullets=scene.bullets,
        layout=scene.layout,
        duration=duration,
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


def render_flow_html(project: Project, scene: FlowScene, duration: float, folder: Path, show_step_captions: bool = True) -> Path:
    settings = project.settings
    theme = scene.theme_override or settings.theme
    laid = layout_flow(scene.flow_spec, settings.resolution[0], settings.resolution[1])
    times = sentence_start_times(scene.narration_script or "", scene.word_timings, duration)
    steps = []
    packets = []
    for step in scene.flow_spec.steps:
        start = step_time(step.at.sentence, step.at.time_sec, times, duration)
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
            }
            for box in laid.nodes
        ],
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
        css=Markup(_css(theme, settings.brand)),
        width=laid.width,
        height=laid.height,
        font=settings.font_family,
        nodes=laid.nodes,
        edges=[edge for edge in laid.edges if not edge.ignored],
        packets=packets,
        groups=groups,
        duration=duration,
        show_step_captions=show_step_captions,
        data_json=Markup(json.dumps(data)),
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
) -> None:
    ffmpeg = require_ffmpeg()
    frames = max(1, round(duration * fps))
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "image2pipe",
        "-c:v",
        "png",
        "-framerate",
        str(fps),
        "-i",
        "-",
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
        _pump_frames(html_path, width, height, fps, frames, proc, cancel, progress)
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


def capture_html_png(html_path: Path, png_path: Path, width: int, height: int, timestamp: float) -> None:
    from playwright.sync_api import sync_playwright

    png_path.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = launch_browser(playwright, headless=True)
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        page.goto(html_path.as_uri())
        page.wait_for_function("() => window.__ready === true", timeout=20000)
        page.evaluate("(t) => window.seekTo(t)", timestamp)
        page.wait_for_function("() => window.__ready === true", timeout=10000)
        page.screenshot(path=str(png_path), type="png")
        browser.close()


def _pump_frames(html_path, width, height, fps, frames, proc, cancel, progress) -> None:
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
        assert proc.stdin is not None
        for index in range(frames):
            if index % 10 == 0:
                if cancel and cancel():
                    proc.kill()
                    browser.close()
                    raise CaptureCancelled()
                if progress:
                    progress(index, frames)
            page.evaluate("(t) => window.seekTo(t)", index / fps)
            page.wait_for_function("() => window.__ready === true", timeout=10000)
            proc.stdin.write(page.screenshot(type="png"))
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
    shutil.copyfile(TEMPLATES / "vendor" / "gsap.min.js", folder / "gsap.min.js")
    return target


def _css(theme: str, brand) -> str:
    values = theme_css(theme, brand)
    return "; ".join(f"{key}: {value}" for key, value in values.items())


def ffmpeg_available() -> str | None:
    return resolve_ffmpeg()
