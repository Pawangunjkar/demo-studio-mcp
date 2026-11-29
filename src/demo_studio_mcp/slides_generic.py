"""
General-purpose slide layouts: bullets, compare, chart, quote, and code.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Same conventions as slides.py: every time comes from an anchor on the narration
clock and colours are theme tokens. Each layout works in a Frame: the 1920-wide
stage for 16:9, and a narrower virtual stage scaled up for square and portrait
output, where side-by-side parts (image, legend, notes) stack vertically.
"""

from __future__ import annotations

import html
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from markupsafe import Markup

from demo_studio_mcp.models import Project
from demo_studio_mcp.slides import CYCLE, DESIGN_W, Clock, css_color, design_size, icon_name

TOP = 190
BOTTOM_PAD = 90
MARGIN = 120
ITEM_CYCLE = ("accent", "primary", "success", "warning", "secondary")


@dataclass(frozen=True)
class Frame:
    """Content box in virtual px; the template scales the virtual stage (vw x vh) by s onto the design stage."""

    s: float
    vw: float
    vh: float
    left: float
    width: float
    top: float
    height: float

    @property
    def narrow(self) -> bool:
        return self.width < 1400

    def payload(self) -> dict[str, float]:
        return {"s": self.s, "vw": round(self.vw, 1), "vh": round(self.vh, 1)}


def frame_of(project: Project) -> Frame:
    width, height = project.settings.resolution
    ratio = height / width
    s = 1.5 if ratio > 1.4 else (1.25 if ratio > 0.9 else 1.0)
    _k, design_h = design_size(project)
    left = MARGIN / s
    return Frame(
        s=s, vw=DESIGN_W / s, vh=design_h / s, left=left, width=DESIGN_W / s - 2 * left,
        top=TOP / s, height=(design_h - TOP - BOTTOM_PAD) / s,
    )


def sequence_times(clock: Clock, anchors: list, offset: float = -0.15) -> list[float]:
    """Reveal times for len(anchors) items: one per narration line (the last lines, so earlier lines can
    introduce the slide), or spread evenly over the slide when there are fewer lines than items."""
    count = len(anchors)
    if clock.lines >= count:
        skip = clock.lines - count
        defaults = [max(0.4, clock.line(index + skip, offset=offset)) for index in range(count)]
    else:
        start = max(0.4, clock.line(0, offset=offset) if clock.lines else 0.6)
        end = max(clock.line(clock.last(), frac=0.85) if clock.lines else 0.0, clock.duration - 1.8)
        step = max(0.35, (end - start) / (count - 1)) if count > 1 else 0.0
        defaults = [start + index * step for index in range(count)]
    return [clock.at(anchor, round(min(value, max(0.4, clock.duration - 0.6)), 3)) for anchor, value in zip(anchors, defaults)]


def typing_default(scene) -> float:
    return min(8.0, max(1.2, len(scene.code) * 0.022))


def reveal_minimum(scene) -> float:
    """Shortest length that lets every item of a general-purpose slide come in and settle."""
    if scene.type == "bullets":
        return 2.5 + 0.9 * len(scene.items)
    if scene.type == "compare":
        return 3.0 + 0.9 * len(scene.rows)
    if scene.type == "chart":
        return 3.0 + 0.8 * len(scene.points)
    if scene.type == "quote":
        return 3.0 + 0.12 * len(scene.quote.split())
    if scene.type == "code":
        typing = (scene.typing_sec or typing_default(scene)) if scene.typing else 0.0
        return 2.0 + typing + 1.6 * len(scene.steps)
    return 0.0


def _with_offs(rows: list[dict[str, Any]], duration: float) -> None:
    for index, row in enumerate(rows):
        row["off"] = rows[index + 1]["t"] if index + 1 < len(rows) else duration + 1


def image_uri(project: Project, path: str | None) -> str | None:
    if not path:
        return None
    file = Path(project.folder) / path
    return file.resolve().as_uri() if file.is_file() else None


# ---------------------------------------------------------------- bullets


def bullets_data(project: Project, scene, duration: float) -> dict[str, Any]:
    clock = Clock(project, scene, duration)
    f = frame_of(project)
    count = len(scene.items)
    times = sequence_times(clock, [item.at for item in scene.items])
    picture = image_uri(project, scene.image_path)
    x0, width, height = f.left, f.width, f.height
    image = None
    stacked = bool(picture) and f.narrow
    if picture and not stacked:
        width = round(f.width * 0.51)
        image_w = f.width - width - 60
        image_h = min(height, round(image_w * 0.75))
        if scene.image_side == "left":
            image_x, x0 = f.left, f.left + image_w + 60
        else:
            image_x = f.left + width + 60
        image = {"src": picture, "x": round(image_x), "y": round(f.top + (height - image_h) / 2), "w": round(image_w), "h": image_h, "t": 0.4}
    elif stacked:
        image_h = round(min(f.width * 0.6, f.height * 0.4))
        image = {"src": picture, "x": round(f.left), "w": round(f.width), "h": image_h, "t": 0.4}
        height = f.height - image_h - 60
    boxes = []
    if scene.style == "cards":
        if f.narrow:
            columns = 1 if count <= 3 else 2
        else:
            columns = count if count <= 3 else (2 if count == 4 or (picture and count <= 6) else 3)
        lines = math.ceil(count / columns)
        gap = 40
        card_w = (width - (columns - 1) * gap) / columns
        card_h = min(300, (height - (lines - 1) * gap) / lines)
        block = lines * card_h + (lines - 1) * gap
        for index in range(count):
            boxes.append({"x": round(x0 + (index % columns) * (card_w + gap)), "dy": (index // columns) * (card_h + gap), "w": round(card_w), "h": round(card_h)})
        size = 34 if columns < 3 else 30
    else:
        row_h = min(170 if any(item.sub for item in scene.items) else 150, height / count)
        size = 44 if count <= 3 else (40 if count <= 5 else 34)
        block = row_h * count
        boxes = [{"x": round(x0), "dy": index * row_h, "w": round(width), "h": round(row_h)} for index in range(count)]
    if stacked:
        y_start = f.top + (f.height - (image["h"] + 60 + block)) / 2
        image["y"] = round(y_start)
        y0 = y_start + image["h"] + 60
    else:
        y0 = f.top + (height - block) / 2
    items = []
    for index, (item, box, t) in enumerate(zip(scene.items, boxes, times)):
        items.append({
            "x": box["x"], "y": round(y0 + box["dy"]), "w": box["w"], "h": box["h"],
            "text": item.text,
            "sub": item.sub or "",
            "icon": icon_name(item.icon) if item.icon else None,
            "color": css_color(item.color, ITEM_CYCLE[index % len(ITEM_CYCLE)]),
            "num": f"{index + 1:02d}" if scene.style == "numbered" else "",
            "t": t,
        })
    _with_offs(items, duration)
    return {"frame": f.payload(), "style": scene.style, "items": items, "image": image, "size": size, "dim": scene.dim_previous}


# ---------------------------------------------------------------- compare

MARKS = {"yes": "check", "no": "cross", "partial": "half", "✓": "check", "✗": "cross", "x": "cross"}


def compare_data(project: Project, scene, duration: float) -> dict[str, Any]:
    clock = Clock(project, scene, duration)
    f = frame_of(project)
    count = len(scene.columns)
    label_w = round(f.width * 0.27)
    gap = 30
    col_w = (f.width - label_w - gap * count) / count
    head_h = 150
    row_h = min(100, (f.height - head_h - 20) / len(scene.rows))
    table_h = head_h + 20 + row_h * len(scene.rows)
    y0 = f.top + (f.height - table_h) / 2
    defaults = ("muted", "primary", "accent") if count == 3 else ("muted", "primary")
    columns = []
    for index, column in enumerate(scene.columns):
        columns.append({
            "title": column.title,
            "subtitle": column.subtitle or "",
            "icon": icon_name(column.icon) if column.icon else None,
            "color": css_color(column.color, defaults[index]),
            "x": round(f.left + label_w + gap + index * (col_w + gap)),
            "w": round(col_w),
            "t": round(0.35 + 0.18 * index, 3),
        })
    times = sequence_times(clock, [row.at for row in scene.rows])
    rows = []
    for index, (row, t) in enumerate(zip(scene.rows, times)):
        cells = []
        for value in row.cells:
            mark = MARKS.get(value.strip().lower())
            cells.append({"mark": mark, "text": "" if mark else value})
        rows.append({"label": row.label, "cells": cells, "y": round(y0 + head_h + 20 + index * row_h), "t": t})
    win = scene.highlight
    win_t = round(min(duration - 0.4, (times[-1] if times else 1.0) + 0.9), 3) if win is not None else None
    return {
        "frame": f.payload(), "columns": columns, "rows": rows, "label_x": round(f.left), "label_w": label_w,
        "width": round(f.width), "y0": round(y0), "head_h": head_h, "row_h": round(row_h), "table_h": round(table_h),
        "highlight": win, "highlight_t": win_t,
    }


# ---------------------------------------------------------------- chart


def format_value(value: float, unit: str, position: str, decimals: int) -> str:
    text = f"{value:,.{decimals}f}"
    if not unit:
        return text
    return f"{unit}{text}" if position == "prefix" else f"{text}{'' if unit in ('%', 'x', '×') else ' '}{unit}"


def nice_max(value: float) -> float:
    if value <= 0:
        return 1.0
    magnitude = 10 ** math.floor(math.log10(value))
    for step in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if step * magnitude >= value:
            return step * magnitude
    return 10 * magnitude


def chart_data(project: Project, scene, duration: float) -> dict[str, Any]:
    clock = Clock(project, scene, duration)
    f = frame_of(project)
    left, width = f.left, f.width
    values = [point.value for point in scene.points]
    times = sequence_times(clock, [point.at for point in scene.points])
    caption_h = 70 if scene.caption else 0
    plot_h = min(f.height - caption_h, 1000)
    count = len(scene.points)
    hi = scene.max_value or nice_max(max(max(values), 0) * 1.08)
    lo = -nice_max(-min(values) * 1.08) if min(values) < 0 else 0.0
    points = []
    for index, (point, t) in enumerate(zip(scene.points, times)):
        points.append({
            "label": point.label,
            "value": point.value,
            "text": format_value(point.value, scene.unit, scene.unit_position, scene.decimals),
            "color": css_color(point.color, "primary" if scene.kind != "donut" else CYCLE[index % len(CYCLE)]),
            "t": t,
        })
    geo: dict[str, Any] = {"kind": scene.kind}
    if scene.kind == "donut" and f.narrow:
        radius = min(300, width / 2 - 60)
        legend_row = 84
        plot_h = min(f.height - caption_h, 2 * radius + 90 + legend_row * count)
    top = f.top + (f.height - caption_h - plot_h) / 2
    if scene.kind in ("column", "line"):
        x0, x1 = left + 80, left + width - 40
        y_top, y_bot = top + 70, top + plot_h - 70
        zero = y_bot - (0 - lo) / (hi - lo) * (y_bot - y_top)
        slot = (x1 - x0) / count
        bar_w = min(150, slot * 0.58)
        for index, point in enumerate(points):
            y = y_bot - (point["value"] - lo) / (hi - lo) * (y_bot - y_top)
            point.update({"cx": round(x0 + slot * (index + 0.5), 1), "y": round(y, 1), "w": round(bar_w, 1)})
        geo.update({"x0": round(x0, 1), "x1": round(x1, 1), "y_top": round(y_top, 1), "y_bot": round(y_bot, 1), "zero": round(zero, 1),
                    "grid": [round(y_bot - frac * (y_bot - y_top), 1) for frac in (0.25, 0.5, 0.75, 1.0)]})
    elif scene.kind == "bar":
        label_w = round(width * 0.23)
        x0, x1 = left + label_w + 30, left + width - 200
        row = min(110, plot_h / count)
        y0 = top + (plot_h - row * count) / 2
        zero = x0 + (0 - lo) / (hi - lo) * (x1 - x0)
        for index, point in enumerate(points):
            x = x0 + (point["value"] - lo) / (hi - lo) * (x1 - x0)
            point.update({"y": round(y0 + index * row + row * 0.18, 1), "h": round(row * 0.64, 1), "x": round(x, 1)})
        geo.update({"label_x": round(left), "label_w": label_w, "x0": round(x0, 1), "x1": round(x1, 1), "zero": round(zero, 1), "row": round(row, 1)})
    else:
        total = sum(values) or 1.0
        start = 0.0
        for point in points:
            share = point["value"] / total
            point.update({"from": round(start, 5), "share": round(share, 5), "pct": f"{share * 100:.0f}%"})
            start += share
        legend_w = min(720, round(width))
        if f.narrow:
            cx, cy = left + width / 2, top + radius
            legend_x, legend_y = left + (width - legend_w) / 2, top + 2 * radius + 90
        else:
            radius = min(300, plot_h / 2 - 40)
            legend_row = min(84, plot_h / count)
            cx, cy = left + 40 + radius + 60, top + plot_h / 2
            legend_x, legend_y = cx + radius + 160, cy - legend_row * count / 2
        geo.update({"cx": round(cx), "cy": round(cy), "r": round(radius), "stroke": round(radius * 0.32), "legend_w": legend_w,
                    "legend_x": round(legend_x), "legend_y": round(legend_y), "legend_row": round(legend_row)})
    highlight = scene.highlight
    highlight_t = round(min(duration - 0.4, max(times) + 0.8), 3) if highlight is not None else None
    caption = None
    if scene.caption:
        caption = {"text": scene.caption, "y": round(top + plot_h + 10), "t": round(min(duration - 0.5, max(times) + 0.5), 3)}
    unit = scene.unit
    prefix = unit if unit and scene.unit_position == "prefix" else ""
    suffix = "" if not unit or prefix else (unit if unit in ("%", "x", "×") else f" {unit}")
    return {
        "frame": f.payload(), "geo": geo, "points": points, "highlight": highlight, "highlight_t": highlight_t,
        "caption": caption, "decimals": scene.decimals, "pre": prefix, "suf": suffix,
    }


# ---------------------------------------------------------------- quote


def _emphasise(text: str, words: list[str]) -> list[dict[str, Any]]:
    """Split the quote into words, marking the ones inside an emphasis phrase."""
    lowered = text.lower()
    marked = [False] * len(text)
    for phrase in words:
        phrase = phrase.strip().lower()
        start = lowered.find(phrase) if phrase else -1
        while start >= 0:
            for index in range(start, start + len(phrase)):
                marked[index] = True
            start = lowered.find(phrase, start + len(phrase))
    return [{"w": match.group(0), "em": any(marked[match.start():match.end()])} for match in re.finditer(r"\S+", text)]


def quote_data(project: Project, scene, duration: float) -> dict[str, Any]:
    clock = Clock(project, scene, duration)
    f = frame_of(project)
    words = _emphasise(scene.quote, scene.emphasis)
    start = max(0.5, clock.line(0, offset=-0.1))
    end = clock.line(clock.last(), frac=0.9) if clock.lines else start + 0.12 * len(words)
    end = max(end, start + 0.08 * len(words))
    length = len(scene.quote)
    size = 64 if length <= 90 else (56 if length <= 150 else (48 if length <= 210 else 42))
    inset = 110 if not f.narrow else 20
    return {
        "frame": f.payload(),
        "words": words,
        "w0": round(start, 3),
        "w1": round(min(end, duration - 0.8), 3),
        "size": size,
        "author": scene.author or "",
        "role": scene.role or "",
        "avatar": image_uri(project, scene.image_path),
        "author_t": round(min(duration - 0.5, end + 0.2), 3),
        "x": round(f.left + inset),
        "w": round(f.width - 2 * inset),
        "top": round(f.top),
        "height": round(f.height),
    }


# ---------------------------------------------------------------- code

GUTTER = 84
CODE_TOP = 66
MONO_RATIO = 0.6
KEYWORDS = frozenset(
    "and as assert async await break case catch class const continue def default defer del do elif else enum except export "
    "extends false final finally fn for from func function go if impl implements import in interface is lambda let match "
    "mut new nil none not null or package pass private protected pub public raise return select self static struct super "
    "switch this throw throws true try type typeof use var void where while with yield True False None".split()
)
SQL_KEYWORDS = frozenset(
    "SELECT FROM WHERE JOIN LEFT RIGHT INNER OUTER FULL CROSS ON USING INSERT UPDATE DELETE INTO VALUES SET GROUP BY ORDER "
    "HAVING LIMIT OFFSET AS AND OR NOT NULL IS IN LIKE BETWEEN EXISTS DISTINCT ALL UNION CASE WHEN THEN ELSE END ASC DESC "
    "CREATE TABLE VIEW INDEX ALTER DROP PRIMARY KEY FOREIGN REFERENCES DEFAULT INTERVAL WITH RETURNING".split()
)
HASH_COMMENTS = ("python", "py", "bash", "sh", "shell", "yaml", "yml", "ruby", "r", "toml", "powershell", "ps1", "dockerfile")
SQL_LANGUAGES = ("sql", "psql", "mysql", "plsql", "tsql")
TOKEN = re.compile(
    r"(?P<comment>#[^\n]*|//[^\n]*|--[^\n]*)|(?P<string>\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|`[^`]*`)"
    r"|(?P<number>\b\d+(?:\.\d+)?\b)|(?P<word>[A-Za-z_][A-Za-z0-9_]*)|(?P<other>.)"
)


def highlight_line(line: str, language: str) -> Markup:
    """A line of code as HTML with spans for comments, strings, numbers, keywords, and function calls."""
    language = language.lower()
    sql = language in SQL_LANGUAGES
    if language in HASH_COMMENTS:
        comment_marks: tuple[str, ...] = ("#",)
    elif sql:
        comment_marks = ("--",)
    else:
        comment_marks = ("//", "#") if language in ("php", "") else ("//",)
    parts: list[str] = []
    position = 0
    while position < len(line):
        match = TOKEN.match(line, position)
        kind, text = match.lastgroup, match.group(0)
        if kind == "comment" and not text.startswith(comment_marks):
            kind, text = "other", text[0]
        position += len(text)
        escaped = html.escape(text, quote=False)
        if kind == "comment":
            parts.append(f'<span class="tc">{escaped}</span>')
        elif kind == "string":
            parts.append(f'<span class="ts">{escaped}</span>')
        elif kind == "number":
            parts.append(f'<span class="tn">{escaped}</span>')
        elif kind == "word" and (text.upper() in SQL_KEYWORDS if sql else text in KEYWORDS or (not language and text in SQL_KEYWORDS)):
            parts.append(f'<span class="tk">{escaped}</span>')
        elif kind == "word" and line[position:position + 1] == "(":
            parts.append(f'<span class="tf">{escaped}</span>')
        else:
            parts.append(escaped)
    return Markup("".join(parts) or "&#8203;")


def code_data(project: Project, scene, duration: float) -> dict[str, Any]:
    clock = Clock(project, scene, duration)
    f = frame_of(project)
    lines = scene.code.expandtabs(4).splitlines() or [""]
    chars = [len(line) for line in lines]
    total = max(1, sum(chars))
    size, line_h = (28, 42) if len(lines) <= 14 else ((25, 38) if len(lines) <= 18 else (22, 32))
    notes = any(step.note for step in scene.steps)
    beside = notes and not f.narrow
    widest = max(chars + [24])
    needed = GUTTER + 48 + widest * MONO_RATIO * size
    if beside:
        win_w = min(max(needed, 1000), 1200)
    else:
        win_w = min(max(needed, min(1100, f.width)), f.width)
    if needed > win_w:
        size = max(16, math.floor((win_w - GUTTER - 48) / (widest * MONO_RATIO)))
        line_h = round(size * 1.45)
    win_w = round(win_w)
    win_h = CODE_TOP + line_h * len(lines) + 22
    below = 40 + 150 if notes and not beside else 0
    win_x = f.left if beside else f.left + (f.width - win_w) / 2
    win_y = f.top + max(0, (f.height - win_h - below) / 2)
    t0 = 0.5
    if scene.typing:
        typing = scene.typing_sec or typing_default(scene)
        if clock.lines and not scene.typing_sec:
            typing = min(typing, max(1.2, clock.line(0, frac=0.95) - t0))
    else:
        typing = 0.0
    times = [max(t, t0 + typing + 0.2) for t in sequence_times(clock, [step.at for step in scene.steps], offset=-0.1)]
    steps = []
    for index, (step, t) in enumerate(zip(scene.steps, times)):
        if beside:
            note_y = min(win_y + CODE_TOP + (min(step.lines) - 1) * line_h - 12, f.top + f.height - 220)
        else:
            note_y = win_y + win_h + 40
        steps.append({
            "lines": sorted(set(step.lines)),
            "note": step.note or "",
            "t": round(t, 3),
            "note_y": round(note_y),
            "color": css_color(None, ITEM_CYCLE[index % len(ITEM_CYCLE)]),
        })
    _with_offs(steps, duration)
    offsets, acc = [], 0
    for count in chars:
        offsets.append(acc)
        acc += count
    return {
        "frame": f.payload(),
        "lines": [{"html": highlight_line(line, scene.language), "chars": count, "from": offset} for line, count, offset in zip(lines, chars, offsets)],
        "total": total,
        "t0": t0,
        "typing": round(typing, 3),
        "line_h": line_h,
        "size": size,
        "gutter": GUTTER,
        "code_top": CODE_TOP,
        "win": {"x": round(win_x), "y": round(win_y), "w": win_w, "h": win_h},
        "note_x": round(f.left + win_w + 50 if beside else win_x),
        "note_w": round(f.width - win_w - 50 if beside else win_w),
        "steps": steps,
        "label": scene.file_name or scene.language or "",
    }


def generic_payload(project: Project, scene, duration: float) -> dict[str, Any] | None:
    builder = {
        "bullets": bullets_data,
        "compare": compare_data,
        "chart": chart_data,
        "quote": quote_data,
        "code": code_data,
    }.get(scene.type)
    return builder(project, scene, duration) if builder else None
