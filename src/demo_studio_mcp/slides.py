"""
Slide scenes: hero, demo_split, story, timeline, process_kpi, tiles, and multi_clip.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Layouts are designed on a 1920-pixel-wide canvas (height follows the aspect
ratio) and scaled to the output. Every element time comes from an anchor on
the narration clock (narration.py). Video inside a slide (the app window of
demo_split, a hero background) is built by ffmpeg as an "underlay" of exactly
the scene length; the page is captured with a transparent hole over it.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

from markupsafe import Markup

from demo_studio_mcp.binaries import probe_media
from demo_studio_mcp.ffmpeg_composer import VIDEO_EXTS, require_ffmpeg, run_ffmpeg, zoom_crop_box
from demo_studio_mcp.models import COLOR_TOKENS, SLIDE_TYPES, Project, StepAt
from demo_studio_mcp.narration import anchor_time, line_clock
from demo_studio_mcp.themes import status_color

DESIGN_W = 1920
ICON_NAMES = (
    "user", "users", "chat", "doc", "history", "search", "checklist", "spark", "server", "shield", "lock",
    "check", "bolt", "robot", "headset", "calendar", "globe", "card", "code", "link", "layers", "cart",
    "cloud", "database", "chart", "gear", "rocket", "flag", "star", "target", "bell", "money", "phone",
    "mail", "api", "arrow", "clock", "grid", "trend-up", "trend-down", "box", "key",
    "cross", "half", "play", "eye", "heart", "home", "truck", "idea", "puzzle", "wrench", "trophy", "pin",
    "upload", "download", "refresh", "filter", "terminal", "brain", "quote",
)
ICON_ALIASES = {
    "person": "user", "people": "users", "shop": "cart", "sparkles": "spark", "sparkle": "spark",
    "document": "doc", "file": "doc", "settings": "gear", "dollar": "money", "message": "chat",
    "browser": "globe", "gateway": "shield", "function": "code", "queue": "layers", "cache": "bolt", "generic": "grid",
    "x": "cross", "close": "cross", "no": "cross", "yes": "check", "partial": "half", "video": "play", "view": "eye",
    "love": "heart", "house": "home", "delivery": "truck", "shipping": "truck", "lightbulb": "idea", "bulb": "idea",
    "integration": "puzzle", "plugin": "puzzle", "tool": "wrench", "tools": "wrench", "award": "trophy", "win": "trophy",
    "location": "pin", "map": "pin", "sync": "refresh", "cli": "terminal", "shell": "terminal", "ai": "brain",
    "ml": "brain", "mobile": "phone", "email": "mail", "growth": "trend-up", "security": "shield", "speed": "bolt",
}
CYCLE = ("accent", "primary", "success", "warning", "secondary", "danger")


def icon_name(name: str | None, fallback: str = "spark") -> str:
    value = (name or "").strip().lower()
    value = ICON_ALIASES.get(value, value)
    return value if value in ICON_NAMES else fallback


def unknown_icons(scene) -> list[str]:
    """Icon names in a slide scene that are not in the icon set (they are drawn as the fallback)."""
    names: list[str] = []
    for card in getattr(scene, "cards", []) or []:
        names.append(getattr(card, "icon", None))
        names += [item.icon for item in getattr(card, "items", []) or []]
    names += [step.icon for step in getattr(scene, "steps", []) or [] if hasattr(step, "icon")]
    names += [tile.icon for tile in getattr(scene, "tiles", []) or []]
    names += [chip.icon for chip in getattr(scene, "chips", []) or []]
    if scene.type in ("bullets", "compare"):
        names += [item.icon for item in getattr(scene, "items", None) or getattr(scene, "columns", None) or []]
    if scene.type == "story" and scene.zoom is not None:
        names += [item.icon for item in scene.zoom.items]
    badge = getattr(scene, "badge", None)
    if badge is not None:
        names.append(badge.icon)
    return sorted({name for name in names if name and icon_name(name, "") == ""})


def css_color(ref: str | None, fallback: str = "primary") -> str:
    value = ref or fallback
    return f"var(--{value})" if value in COLOR_TOKENS else value


def chapter_label(project: Project, scene) -> str | None:
    """"01", "02", ... for slide scenes with chapter="auto". Consecutive slides with the same title share a number."""
    if scene.type not in SLIDE_TYPES or scene.chapter is None:
        return None
    if scene.chapter != "auto":
        return scene.chapter or None
    number, previous = 0, None
    for item in project.scenes:
        if item.type not in SLIDE_TYPES or item.chapter is None:
            continue
        if item.chapter != "auto":
            if item.chapter.isdigit():
                number, previous = int(item.chapter), item.title
            continue
        if item.title != previous:
            number += 1
            previous = item.title
        if item.scene_id == scene.scene_id:
            return f"{number:02d}"
    return None


class Clock:
    """Anchor resolution for one scene."""

    def __init__(self, project: Project, scene, duration: float):
        self.starts, self.durations = line_clock(project, scene, duration)
        self.duration = duration

    @property
    def lines(self) -> int:
        return len(self.starts)

    def line(self, index: int, frac: float = 0.0, offset: float = 0.0) -> float:
        if not self.starts:
            return max(0.0, min(self.duration, 0.6 + index * 2.0 + offset))
        index = max(0, min(index, len(self.starts) - 1))
        return max(0.0, min(self.duration, self.starts[index] + frac * self.durations[index] + offset))

    def at(self, anchor: StepAt | None, default: float) -> float:
        value = anchor_time(anchor, self.starts, self.durations, self.duration, default)
        return round(float(default if value is None else value), 3)

    def last(self) -> int:
        return max(0, self.lines - 1)


def design_size(project: Project) -> tuple[float, int]:
    width, height = project.settings.resolution
    k = width / DESIGN_W
    return k, round(height / k)


def narrow_zoom(project: Project) -> float:
    """Extra size for text laid out for a wide stage, so portrait and square videos stay readable on a phone."""
    width, height = project.settings.resolution
    ratio = height / width
    return 1.42 if ratio > 1.4 else (1.2 if ratio > 0.9 else 1.0)


def _even(value: float) -> int:
    return max(2, int(round(value / 2.0)) * 2)


# ---------------------------------------------------------------- per-scene data


def logo_room(project: Project, scene) -> tuple[str, int] | None:
    """Side and design-px width a top-corner logo takes from the slide header, or None when it is elsewhere or hidden."""
    logo = project.settings.logo
    if not logo or not logo.corner or not logo.position.startswith("top") or scene.corner_logo is False:
        return None
    file = Path(project.folder) / logo.path
    try:
        from PIL import Image

        with Image.open(file) as image:
            aspect = image.width / max(1, image.height)
    except (OSError, ValueError):
        return None
    width, height = project.settings.resolution
    k, _design_h = design_size(project)
    logo_h = max(8, int(height * logo.size) // 2 * 2)
    room = (round(min(width, height) * logo.margin) + logo_h * aspect) / k + 28
    return ("left" if logo.position.endswith("left") else "right"), round(max(96, room))


def header_data(project: Project, scene, kicker: str | None, chapter_chip: bool) -> dict[str, Any]:
    chapter = chapter_label(project, scene) if chapter_chip else None
    room = logo_room(project, scene)
    shift_left = room[1] - 96 if room and room[0] == "left" else 0
    kicker_right = room[1] if room and room[0] == "right" else 96
    return {
        "chapter": chapter, "title": scene.title, "subtitle": getattr(scene, "subtitle", None) or "", "kicker": kicker or "",
        "shift": shift_left, "kick_right": kicker_right, "zoom": narrow_zoom(project),
    }


def hero_data(project: Project, scene, duration: float, has_video: bool) -> dict[str, Any]:
    clock = Clock(project, scene, duration)
    k, design_h = design_size(project)
    center = scene.align == "center"
    if center:
        title_t = clock.at(scene.title_at, max(0.25, clock.line(0, offset=-0.2)))
        title2_t = clock.at(scene.title2_at, clock.line(0, 0.45))
        subtitle_t = clock.at(scene.subtitle_at, clock.line(1) if clock.lines > 1 else title2_t + 0.6)
        chip_line = (1, 0.4) if clock.lines > 1 else (0, 0.7)
    else:
        title_t = clock.at(scene.title_at, 0.55)
        title2_t = clock.at(scene.title2_at, 0.85)
        subtitle_t = clock.at(scene.subtitle_at, clock.line(1) if clock.lines > 1 else 1.4)
        chip_line = (min(2, clock.last()), 0.05) if clock.lines > 1 else (0, 0.6)
    chips_start = clock.line(*chip_line)
    chips = [
        {
            "text": chip.text,
            "color": css_color(chip.color, CYCLE[(index + 1) % len(CYCLE)]),
            "icon": icon_name(chip.icon) if chip.icon else None,
            "filled": chip.filled,
            "t": clock.at(chip.at, round(chips_start + 0.22 * index, 3)),
        }
        for index, chip in enumerate(scene.chips)
    ]
    badge = None
    if scene.badge is not None:
        badge = {
            "text": scene.badge.text,
            "color": css_color(scene.badge.color, "success"),
            "icon": icon_name(scene.badge.icon) if scene.badge.icon else None,
            "filled": scene.badge.filled,
            "t": clock.at(scene.badge.at, round(clock.line(chip_line[0], 0.62), 3)),
        }
    footer_t = clock.at(scene.footer_at, max(0.3, clock.line(clock.last(), offset=-0.1)))
    overlay = scene.overlay or ("center" if center else "left")
    brand = project.settings.logo
    logo_rel = (scene.logo_path or (brand.path if brand else None)) if scene.show_logo else None
    logo_file = Path(project.folder) / logo_rel if logo_rel else None
    events = [0.3, title_t, title2_t, subtitle_t, footer_t] + [chip["t"] for chip in chips] + ([badge["t"]] if badge else [])
    fade = scene.fade_out_sec
    return {
        "align": scene.align,
        "overlay": overlay if has_video or scene.background_path else "none",
        "kicker": scene.kicker if scene.kicker is not None else None,
        "title": scene.title,
        "title2": scene.title_line2 or "",
        "subtitle": scene.subtitle or "",
        "chips": chips,
        "badge": badge,
        "footer": scene.footer or "",
        "logo": logo_file.resolve().as_uri() if logo_file and logo_file.is_file() else None,
        "times": {"kicker": 0.3, "title": title_t, "title2": title2_t, "subtitle": subtitle_t, "footer": footer_t},
        "fade": {"start": round(duration - fade, 3), "dur": fade} if fade > 0 else None,
        "offset_y": round((design_h - 1080) / 2),
        "zoom": narrow_zoom(project),
        "static_from": round(max(events) + 1.0, 3) if not fade else None,
    }


def window_geometry(project: Project, scene) -> dict[str, Any]:
    """App window and card column of a demo_split, in design px; the video rect is rounded to even output pixels."""
    k, design_h = design_size(project)
    bar = 48
    portrait = design_h > 1300
    if portrait:
        win_w, win_x, win_y = 1728, 96, 210
        video_h = round(win_w * 794 / 941)
        card_x, card_y, card_w = 96, win_y + bar + video_h + 60, 1728
    else:
        win_w, video_h = 941, round(794 * design_h / 1080)
        win_x = 104 if scene.window_side == "left" else DESIGN_W - 104 - win_w
        win_y = 168
        card_x = 1128 if scene.window_side == "left" else 104
        card_y, card_w = 176, 690
    out = {
        "x": _even(win_x * k),
        "y": _even((win_y + bar) * k),
        "w": _even(win_w * k),
        "h": _even(video_h * k),
    }
    return {
        "win": {"x": out["x"] / k, "y": win_y, "w": out["w"] / k, "bar": out["y"] / k - win_y, "h": out["h"] / k},
        "video_out": out,
        "cards": {"x": card_x, "y": card_y, "w": card_w, "h": 176, "gap": 22},
        "portrait": portrait,
    }


def segment_starts(scene, clock: Clock, duration: float) -> list[float]:
    """When each clip segment starts on screen: its anchor, or 0.3 s before narration line k."""
    count = len(scene.segments)
    starts: list[float] = []
    for index, segment in enumerate(scene.segments):
        if index == 0:
            default = 0.0
        elif index < clock.lines:
            default = clock.line(index, offset=-0.3)
        else:
            default = duration * index / count
        value = 0.0 if index == 0 else clock.at(segment.at, default)
        if starts:
            value = max(value, starts[-1] + 0.5)
        starts.append(round(min(value, max(0.0, duration - 0.3)), 3))
    return starts


def demo_split_data(project: Project, scene, duration: float) -> dict[str, Any]:
    clock = Clock(project, scene, duration)
    geo = window_geometry(project, scene)
    k, _design_h = design_size(project)
    seg_starts = segment_starts(scene, clock, duration)
    cards = []
    for index, card in enumerate(scene.cards):
        if index < len(seg_starts):
            default = seg_starts[index] + (0.15 if index else 1.0)
        else:
            default = clock.line(min(index, clock.last()), offset=-0.15)
        cards.append(
            {
                "title": card.title,
                "text": card.text or "",
                "value": card.value or "",
                "value_color": css_color(card.value_color, "") if card.value_color else "",
                "icon": icon_name(card.icon),
                "color": css_color(card.color, CYCLE[index % len(CYCLE)]),
                "t": clock.at(card.at, round(default, 3)),
            }
        )
    for index, card in enumerate(cards):
        card["off"] = cards[index + 1]["t"] if index + 1 < len(cards) else duration + 1
    out = geo["video_out"]
    radius = 20 * k
    return {
        "geo": geo,
        "label": scene.window_label or scene.title,
        "status": scene.window_status or "",
        "cards": cards,
        "hole": {"x": out["x"], "y": out["y"], "w": out["w"], "h": out["h"], "r": [0, 0, radius, radius]},
        "reveal": [0.95, 0.4],
        "segments": seg_starts,
        "focus": focus_data(project, scene, seg_starts, duration, out, k, cards),
        "crossfade": scene.crossfade_sec if len(scene.segments) > 1 else 0.0,
    }


def _segment_region(project: Project, scene, segment, out_w: int, out_h: int) -> tuple[float, float, float, float]:
    """Source rectangle (x, y, w, h) that ends up filling the video area, as the underlay crops and covers it."""
    source = Path(project.folder) / (segment.video_path or scene.video_path)
    info = probe_media(source) if source.is_file() else {}
    size = (info["width"], info["height"]) if info.get("width") and info.get("height") else None
    if segment.crop is not None and size:
        w, h, x, y = (float(value) for value in zoom_crop_box(segment.crop.model_dump(), out_w, out_h, size))
        return x, y, w, h
    if segment.crop is not None:
        crop = segment.crop
        return float(crop.x), float(crop.y), float(crop.w), float(crop.h)
    if size:
        return 0.0, 0.0, float(size[0]), float(size[1])
    return 0.0, 0.0, float(out_w), float(out_h)


def focus_box(region: tuple[float, float, float, float], box, out_w: int, out_h: int, zoom_max: float) -> dict[str, list[float]]:
    """The focus box and the zoomed view, in video-area pixels. The zoom fits the box with 10% margin, up to zoom_max."""
    rx, ry, rw, rh = region
    scale = max(out_w / rw, out_h / rh)
    ox, oy = (rw * scale - out_w) / 2, (rh * scale - out_h) / 2
    x0, y0 = (box.x - rx) * scale - ox, (box.y - ry) * scale - oy
    x1, y1 = x0 + box.w * scale, y0 + box.h * scale
    bw, bh = max(1.0, x1 - x0), max(1.0, y1 - y0)
    zoom = max(1.0, min(0.9 * out_w / bw, 0.9 * out_h / bh, zoom_max))
    zw, zh = out_w / zoom, out_h / zoom
    cx = min(max((x0 + x1) / 2, zw / 2), out_w - zw / 2)
    cy = min(max((y0 + y1) / 2, zh / 2), out_h - zh / 2)
    return {"box": [x0, y0, x1, y1], "zoom": [cx - zw / 2, cy - zh / 2, zw, zh]}


def focus_data(project: Project, scene, seg_starts: list[float], duration: float, out: dict, k: float, cards: list) -> list[dict[str, Any]]:
    """Freeze, zoom and highlight per focused segment, in design px, with the still frame's file name."""
    rows = []
    for index, segment in enumerate(scene.segments):
        focus = segment.focus
        if focus is None or index >= len(seg_starts):
            continue
        start = seg_starts[index]
        end = seg_starts[index + 1] if index + 1 < len(seg_starts) else duration + 1
        freeze = round(start + focus.at_frac * (min(end, duration) - start), 3)
        geo = focus_box(_segment_region(project, scene, segment, out["w"], out["h"]), focus.box, out["w"], out["h"], focus.zoom_max)
        fallback = cards[index]["color"] if index < len(cards) else css_color(None, CYCLE[index % len(CYCLE)])
        key = json.dumps([segment.model_dump(mode="json"), freeze, out, round(duration, 3)], sort_keys=True)
        rows.append(
            {
                "segment": index,
                "t": freeze,
                "end": round(end, 3),
                "zs": focus.zoom_sec,
                "box": [round(value / k, 2) for value in geo["box"]],
                "zoom": [round(value / k, 2) for value in geo["zoom"]],
                "color": css_color(focus.color, "") if focus.color else fallback,
                "src": f"focus-{hashlib.sha256(key.encode('utf-8')).hexdigest()[:12]}.png",
            }
        )
    return rows


def tiles_data(project: Project, scene, duration: float) -> dict[str, Any]:
    clock = Clock(project, scene, duration)
    _k, design_h = design_size(project)
    count = len(scene.tiles)
    columns = scene.columns or (2 if count in (2, 4) else 3)
    rows = math.ceil(count / columns)
    gap_x, gap_y = 80, 50
    width = (1680 - (columns - 1) * gap_x) / columns
    # One wide card per row has room for larger text on narrow videos; two or more columns do not.
    zoom = {1.42: 1.7, 1.2: 1.3}.get(narrow_zoom(project), 1.0) if columns == 1 else 1.0
    height = min(270 * min(zoom, 1.5), (design_h - 402 - (rows - 1) * gap_y) / rows)
    zoom = max(1.0, min(zoom, height / 200))
    top = round((design_h - (rows * height + (rows - 1) * gap_y)) / 2 + 17)
    skip = max(0, clock.lines - count)
    tiles = []
    for index, tile in enumerate(scene.tiles):
        line = min(index + skip, clock.last())
        tiles.append(
            {
                "title": tile.title,
                "text": tile.text or "",
                "icon": icon_name(tile.icon),
                "color": css_color(tile.color, ("accent", "primary", "warning", "success", "secondary", "danger")[index % 6]),
                "x": round(120 + (index % columns) * (width + gap_x)),
                "y": round(top + (index // columns) * (height + gap_y)),
                "w": round(width),
                "h": round(height),
                "in": round(0.35 + 0.18 * index, 3),
                "t": clock.at(tile.at, round(max(0.4, clock.line(line, offset=-0.15)), 3)),
            }
        )
    for index, tile in enumerate(tiles):
        tile["off"] = tiles[index + 1]["t"] if index + 1 < len(tiles) else duration + 1
    return {"tiles": tiles, "zoom": round(zoom, 3)}


def story_data(project: Project, scene, duration: float) -> dict[str, Any]:
    clock = Clock(project, scene, duration)
    _k, design_h = design_size(project)
    cy = 575 + round((design_h - 1080) / 2)
    sizes = []
    for card in scene.cards:
        if card.items:
            height = 140 + 96 * len(card.items) + (70 if card.badge else 0) + 14
            sizes.append([420, max(300, height)])
        else:
            sizes.append([300, 210 + (64 if card.badge else 0)])
    span = DESIGN_W - 2 * 96
    total_w = sum(size[0] for size in sizes)
    count = len(sizes)
    gap = (span - total_w) / (count - 1) if count > 1 else 0
    if count > 1 and gap < 110:
        scale = (span - 110 * (count - 1)) / total_w
        for size in sizes:
            size[0] = round(size[0] * scale)
        gap = 110
    x = 96 if count > 1 else (DESIGN_W - sizes[0][0]) / 2
    boxes: dict[str, dict[str, Any]] = {}
    cards = []
    first_line = clock.line(0)
    for index, (card, (width, height)) in enumerate(zip(scene.cards, sizes)):
        box = {"x": round(x), "y": round(cy - height / 2), "w": width, "h": height}
        boxes[card.id] = box
        color = css_color(card.color, CYCLE[index % len(CYCLE)])
        cards.append(
            {
                "id": card.id,
                "title": card.title,
                "subtitle": card.subtitle or "",
                "icon": icon_name(card.icon or ("user" if index == 0 else "spark")),
                "color": color,
                "items": [
                    {
                        "text": item.text,
                        "icon": icon_name(item.icon or "robot"),
                        "color": css_color(item.color) if item.color else None,
                        "tag": item.tag or "",
                        "muted": item.muted,
                    }
                    for item in card.items
                ],
                "badge": (
                    {"text": card.badge.text, "color": css_color(card.badge.color, "success"), "icon": icon_name(card.badge.icon) if card.badge.icon else None}
                    if card.badge
                    else None
                ),
                "big": bool(card.items),
                "box": box,
                "t": clock.at(card.at, round(first_line + 0.25 * index, 3)),
            }
        )
        x += width + gap
    order = [card.id for card in scene.cards]
    lanes = []
    for link in scene.links:
        left, right = sorted((link.from_card, link.to), key=order.index)
        a, b = boxes[left], boxes[right]
        forward = order.index(link.from_card) < order.index(link.to)
        appear = max(next(c["t"] for c in cards if c["id"] == left), next(c["t"] for c in cards if c["id"] == right))
        lanes.append(
            {
                "id": link.id,
                "x0": a["x"] + a["w"] + 8,
                "x1": b["x"] - 8,
                "yq": cy - 28,
                "ya": cy + 28,
                "top": min(a["y"], b["y"]),
                "forward": forward,
                "response": link.response,
                "t": appear,
            }
        )
    lane_by_id = {lane["id"]: lane for lane in lanes}
    step_times = [clock.at(step.at, 0.0) for step in scene.steps]
    order_steps = sorted(range(len(scene.steps)), key=lambda index: step_times[index])
    focus: dict[str, list[list[float]]] = {card.id: [] for card in scene.cards}
    thinking: list[dict[str, Any]] = []
    shown: dict[str, list[list[float]]] = {}
    dots: list[dict[str, Any]] = []
    counters: dict[str, list[float]] = {counter.id: [] for counter in scene.counters}
    current: list[str] = []
    current_from = 0.0
    for rank, index in enumerate(order_steps):
        step = scene.steps[index]
        t = step_times[index]
        following = [step_times[i] for i in order_steps[rank + 1 :]]
        next_t = following[0] if following else duration
        if step.focus is not None:
            for card_id in current:
                focus[card_id].append([current_from, t])
            current, current_from = list(step.focus), t
        if step.thinking:
            thinking.append({"card": step.thinking, "t0": t, "t1": next_t})
        for element in step.show:
            shown.setdefault(element, []).append([t, duration + 1])
        for element in step.hide:
            for window in shown.get(element, []):
                if window[1] > t:
                    window[1] = t
        for burst in step.send:
            for n in range(burst.count):
                start = round(t + burst.delay_sec + n * burst.interval_sec, 3)
                dots.append(
                    {
                        "lane": burst.link,
                        "dir": burst.direction,
                        "t0": start,
                        "d": burst.travel_sec,
                        "color": css_color(burst.color, "accent" if burst.direction == "request" else "success"),
                    }
                )
                if burst.counter:
                    counters[burst.counter].append(start)
    for card_id in current:
        focus[card_id].append([current_from, duration + 1])
    counter_data = []
    for counter in scene.counters:
        times = sorted(counters[counter.id])
        lane = lane_by_id[counter.link]
        windows = shown.get(counter.id) or ([[times[0] - 0.1, duration + 1]] if times else [])
        counter_data.append(
            {
                "id": counter.id,
                "template": counter.template,
                "final": counter.final_text or "",
                "times": times,
                "done": (times[-1] + 0.6) if times else None,
                "x": (lane["x0"] + lane["x1"]) / 2,
                "y": min(cy - 153, lane["top"] - 44),
                "color": css_color(counter.color, "secondary"),
                "windows": windows,
            }
        )
    bubbles = []
    for bubble in scene.bubbles:
        box = boxes[bubble.card]
        above = bubble.position == "above"
        bubbles.append(
            {
                "id": bubble.id,
                "text": bubble.text,
                "x": box["x"] + box["w"] / 2,
                "y": box["y"] - 30 if above else box["y"] + box["h"] + 30,
                "above": above,
                "color": css_color(bubble.color, "accent"),
                "windows": shown.get(bubble.id, []),
            }
        )
    banner_windows = shown.get("banner") or ([[clock.line(clock.last(), offset=0.2), duration + 1]] if scene.banner else [])
    banner = {
        "items": [{"text": chip.text, "color": css_color(chip.color, CYCLE[n % len(CYCLE)])} for n, chip in enumerate(scene.banner)],
        "y": cy + 347,
        "windows": banner_windows,
    }
    zoom = story_zoom(clock, scene, boxes, step_times, design_h, cy, duration)
    if zoom:
        focus[scene.zoom.card].append([zoom["t"], zoom["out"] if zoom["out"] is not None else duration + 1])
    return {
        "cards": cards,
        "lanes": lanes,
        "dots": dots,
        "focus": focus,
        "thinking": thinking,
        "counters": counter_data,
        "bubbles": bubbles,
        "banner": banner,
        "zoom": zoom,
    }


ZOOM_SEC = 0.9
ZOOM_ITEM_CYCLE = ("primary", "accent", "secondary", "success")


def story_zoom(clock: Clock, scene, boxes: dict[str, dict[str, Any]], step_times: list[float], design_h: int, cy: float, duration: float) -> dict[str, Any] | None:
    """Camera transform into the zoom card (design px, origin top-left) and the detail panel beside it."""
    zoom = scene.zoom
    if zoom is None:
        return None
    box = boxes[zoom.card]
    count = len(zoom.items)
    card_cx, card_cy = box["x"] + box["w"] / 2, box["y"] + box["h"] / 2
    side = zoom.side if zoom.side != "auto" else ("left" if card_cx > DESIGN_W * 0.6 else "right")
    scale = min(zoom.scale, (design_h - 260) / box["h"], 820 / box["w"])
    scale = max(1.0, scale)
    target_x = 560 if side == "right" else DESIGN_W - 560
    shift = (design_h - 1080) / 2
    if clock.lines >= count + 1:
        start = clock.line(clock.lines - count - 1, offset=-0.1)
    else:
        start = duration * 0.45
    start = max(start, (max(step_times) + 1.2) if step_times else 0.6)
    t = clock.at(zoom.at, round(min(start, max(0.6, duration - 1.5)), 3))
    out = clock.at(zoom.out_at, None) if zoom.out_at else None
    end = out if out is not None else duration
    items = []
    first = t + ZOOM_SEC + 0.2
    for index, item in enumerate(zoom.items):
        line = clock.lines - count + index
        if clock.lines >= count + 1 and clock.line(line, offset=-0.15) >= first + 0.3 * index:
            default = clock.line(line, offset=-0.15)
        else:
            span = max(0.0, end - 1.2 - first)
            default = first + (span * index / (count - 1) if count > 1 else 0.0)
        items.append({
            "title": item.title,
            "text": item.text or "",
            "icon": icon_name(item.icon or "spark"),
            "color": css_color(item.color, ZOOM_ITEM_CYCLE[index % len(ZOOM_ITEM_CYCLE)]),
            "t": clock.at(item.at, round(default, 3)),
        })
    for index, item in enumerate(items):
        item["off"] = items[index + 1]["t"] if index + 1 < len(items) else end + 1
    panel_x = 1010 if side == "right" else 90
    return {
        "card": zoom.card,
        "t": t,
        "out": out,
        "dur": ZOOM_SEC,
        "scale": round(scale, 4),
        "tx": round(target_x - scale * card_cx, 2),
        "ty": round(cy - scale * card_cy, 2),
        "side": side,
        "tag": zoom.tag or "",
        "heading": zoom.heading or "",
        "items": items,
        "panel": {"x": panel_x, "w": 820, "top": round(236 + shift), "item_top": round(336 + shift), "item_h": 132, "item_gap": 26},
    }


def timeline_data(project: Project, scene, duration: float, spec) -> dict[str, Any]:
    clock = Clock(project, scene, duration)
    _k, design_h = design_size(project)
    count = len(scene.milestones)
    line_y = 596 + round((design_h - 1080) / 2)
    left, right = 150, 1770
    first, last = 250, 1670
    xs = [round(first + (last - first) * index / max(1, count - 1)) for index in range(count)]
    times = []
    for index, milestone in enumerate(scene.milestones):
        if clock.lines >= count + 1:
            default = clock.line(index + 1)
        elif clock.lines > 1:
            default = clock.line(0) + (clock.line(clock.last()) - clock.line(0)) * index / max(1, count - 1) + 1.0
        else:
            default = 0.8 + index * max(0.6, (duration - 2) / count)
        times.append(clock.at(milestone.at, round(default, 3)))
    milestones = []
    card_w, card_h = 320, 200
    for index, milestone in enumerate(scene.milestones):
        token = milestone.color or status_color(spec, milestone.status) or CYCLE[index % len(CYCLE)]
        above = index % 2 == 0
        x = min(max(xs[index] - card_w / 2, 96), DESIGN_W - 96 - card_w)
        milestones.append(
            {
                "title": milestone.title,
                "text": milestone.text or "",
                "status": milestone.status or "",
                "color": css_color(token),
                "x": xs[index],
                "card_x": round(x),
                "card_y": line_y - 64 - card_h if above else line_y + 64,
                "above": above,
                "t": times[index],
                "until": times[index + 1] - 0.1 if index + 1 < count else duration + 1,
            }
        )
    today = None
    fill: list[list[float]] = []
    if scene.today is not None:
        whole = int(math.floor(scene.today))
        frac = scene.today - whole
        today_x = xs[whole] + (xs[min(whole + 1, count - 1)] - xs[whole]) * frac
        after = whole + 1 if frac > 0 else whole + 1
        today_t = clock.at(scene.today_at, (times[after] - 0.3) if after < count else times[-1] + 0.5)
        today = {"x": round(today_x), "label": scene.today_label, "t": today_t}
        cursor = left
        done = [index for index in range(count) if xs[index] <= today_x + 0.5]
        for position, index in enumerate(done):
            target = xs[index]
            if position == len(done) - 1:
                target = today_x
            fill.append([times[index], cursor, target, 0.6 if position < len(done) - 1 else 0.8])
            cursor = target
    return {"line_y": line_y, "left": left, "right": right, "milestones": milestones, "today": today, "fill": fill, "card": [card_w, card_h]}


def process_data(project: Project, scene, duration: float) -> dict[str, Any]:
    clock = Clock(project, scene, duration)
    _k, design_h = design_size(project)
    shift = round((design_h - 1080) / 2)
    steps, stats = scene.steps, scene.stats
    step_y = 244 + shift if stats else 420 + shift
    stat_y = 548 + shift if steps else 400 + shift
    n = len(steps)
    step_w = (1680 - (n - 1) * 120) / n if n else 0
    first_step_line = 1 if clock.lines > 2 else 0
    step_rows = []
    for index, step in enumerate(steps):
        default = clock.line(first_step_line, offset=-0.2 + 0.75 * index)
        t = clock.at(step.at, round(max(0.2, default), 3))
        step_rows.append(
            {
                "title": step.title,
                "text": step.text or "",
                "icon": icon_name(step.icon),
                "color": css_color(step.color, ("secondary", "primary", "success", "accent")[index % 4]),
                "x": round(120 + index * (step_w + 120)),
                "y": step_y,
                "w": round(step_w),
                "h": 200,
                "t": t,
                "glow": round(t + 0.5, 3) if step.highlight else None,
            }
        )
    arrows = [
        {"x0": a["x"] + a["w"] + 14, "x1": b["x"] - 14, "y": step_y + 100, "t": max(a["t"], b["t"]) + 0.6, "color": b["color"], "phase": index * 0.5}
        for index, (a, b) in enumerate(zip(step_rows, step_rows[1:]))
    ]
    m = len(stats)
    stat_w = (1680 - (m - 1) * 80) / m if m else 0
    stat_rows = []
    for index, stat in enumerate(stats):
        t = clock.at(stat.at, round(clock.line(clock.last(), 0.45 * index), 3))
        number = stat.value.split(" ", 1)
        count_to = None
        if stat.count_up and number and number[0].replace(".", "", 1).isdigit():
            count_to = float(number[0])
        stat_rows.append(
            {
                "value": stat.value,
                "label": stat.label,
                "color": css_color(stat.color, ("warning", "accent", "success")[index % 3]),
                "x": round(120 + index * (stat_w + 80)),
                "y": stat_y,
                "w": round(stat_w),
                "h": 280,
                "t": t,
                "blocks": [
                    {"optional": b >= stat.blocks - stat.blocks_optional, "t": round(t + 0.5 + 0.15 * b, 3)}
                    for b in range(stat.blocks)
                ],
                "block_label": stat.block_label,
                "count_to": count_to,
                "rest": number[1] if count_to is not None and len(number) > 1 else "",
            }
        )
    foot_t = clock.at(scene.footnote_at, round(clock.line(clock.last(), offset=0.3), 3))
    foot_y = (stat_y + 324) if stats else (step_y + 260)
    return {"steps": step_rows, "arrows": arrows, "stats": stat_rows, "footnote": scene.footnote or "", "foot_t": foot_t, "foot_y": foot_y}


# ---------------------------------------------------------------- video underlays


def _source_stamp(path: Path) -> list[Any]:
    stat = path.stat()
    return [path.name, stat.st_size, int(stat.st_mtime)]


def _segment_plan(project: Project, scene, starts: list[float], duration: float, width: int, height: int) -> list[dict[str, Any]]:
    folder = Path(project.folder)
    crossfade = scene.crossfade_sec if len(scene.segments) > 1 else 0.0
    plan = []
    for index, segment in enumerate(scene.segments):
        source = folder / (segment.video_path or scene.video_path)
        if not source.is_file():
            raise RuntimeError(f"segment {index}: source video is missing: {source}")
        info = probe_media(source)
        size = (info["width"], info["height"]) if info.get("width") and info.get("height") else None
        end = segment.end_sec
        if info.get("duration"):
            end = min(end, float(info["duration"]))
        length = max(0.1, end - segment.start_sec)
        slot_end = starts[index + 1] if index + 1 < len(starts) else duration
        slot = max(0.2, slot_end - starts[index]) + (crossfade if index + 1 < len(starts) else 0.0)
        crop = None
        if segment.crop is not None:
            crop = zoom_crop_box(segment.crop.model_dump(), width, height, size)
        part = {
            "source": source,
            "stamp": _source_stamp(source),
            "start": segment.start_sec,
            "length": round(length, 3),
            "slot": round(slot, 3),
            "fit": segment.fit,
            "crop": crop,
            "at": starts[index],
        }
        if segment.focus is not None:
            part["play"] = round(max(0.1, segment.focus.at_frac * (min(slot_end, duration) - starts[index])), 3)
        plan.append(part)
    return plan


def build_segments_graph(plan: list[dict[str, Any]], width: int, height: int, fps: int, crossfade: float, first_input: int = 0) -> str:
    """Filter graph turning segment inputs (one -ss/-t input each) into [seg]: cropped, retimed, crossfaded."""
    lines = []
    for index, part in enumerate(plan):
        if "play" in part:
            factor = part["play"] / part["length"]
        else:
            factor = part["slot"] / part["length"] if part["fit"] else 1.0
        chain = f"[{first_input + index}:v]trim=duration={part['length']:.3f},setpts=PTS-STARTPTS,setpts=PTS*{factor:.5f},fps={fps}"
        if part["crop"]:
            w, h, x, y = part["crop"]
            chain += f",crop={w}:{h}:{x}:{y}"
        chain += (
            f",scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1,format=yuv420p,"
            f"tpad=stop_mode=clone:stop_duration={part['slot']:.3f},trim=duration={part['slot']:.3f},setpts=PTS-STARTPTS,settb=AVTB"
        )
        lines.append(f"{chain}[s{index}]")
    if len(plan) == 1:
        lines.append("[s0]null[seg]")
    elif crossfade > 0:
        previous = "[s0]"
        for index in range(1, len(plan)):
            out = "[seg]" if index == len(plan) - 1 else f"[x{index}]"
            lines.append(f"{previous}[s{index}]xfade=transition=fade:duration={crossfade:.3f}:offset={plan[index]['at']:.3f}{out}")
            previous = out
    else:
        inputs = "".join(f"[s{index}]" for index in range(len(plan)))
        lines.append(f"{inputs}concat=n={len(plan)}:v=1:a=0[seg]")
    return ";\n".join(lines)


def _segment_inputs(plan: list[dict[str, Any]]) -> list[str]:
    args: list[str] = []
    for part in plan:
        args += ["-ss", f"{part['start']:.3f}", "-t", f"{part['length'] + 0.5:.3f}", "-i", str(part["source"])]
    return args


def _encode_underlay(inputs: list[str], graph: str, target: Path, duration: float, fps: int) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    script = target.with_suffix(".filter.txt")
    script.write_text(graph, encoding="utf-8")
    partial = target.with_name(target.stem + "-tmp.mp4")
    cmd = [require_ffmpeg(), "-y", *inputs, "-filter_complex_script", str(script), "-map", "[vout]",
           "-an", "-r", str(fps), "-t", f"{duration:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
           "-pix_fmt", "yuv420p", str(partial)]
    run_ffmpeg(cmd, target.with_name("underlay.log"), max(90, duration * 6 + 60))
    partial.replace(target)
    return target


def _focus_still(underlay: Path, target: Path, freeze: float, out: dict, fps: int) -> None:
    """The frozen frame of a focused segment, cut from the underlay so the page's zoom starts on identical pixels."""
    if target.is_file() and target.stat().st_size > 0:
        return
    stamp = freeze + 1.5 / fps
    cmd = [require_ffmpeg(), "-y", "-ss", f"{stamp:.3f}", "-i", str(underlay), "-frames:v", "1",
           "-vf", f"crop={out['w']}:{out['h']}:{out['x']}:{out['y']}", str(target)]
    run_ffmpeg(cmd, target.with_name("underlay.log"), 60)


def _underlay_path(folder: Path, key: dict[str, Any]) -> Path:
    digest = hashlib.sha256(json.dumps(key, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:12]
    return folder / f"underlay-{digest}.mp4"


def scene_underlay(project: Project, scene, duration: float, folder: Path) -> Path | None:
    """Full-frame video under the captured page, exactly duration long, or None when the scene has no video."""
    width, height = project.settings.resolution
    fps = project.settings.fps
    if scene.type == "demo_split":
        data = demo_split_data(project, scene, duration)
        out = data["geo"]["video_out"]
        plan = _segment_plan(project, scene, data["segments"], duration, out["w"], out["h"])
        crossfade = scene.crossfade_sec if len(plan) > 1 else 0.0
        key = {"kind": "split", "plan": plan, "out": out, "size": [width, height, fps], "d": duration, "x": crossfade}
        target = _underlay_path(folder, key)
        if not (target.is_file() and target.stat().st_size > 0):
            graph = build_segments_graph(plan, out["w"], out["h"], fps, crossfade)
            graph += (
                f";\ncolor=c=black:s={width}x{height}:r={fps}:d={duration + 1:.3f}[base];\n"
                f"[base][seg]overlay={out['x']}:{out['y']}:eof_action=repeat,trim=duration={duration:.3f},format=yuv420p[vout]"
            )
            _encode_underlay(_segment_inputs(plan), graph, target, duration, fps)
        for focus in data["focus"]:
            _focus_still(target, folder / focus["src"], focus["t"], out, fps)
        return target
    if scene.type == "multi_clip":
        clock = Clock(project, scene, duration)
        starts = segment_starts(scene, clock, duration)
        plan = _segment_plan(project, scene, starts, duration, width, height)
        crossfade = scene.crossfade_sec if len(plan) > 1 else 0.0
        key = {"kind": "multi", "plan": plan, "size": [width, height, fps], "d": duration, "x": crossfade}
        target = _underlay_path(folder, key)
        if target.is_file() and target.stat().st_size > 0:
            return target
        graph = build_segments_graph(plan, width, height, fps, crossfade)
        graph += f";\n[seg]tpad=stop_mode=clone:stop_duration={duration:.3f},trim=duration={duration:.3f},format=yuv420p[vout]"
        return _encode_underlay(_segment_inputs(plan), graph, target, duration, fps)
    if scene.type == "hero" and scene.background_path and Path(scene.background_path).suffix.lower() in VIDEO_EXTS:
        source = Path(project.folder) / scene.background_path
        if not source.is_file():
            return None
        total = probe_media(source).get("duration") or 0
        start = min(scene.video_start_sec, max(0.0, total - 0.5)) if total else scene.video_start_sec
        end = scene.video_end_sec if scene.video_end_sec is not None else None
        key = {"kind": "hero", "src": _source_stamp(source), "range": [start, end], "size": [width, height, fps], "d": duration}
        target = _underlay_path(folder, key)
        if target.is_file() and target.stat().st_size > 0:
            return target
        cover = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1"
        if end is not None and end > start:
            length = end - start
            inputs = ["-ss", f"{start:.3f}", "-t", f"{length + 0.3:.3f}", "-i", str(source)]
            graph = (
                f"[0:v]trim=duration={length:.3f},setpts=PTS-STARTPTS,setpts=PTS*{duration / length:.5f},fps={fps},{cover},"
                f"tpad=stop_mode=clone:stop_duration={duration:.3f},trim=duration={duration:.3f},format=yuv420p[vout]"
            )
        else:
            inputs = ["-stream_loop", "-1", "-ss", f"{start:.3f}", "-i", str(source)]
            graph = f"[0:v]fps={fps},{cover},trim=duration={duration:.3f},setpts=PTS-STARTPTS,format=yuv420p[vout]"
        return _encode_underlay(inputs, graph, target, duration, fps)
    return None


def render_payload(project: Project, scene, duration: float, has_video: bool, spec) -> dict[str, Any]:
    if scene.type == "hero":
        return hero_data(project, scene, duration, has_video)
    if scene.type == "demo_split":
        return demo_split_data(project, scene, duration)
    if scene.type == "story":
        return story_data(project, scene, duration)
    if scene.type == "timeline":
        return timeline_data(project, scene, duration, spec)
    if scene.type == "process_kpi":
        return process_data(project, scene, duration)
    if scene.type == "tiles":
        return tiles_data(project, scene, duration)
    from demo_studio_mcp.slides_generic import generic_payload

    data = generic_payload(project, scene, duration)
    if data is None:
        raise RuntimeError(f"{scene.type} has no slide template")
    return data


def json_markup(value: Any) -> Markup:
    return Markup(json.dumps(value).replace("</", "<\\/"))
