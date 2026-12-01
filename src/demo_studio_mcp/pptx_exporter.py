"""
Pure-Python OOXML (.pptx) presentation exporter for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Builds widescreen 16:9 PowerPoint decks directly from a Project storyboard
using stdlib zipfile + xml.etree.ElementTree + Pillow, with optional
Chromium flow/screenshot captures and FFmpeg video poster frames. No native
XML extensions (such as lxml) are required.
"""

from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from xml.sax.saxutils import escape

from PIL import Image

from demo_studio_mcp.binaries import chromium_executable, resolve_ffmpeg
from demo_studio_mcp.flow_layout import layout_flow
from demo_studio_mcp.flow_renderer import capture_html_png, render_flow_html
from demo_studio_mcp.models import (
    FlowScene,
    Project,
    ScreenshotScene,
    SummaryScene,
    TitleScene,
    VideoClipScene,
    WebRecordingScene,
    display_badge,
)
from demo_studio_mcp.narration import estimated_lines, lines_end, spacing, uses_lines
from demo_studio_mcp.screenshot_animator import render_screenshot_html
from demo_studio_mcp.subtitles import sentence_start_times, step_time
from demo_studio_mcp.themes import scene_theme

SLIDE_W = 12192000  # 13.333 in (16:9)
SLIDE_H = 6858000   # 7.5 in
EMU_PER_PX = SLIDE_W // 1920  # 6350 EMUs per 1080p pixel

_NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
_NS_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
_NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


@dataclass
class _Media:
    rel_id: str
    filename: str
    data: bytes
    ext: str


@dataclass
class _SlideSpec:
    shapes_xml: list[str] = field(default_factory=list)
    media: list[_Media] = field(default_factory=list)
    notes: str = ""
    bg_hex: str = "0B1020"


def _hex(color: str, fallback: str = "0B1020") -> str:
    raw = (color or "").strip()
    if raw.startswith("#") and len(raw) >= 7:
        return raw[1:7].upper()
    if raw.startswith("#") and len(raw) == 4:
        return "".join(ch * 2 for ch in raw[1:]).upper()
    return fallback


def _px(value: float) -> int:
    return int(round(value * EMU_PER_PX))


def _theme_palette(project: Project, scene=None) -> dict[str, str]:
    css = scene_theme(project, scene).css
    return {
        "bg": _hex(css.get("--bg", "#0B1020"), "0B1020"),
        "text": _hex(css.get("--text", "#F8FAFC"), "F8FAFC"),
        "muted": _hex(css.get("--muted", "#94A3B8"), "94A3B8"),
        "primary": _hex(css.get("--primary", "#6366F1"), "6366F1"),
        "accent": _hex(css.get("--accent", "#22D3EE"), "22D3EE"),
        "card": _hex(css.get("--card", "#151B2E"), "151B2E"),
        "line": _hex(css.get("--line", "#334155"), "334155"),
    }


def _rect_xml(
    shape_id: int,
    x: int,
    y: int,
    w: int,
    h: int,
    fill_hex: str | None = None,
    line_hex: str | None = None,
    line_pt: float = 1.0,
    preset: str = "rect",
) -> str:
    fill = f"<a:solidFill><a:srgbClr val=\"{fill_hex}\"/></a:solidFill>" if fill_hex else "<a:noFill/>"
    if line_hex:
        ln = f"<a:ln w=\"{int(line_pt * 12700)}\"><a:solidFill><a:srgbClr val=\"{line_hex}\"/></a:solidFill></a:ln>"
    else:
        ln = "<a:ln><a:noFill/></a:ln>"
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="Shape {shape_id}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
        f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{max(1, w)}" cy="{max(1, h)}"/></a:xfrm>'
        f'<a:prstGeom prst="{preset}"><a:avLst/></a:prstGeom>{fill}{ln}</p:spPr>'
        f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="en-US"/></a:p></p:txBody></p:sp>'
    )


def _text_xml(
    shape_id: int,
    x: int,
    y: int,
    w: int,
    h: int,
    paragraphs: list[tuple[str, int, str, bool]],
    align: str = "l",
    anchor: str = "t",
    fill_hex: str | None = None,
    line_hex: str | None = None,
    preset: str = "rect",
    pad_lr: int = 91440,
    pad_tb: int = 45720,
) -> str:
    fill = f'<a:solidFill><a:srgbClr val="{fill_hex}"/></a:solidFill>' if fill_hex else "<a:noFill/>"
    ln = (
        f'<a:ln w="12700"><a:solidFill><a:srgbClr val="{line_hex}"/></a:solidFill></a:ln>'
        if line_hex
        else "<a:ln><a:noFill/></a:ln>"
    )
    paras = []
    for text, size_pt, color_hex, bold in paragraphs:
        b_attr = ' b="1"' if bold else ""
        safe = escape(text or "")
        paras.append(
            f'<a:p><a:pPr algn="{align}"/>'
            f'<a:r><a:rPr lang="en-US" sz="{size_pt * 100}"{b_attr} dirty="0">'
            f'<a:solidFill><a:srgbClr val="{color_hex}"/></a:solidFill>'
            f'</a:rPr><a:t>{safe}</a:t></a:r></a:p>'
        )
    if not paras:
        paras.append('<a:p><a:endParaRPr lang="en-US"/></a:p>')
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="Text {shape_id}"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
        f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{max(1, w)}" cy="{max(1, h)}"/></a:xfrm>'
        f'<a:prstGeom prst="{preset}"><a:avLst/></a:prstGeom>{fill}{ln}</p:spPr>'
        f'<p:txBody><a:bodyPr wrap="square" lIns="{pad_lr}" rIns="{pad_lr}" tIns="{pad_tb}" bIns="{pad_tb}" anchor="{anchor}"/>'
        f'<a:lstStyle/>{"".join(paras)}</p:txBody></p:sp>'
    )


def _picture_xml(shape_id: int, rel_id: str, x: int, y: int, w: int, h: int, name: str = "Image") -> str:
    safe_name = escape(name)
    return (
        f'<p:pic><p:nvPicPr><p:cNvPr id="{shape_id}" name="{safe_name}"/><p:cNvPicPr>'
        f'<a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
        f'<p:blipFill><a:blip r:embed="{rel_id}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
        f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{max(1, w)}" cy="{max(1, h)}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
    )


def _fit_box(img_w: int, img_h: int, box_x: int, box_y: int, box_w: int, box_h: int) -> tuple[int, int, int, int]:
    ratio = min(box_w / max(1, img_w), box_h / max(1, img_h))
    w = max(1, int(img_w * ratio))
    h = max(1, int(img_h * ratio))
    return box_x + (box_w - w) // 2, box_y + (box_h - h) // 2, w, h


def _add_image_fitted(
    slide: _SlideSpec,
    shape_id: int,
    image_path: Path,
    box_x: int,
    box_y: int,
    box_w: int,
    box_h: int,
    media_counter: list[int],
) -> None:
    with Image.open(image_path) as im:
        iw, ih = im.size
        ext = image_path.suffix.lower().lstrip(".") or "png"
        if ext in ("png", "jpg", "jpeg"):
            data = image_path.read_bytes()
        else:
            ext = "png"
            buf = io.BytesIO()
            converted = im if im.mode in ("RGB", "RGBA") else im.convert("RGBA")
            converted.save(buf, format="PNG")
            data = buf.getvalue()
    media_counter[0] += 1
    rel_id = f"rIdImg{media_counter[0]}"
    fname = f"image{media_counter[0]}.{ext}"
    slide.media.append(_Media(rel_id=rel_id, filename=fname, data=data, ext=ext))
    x, y, w, h = _fit_box(iw, ih, box_x, box_y, box_w, box_h)
    slide.shapes_xml.append(_picture_xml(shape_id, rel_id, x, y, w, h, image_path.name))


def _header(slide: _SlideSpec, pal: dict[str, str], badge: str, title: str, subtitle: str = "") -> int:
    sid = 2
    if badge:
        slide.shapes_xml.append(
            _text_xml(sid, _px(110), _px(60), _px(1700), _px(46), [(badge, 12, pal["accent"], True)])
        )
        sid += 1
    slide.shapes_xml.append(
        _text_xml(sid, _px(110), _px(102), _px(1700), _px(78), [(title, 28, pal["text"], True)])
    )
    sid += 1
    if subtitle:
        slide.shapes_xml.append(
            _text_xml(sid, _px(110), _px(174), _px(1700), _px(48), [(subtitle, 15, pal["muted"], False)])
        )
        sid += 1
    slide.shapes_xml.append(_rect_xml(sid, _px(110), _px(228 if subtitle else 186), _px(110), _px(6), fill_hex=pal["primary"]))
    return sid + 1


def _build_title_slide(project: Project, scene: TitleScene) -> _SlideSpec:
    pal = _theme_palette(project, scene)
    slide = _SlideSpec(bg_hex=pal["bg"], notes=scene.narration_script or "")
    badge = display_badge(scene.badge_text or scene.style or "DEMO", scene.badge_case)
    slide.shapes_xml.append(
        _text_xml(2, _px(200), _px(300), _px(1520), _px(54), [(badge, 14, pal["accent"], True)], align="ctr", anchor="ctr")
    )
    title_size = 44 if scene.style == "intro" else 36
    slide.shapes_xml.append(
        _text_xml(3, _px(160), _px(360), _px(1600), _px(160), [(scene.title, title_size, pal["text"], True)], align="ctr", anchor="ctr")
    )
    if scene.subtitle:
        slide.shapes_xml.append(
            _text_xml(4, _px(260), _px(530), _px(1400), _px(84), [(scene.subtitle, 20, pal["muted"], False)], align="ctr", anchor="ctr")
        )
    slide.shapes_xml.append(_rect_xml(5, _px(890), _px(635), _px(140), _px(8), fill_hex=pal["primary"], preset="roundRect"))
    return slide


def _build_agenda_slide(project: Project) -> _SlideSpec:
    pal = _theme_palette(project)
    slide = _SlideSpec(bg_hex=pal["bg"])
    sid = _header(slide, pal, "OVERVIEW", f"{project.name} — Agenda", f"{len(project.scenes)} scene(s) in storyboard")
    rows = []
    for idx, scene in enumerate(project.scenes, start=1):
        label = scene.type.replace("_", " ").title()
        rows.append(f"{idx}. {scene.title} ({label})")
    visible = rows[:8]
    top_px = 265
    row_h = 84
    for idx, line in enumerate(visible):
        y = _px(top_px + idx * (row_h + 12))
        slide.shapes_xml.append(
            _text_xml(
                sid,
                _px(110),
                y,
                _px(1700),
                _px(row_h),
                [(line, 16, pal["text"], False)],
                anchor="ctr",
                fill_hex=pal["card"],
                line_hex=pal["line"],
                preset="roundRect",
                pad_lr=180000,
            )
        )
        sid += 1
    slide.notes = f"Demo agenda for {project.name}:\n" + "\n".join(rows)
    return slide


def _build_summary_slide(project: Project, scene: SummaryScene) -> _SlideSpec:
    pal = _theme_palette(project, scene)
    slide = _SlideSpec(bg_hex=pal["bg"], notes=scene.narration_script or "")
    sid = _header(slide, pal, display_badge(scene.badge_text or "SUMMARY", scene.badge_case), scene.title, scene.subtitle or "")
    top_px = 270 if scene.subtitle else 230
    items = scene.bullets[:8]
    if scene.layout == "cards" and len(items) > 1:
        cols = 2
        card_w = 820
        gap_x = 60
        rows_cnt = (len(items) + 1) // 2
        avail_h = 980 - top_px
        card_h = min(170, max(95, (avail_h - (rows_cnt - 1) * 24) // max(1, rows_cnt)))
        for idx, bullet in enumerate(items):
            col = idx % cols
            row = idx // cols
            x = _px(110 + col * (card_w + gap_x))
            y = _px(top_px + row * (card_h + 24))
            slide.shapes_xml.append(
                _text_xml(
                    sid,
                    x,
                    y,
                    _px(card_w),
                    _px(card_h),
                    [(f"{idx + 1}.  {bullet}", 16, pal["text"], False)],
                    anchor="ctr",
                    fill_hex=pal["card"],
                    line_hex=pal["line"],
                    preset="roundRect",
                    pad_lr=160000,
                )
            )
            sid += 1
    else:
        avail_h = 980 - top_px
        row_h = min(110, max(72, (avail_h - max(0, len(items) - 1) * 16) // max(1, len(items))))
        for idx, bullet in enumerate(items):
            y = _px(top_px + idx * (row_h + 16))
            slide.shapes_xml.append(
                _text_xml(
                    sid,
                    _px(110),
                    y,
                    _px(1700),
                    _px(row_h),
                    [(f"{idx + 1}.  {bullet}", 16, pal["text"], False)],
                    anchor="ctr",
                    fill_hex=pal["card"],
                    line_hex=pal["line"],
                    preset="roundRect",
                    pad_lr=160000,
                )
            )
            sid += 1
    return slide


def _build_flow_vector_shapes(slide: _SlideSpec, sid: int, project: Project, scene: FlowScene, pal: dict[str, str]) -> None:
    laid = layout_flow(scene.flow_spec, 1600, 620)
    ox, oy = 160, 260
    by_id = {box.id: box for box in laid.nodes}
    for edge in laid.edges:
        if edge.ignored or edge.source not in by_id or edge.target not in by_id:
            continue
        src, dst = by_id[edge.source], by_id[edge.target]
        x1, y1 = ox + src.x, oy + src.y
        x2, y2 = ox + dst.x, oy + dst.y
        lx, ly = min(x1, x2), min(y1, y2)
        lw, lh = max(4, abs(x2 - x1)), max(4, abs(y2 - y1))
        slide.shapes_xml.append(_rect_xml(sid, _px(lx), _px(ly), _px(lw), _px(lh), fill_hex=pal["accent"]))
        sid += 1
        if edge.label:
            mx, my = (x1 + x2) / 2 - 60, (y1 + y2) / 2 - 22
            slide.shapes_xml.append(
                _text_xml(
                    sid,
                    _px(mx),
                    _px(my),
                    _px(120),
                    _px(36),
                    [(edge.label, 11, pal["text"], False)],
                    align="ctr",
                    anchor="ctr",
                    fill_hex=pal["bg"],
                    line_hex=pal["line"],
                    preset="roundRect",
                    pad_lr=30000,
                    pad_tb=10000,
                )
            )
            sid += 1
    for box in laid.nodes:
        x = ox + box.x - box.w / 2
        y = oy + box.y - box.h / 2
        paras = [(box.label, 14, pal["text"], True)]
        if box.subtitle:
            paras.append((box.subtitle, 11, pal["muted"], False))
        slide.shapes_xml.append(
            _text_xml(
                sid,
                _px(x),
                _px(y),
                _px(box.w),
                _px(box.h),
                paras,
                align="ctr",
                anchor="ctr",
                fill_hex=pal["card"],
                line_hex=pal["accent"],
                preset="roundRect",
            )
        )
        sid += 1


def _build_flow_slides(
    project: Project,
    scene: FlowScene,
    flow_mode: Literal["overview", "step_by_step"],
    render_visuals: bool,
    tmp_dir: Path,
    media_counter: list[int],
) -> list[_SlideSpec]:
    pal = _theme_palette(project, scene)
    has_chrome = render_visuals and bool(chromium_executable())
    duration = max(scene.duration_sec or 6.0, 6.0)
    times = sentence_start_times(scene.narration_script or "", scene.word_timings, duration)
    slides: list[_SlideSpec] = []

    html: Path | None = None
    if has_chrome:
        html = render_flow_html(project, scene, duration, tmp_dir / scene.scene_id, show_step_captions=False)

    # 1) Full-diagram overview slide
    overview = _SlideSpec(bg_hex=pal["bg"], notes=scene.narration_script or "")
    sid = _header(overview, pal, "ARCHITECTURE FLOW", scene.title)
    if html is not None:
        png = tmp_dir / f"{scene.scene_id}-overview.png"
        capture_html_png(html, png, 1920, 1080, max(0.2, duration - 0.1))
        _add_image_fitted(overview, sid, png, _px(110), _px(210), _px(1700), _px(710), media_counter)
        sid += 1
    else:
        _build_flow_vector_shapes(overview, sid, project, scene, pal)
        sid += 64

    captions = [f"{i + 1}. {st.caption}" for i, st in enumerate(scene.flow_spec.steps) if st.caption]
    if captions:
        strip_w = min(380, max(200, (1700 - (len(captions) - 1) * 20) // len(captions)))
        for idx, text in enumerate(captions[:4]):
            overview.shapes_xml.append(
                _text_xml(
                    sid,
                    _px(110 + idx * (strip_w + 20)),
                    _px(945),
                    _px(strip_w),
                    _px(64),
                    [(text, 12, pal["text"], True)],
                    align="ctr",
                    anchor="ctr",
                    fill_hex=pal["card"],
                    line_hex=pal["line"],
                    preset="roundRect",
                )
            )
            sid += 1
    slides.append(overview)

    if flow_mode == "step_by_step" and html is not None:
        for idx, step in enumerate(scene.flow_spec.steps):
            t = step_time(step.at.sentence, step.at.time_sec, times, duration)
            stamp = min(max(0.2, t + 0.65), max(0.3, duration - 0.3))
            png = tmp_dir / f"{scene.scene_id}-step-{idx}.png"
            capture_html_png(html, png, 1920, 1080, stamp)
            step_slide = _SlideSpec(bg_hex=pal["bg"], notes=scene.narration_script or "")
            step_title = f"{scene.title} — Step {idx + 1}"
            ssid = _header(step_slide, pal, "FLOW WALKTHROUGH", step_title, step.caption or "")
            _add_image_fitted(step_slide, ssid, png, _px(110), _px(245), _px(1700), _px(740), media_counter)
            slides.append(step_slide)
    return slides


def _build_screenshot_slide(
    project: Project,
    scene: ScreenshotScene,
    render_visuals: bool,
    tmp_dir: Path,
    media_counter: list[int],
) -> _SlideSpec:
    pal = _theme_palette(project, scene)
    slide = _SlideSpec(bg_hex=pal["bg"], notes=scene.narration_script or "")
    sid = _header(slide, pal, "UI WALKTHROUGH", scene.title)
    image_path = Path(project.folder) / scene.image_path
    if render_visuals and chromium_executable() and image_path.is_file():
        duration = max(scene.duration_sec or 4.0, 4.0)
        html = render_screenshot_html(project, scene, duration, tmp_dir / scene.scene_id)
        png = tmp_dir / f"{scene.scene_id}-shot.png"
        capture_html_png(html, png, 1920, 1080, min(1.5, duration * 0.45))
        image_path = png
    if image_path.is_file():
        _add_image_fitted(slide, sid, image_path, _px(110), _px(210), _px(1700), _px(790), media_counter)
    return slide


def _extract_poster(video: Path, out_png: Path, timestamp: float = 0.5) -> bool:
    ffmpeg = resolve_ffmpeg()
    if not ffmpeg or not video.is_file():
        return False
    out_png.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [ffmpeg, "-y", "-ss", f"{timestamp:.2f}", "-i", str(video), "-frames:v", "1", str(out_png)],
        capture_output=True,
        check=False,
    )
    return proc.returncode == 0 and out_png.is_file()


def _build_media_slide(
    project: Project,
    scene: WebRecordingScene | VideoClipScene,
    render_visuals: bool,
    tmp_dir: Path,
    media_counter: list[int],
) -> _SlideSpec:
    pal = _theme_palette(project, scene)
    slide = _SlideSpec(bg_hex=pal["bg"], notes=scene.narration_script or "")
    if isinstance(scene, WebRecordingScene):
        badge = "WEB DEMO"
        subtitle = scene.url
        rel = scene.recording_path
    else:
        badge = "VIDEO CLIP"
        subtitle = f"Clip speed {scene.speed}x"
        rel = scene.video_path
    sid = _header(slide, pal, badge, scene.title, subtitle)
    poster = tmp_dir / f"{scene.scene_id}-poster.png"
    if render_visuals and rel and _extract_poster(Path(project.folder) / rel, poster):
        _add_image_fitted(slide, sid, poster, _px(110), _px(250), _px(1700), _px(750), media_counter)
    else:
        summary = (
            f"Recorded actions: {len(scene.actions)}"
            if isinstance(scene, WebRecordingScene)
            else f"Video source: {rel or 'clip'}"
        )
        slide.shapes_xml.append(
            _text_xml(
                sid,
                _px(160),
                _px(380),
                _px(1600),
                _px(180),
                [(summary, 18, pal["text"], False)],
                align="ctr",
                anchor="ctr",
                fill_hex=pal["card"],
                line_hex=pal["line"],
                preset="roundRect",
            )
        )
    return slide


def _page_text(scene) -> list[str]:
    rows: list[str] = []
    for name in ("cards", "milestones", "steps", "stats", "tiles"):
        for item in getattr(scene, name, []) or []:
            label = getattr(item, "title", None) or getattr(item, "value", None)
            detail = getattr(item, "text", None) or getattr(item, "label", None) or getattr(item, "subtitle", None)
            if label:
                rows.append(f"{label}: {detail}" if detail else label)
    if scene.type == "bullets":
        rows += [f"{item.text}: {item.sub}" if item.sub else item.text for item in scene.items]
    elif scene.type == "compare":
        heads = [column.title for column in scene.columns]
        rows.append(" | ".join(["", *heads]).strip(" |"))
        rows += [f"{row.label}: " + " | ".join(row.cells) for row in scene.rows]
    elif scene.type == "chart":
        rows += [f"{point.label}: {point.value:,.{scene.decimals}f}{scene.unit}" for point in scene.points]
        if scene.caption:
            rows.append(scene.caption)
    elif scene.type == "quote":
        rows.append(f"\u201c{scene.quote}\u201d")
        if scene.author:
            rows.append(" \u2014 " + ", ".join(part for part in (scene.author, scene.role) if part))
    elif scene.type == "code":
        rows += scene.code.splitlines()[:7]
    elif scene.type == "story" and scene.zoom is not None:
        zoom = scene.zoom
        if zoom.heading:
            rows.append(f"{zoom.tag}: {zoom.heading}" if zoom.tag else zoom.heading)
        rows += [f"  {item.title}: {item.text}" if item.text else f"  {item.title}" for item in zoom.items]
    for name in ("title_line2", "subtitle", "footer"):
        value = getattr(scene, name, None)
        if value:
            rows.append(value)
    return rows[:8]


def _slide_duration(project: Project, scene) -> float:
    """Estimate slide end time so PPTX captures show completed line-clock animations."""
    if getattr(scene, "duration_sec", None):
        return max(float(scene.duration_sec), 2.0)
    _, _, tail = spacing(project, scene)
    if getattr(scene, "line_starts", None) and getattr(scene, "line_durations", None):
        return max(lines_end(scene) + tail, 2.0)
    if uses_lines(project, scene):
        starts, durations = estimated_lines(project, scene)
        if starts:
            return max(starts[-1] + durations[-1] + tail, 2.0)
    return 6.0


def _build_page_slide(project: Project, scene, render_visuals: bool, tmp_dir: Path, media_counter: list[int]) -> _SlideSpec:
    """Hero and slide scenes: a picture of the final state, full bleed, or a text card without Chromium."""
    pal = _theme_palette(project, scene)
    slide = _SlideSpec(bg_hex=pal["bg"], notes=scene.narration_script or "")
    duration = _slide_duration(project, scene)
    if render_visuals and chromium_executable() and scene.type != "multi_clip":
        from demo_studio_mcp.flow_renderer import render_slide_html

        stamp = max(0.1, duration - (getattr(scene, "fade_out_sec", 0) or 0) - 0.2)
        html = render_slide_html(project, scene, duration, tmp_dir / scene.scene_id)
        png = tmp_dir / f"{scene.scene_id}-page.png"
        width, height = project.settings.resolution
        capture_html_png(html, png, width, height, stamp)
        _add_image_fitted(slide, 2, png, 0, 0, _px(1920), _px(1080), media_counter)
        return slide
    sid = _header(slide, pal, scene.type.replace("_", " ").upper(), scene.title, getattr(scene, "subtitle", None) or "")
    poster = tmp_dir / f"{scene.scene_id}-poster.png"
    segments = getattr(scene, "segments", None)
    if render_visuals and segments:
        source = Path(project.folder) / (segments[0].video_path or scene.video_path)
        if _extract_poster(source, poster, segments[0].start_sec + 0.5):
            _add_image_fitted(slide, sid, poster, _px(110), _px(250), _px(1700), _px(750), media_counter)
            return slide
    for index, row in enumerate(_page_text(scene)):
        slide.shapes_xml.append(
            _text_xml(sid, _px(110), _px(270 + index * 92), _px(1700), _px(76), [(row, 16, pal["text"], False)],
                      anchor="ctr", fill_hex=pal["card"], line_hex=pal["line"], preset="roundRect", pad_lr=160000)
        )
        sid += 1
    return slide


def export_presentation(
    project: Project,
    output_path: Path,
    *,
    flow_mode: Literal["overview", "step_by_step"] = "overview",
    include_agenda: bool = True,
    include_notes: bool = True,
    render_visuals: bool = True,
) -> dict[str, str | int]:
    """Generate a themed widescreen .pptx presentation from the project's storyboard."""
    if not project.scenes:
        raise RuntimeError("the project has no scenes")
    tmp_dir = Path(tempfile.mkdtemp(prefix="demo-studio-pptx-"))
    media_counter = [0]
    slides: list[_SlideSpec] = []
    try:
        agenda_inserted = False
        for index, scene in enumerate(project.scenes):
            if isinstance(scene, TitleScene):
                slides.append(_build_title_slide(project, scene))
                if include_agenda and not agenda_inserted and scene.style == "intro" and len(project.scenes) > 1:
                    slides.append(_build_agenda_slide(project))
                    agenda_inserted = True
            else:
                if include_agenda and not agenda_inserted and index == 0 and len(project.scenes) > 1:
                    slides.append(_build_agenda_slide(project))
                    agenda_inserted = True
                if isinstance(scene, SummaryScene):
                    slides.append(_build_summary_slide(project, scene))
                elif isinstance(scene, FlowScene):
                    slides.extend(_build_flow_slides(project, scene, flow_mode, render_visuals, tmp_dir, media_counter))
                elif isinstance(scene, ScreenshotScene):
                    slides.append(_build_screenshot_slide(project, scene, render_visuals, tmp_dir, media_counter))
                elif isinstance(scene, (WebRecordingScene, VideoClipScene)):
                    slides.append(_build_media_slide(project, scene, render_visuals, tmp_dir, media_counter))
                else:
                    slides.append(_build_page_slide(project, scene, render_visuals, tmp_dir, media_counter))

        if not include_notes:
            for s in slides:
                s.notes = ""

        output_path.parent.mkdir(parents=True, exist_ok=True)
        _write_pptx_zip(output_path, slides)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    return {"pptx": str(output_path), "slide_count": len(slides), "media_count": media_counter[0]}


def _write_pptx_zip(dest: Path, slides: list[_SlideSpec]) -> None:
    has_notes = any(s.notes.strip() for s in slides)
    media_exts = {m.ext for s in slides for m in s.media}

    ct_lines = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        f'<Types xmlns="{_NS_CT}">',
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
        '<Default Extension="xml" ContentType="application/xml"/>',
    ]
    for ext in sorted(media_exts):
        mime = "image/jpeg" if ext in ("jpg", "jpeg") else "image/png"
        ct_lines.append(f'<Default Extension="{ext}" ContentType="{mime}"/>')
    ct_lines.extend([
        '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>',
        '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>',
        '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>',
        '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>',
    ])
    if has_notes:
        ct_lines.append(
            '<Override PartName="/ppt/notesMasters/notesMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"/>'
        )
    for i, slide in enumerate(slides, start=1):
        ct_lines.append(
            f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
        )
        if slide.notes.strip():
            ct_lines.append(
                f'<Override PartName="/ppt/notesSlides/notesSlide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>'
            )
    ct_lines.append("</Types>")

    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{_NS_REL}">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
        "</Relationships>"
    )

    pres_rels = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        f'<Relationships xmlns="{_NS_REL}">',
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>',
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="theme/theme1.xml"/>',
    ]
    if has_notes:
        pres_rels.append(
            '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster" Target="notesMasters/notesMaster1.xml"/>'
        )
    sld_ids = []
    for i in range(1, len(slides) + 1):
        rid = f"rIdSld{i}"
        pres_rels.append(
            f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>'
        )
        sld_ids.append(f'<p:sldId id="{255 + i}" r:id="{rid}"/>')
    pres_rels.append("</Relationships>")

    notes_master_ref = '<p:notesMasterIdLst><p:notesMasterId r:id="rId3"/></p:notesMasterIdLst>' if has_notes else ""
    presentation_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:presentation xmlns:a="{_NS_A}" xmlns:r="{_NS_R}" xmlns:p="{_NS_P}">'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        f'{notes_master_ref}'
        f'<p:sldIdLst>{"".join(sld_ids)}</p:sldIdLst>'
        f'<p:sldSz cx="{SLIDE_W}" cy="{SLIDE_H}"/><p:notesSz cx="6858000" cy="9144000"/>'
        "</p:presentation>"
    )

    slide_master_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:sldMaster xmlns:a="{_NS_A}" xmlns:r="{_NS_R}" xmlns:p="{_NS_P}">'
        '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
        '</p:spTree></p:cSld>'
        '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
        'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
        "</p:sldMaster>"
    )
    slide_master_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{_NS_REL}">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'
        "</Relationships>"
    )
    slide_layout_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:sldLayout xmlns:a="{_NS_A}" xmlns:r="{_NS_R}" xmlns:p="{_NS_P}" type="blank">'
        '<p:cSld name="Blank"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
        '</p:spTree></p:cSld>'
        '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>'
        "</p:sldLayout>"
    )
    slide_layout_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{_NS_REL}">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>'
        "</Relationships>"
    )

    notes_master_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<p:notesMaster xmlns:a="{_NS_A}" xmlns:r="{_NS_R}" xmlns:p="{_NS_P}">'
        '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
        '</p:spTree></p:cSld>'
        '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
        'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        "</p:notesMaster>"
    )
    notes_master_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{_NS_REL}">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'
        "</Relationships>"
    )

    theme_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<a:theme xmlns:a="{_NS_A}" name="DemoStudioTheme">'
        '<a:themeElements><a:clrScheme name="DemoStudio">'
        '<a:dk1><a:srgbClr val="0F172A"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>'
        '<a:dk2><a:srgbClr val="1E293B"/></a:dk2><a:lt2><a:srgbClr val="F8FAFC"/></a:lt2>'
        '<a:accent1><a:srgbClr val="6366F1"/></a:accent1><a:accent2><a:srgbClr val="22D3EE"/></a:accent2>'
        '<a:accent3><a:srgbClr val="22C55E"/></a:accent3><a:accent4><a:srgbClr val="F59E0B"/></a:accent4>'
        '<a:accent5><a:srgbClr val="EC4899"/></a:accent5><a:accent6><a:srgbClr val="8B5CF6"/></a:accent6>'
        '<a:hlink><a:srgbClr val="38BDF8"/></a:hlink><a:folHlink><a:srgbClr val="818CF8"/></a:folHlink>'
        '</a:clrScheme>'
        '<a:fontScheme name="DemoStudio">'
        '<a:majorFont><a:latin typeface="Segoe UI"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>'
        '<a:minorFont><a:latin typeface="Segoe UI"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont>'
        '</a:fontScheme>'
        '<a:fmtScheme name="DemoStudio"><a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
        '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>'
        '<a:lnStyleLst><a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
        '<a:ln w="19050"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
        '<a:ln w="25400"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>'
        '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle>'
        '<a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
        '<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
        '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst>'
        '</a:fmtScheme></a:themeElements></a:theme>'
    )

    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "\n".join(ct_lines))
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("ppt/_rels/presentation.xml.rels", "\n".join(pres_rels))
        zf.writestr("ppt/presentation.xml", presentation_xml)
        zf.writestr("ppt/slideMasters/slideMaster1.xml", slide_master_xml)
        zf.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", slide_master_rels)
        zf.writestr("ppt/slideLayouts/slideLayout1.xml", slide_layout_xml)
        zf.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", slide_layout_rels)
        zf.writestr("ppt/theme/theme1.xml", theme_xml)
        if has_notes:
            zf.writestr("ppt/notesMasters/notesMaster1.xml", notes_master_xml)
            zf.writestr("ppt/notesMasters/_rels/notesMaster1.xml.rels", notes_master_rels)

        for i, slide in enumerate(slides, start=1):
            slide_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                f'<p:sld xmlns:a="{_NS_A}" xmlns:r="{_NS_R}" xmlns:p="{_NS_P}">'
                '<p:cSld>'
                f'<p:bg><p:bgPr><a:solidFill><a:srgbClr val="{slide.bg_hex}"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
                '<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
                '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
                f'{"".join(slide.shapes_xml)}'
                '</p:spTree></p:cSld>'
                '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>'
                '</p:sld>'
            )
            s_rels = [
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
                f'<Relationships xmlns="{_NS_REL}">',
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>',
            ]
            for m in slide.media:
                s_rels.append(
                    f'<Relationship Id="{m.rel_id}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/{m.filename}"/>'
                )
                zf.writestr(f"ppt/media/{m.filename}", m.data)
            if slide.notes.strip():
                s_rels.append(
                    f'<Relationship Id="rIdNotes" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide{i}.xml"/>'
                )
                notes_xml = (
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    f'<p:notes xmlns:a="{_NS_A}" xmlns:r="{_NS_R}" xmlns:p="{_NS_P}">'
                    '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
                    '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
                    '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes"/><p:cNvSpPr txBox="1"/><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
                    '<p:spPr><a:xfrm><a:off x="685800" y="4572000"/><a:ext cx="5486400" cy="3657600"/></a:xfrm>'
                    '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                    f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="1200"/><a:t>{escape(slide.notes.strip())}</a:t></a:r></a:p></p:txBody>'
                    '</p:sp></p:spTree></p:cSld></p:notes>'
                )
                notes_rels = (
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    f'<Relationships xmlns="{_NS_REL}">'
                    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster" Target="../notesMasters/notesMaster1.xml"/>'
                    f'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="../slides/slide{i}.xml"/>'
                    '</Relationships>'
                )
                zf.writestr(f"ppt/notesSlides/notesSlide{i}.xml", notes_xml)
                zf.writestr(f"ppt/notesSlides/_rels/notesSlide{i}.xml.rels", notes_rels)
            s_rels.append("</Relationships>")
            zf.writestr(f"ppt/slides/slide{i}.xml", slide_xml)
            zf.writestr(f"ppt/slides/_rels/slide{i}.xml.rels", "\n".join(s_rels))
