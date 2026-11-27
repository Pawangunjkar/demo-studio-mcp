"""
Flow diagram layout for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Pure Python layered layout. Cycles are broken by ignoring back-edges.
Edges are cubic Beziers between node borders.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from demo_studio_mcp.models import FlowSpec


@dataclass
class NodeBox:
    id: str
    label: str
    subtitle: str | None
    icon: str
    group: str | None
    rank: int
    x: float
    y: float
    w: float
    h: float

    @property
    def cx(self) -> float:
        return self.x

    @property
    def cy(self) -> float:
        return self.y


@dataclass
class EdgePath:
    id: str
    source: str
    target: str
    label: str | None
    packets: int
    d: str
    label_x: float
    label_y: float
    ignored: bool = False


@dataclass
class Camera:
    cx: float
    cy: float
    zoom: float


@dataclass
class LayoutResult:
    nodes: list[NodeBox]
    edges: list[EdgePath]
    ignored_edge_ids: list[str] = field(default_factory=list)
    cameras: dict[str, Camera] = field(default_factory=dict)
    width: int = 1920
    height: int = 1080
    direction: str = "left_to_right"
    zoom: float = 1.6


def layout_flow(spec: FlowSpec, width: int, height: int) -> LayoutResult:
    back = _back_edges(spec)
    ranks = _ranks(spec, back)
    direction = _direction(spec, ranks)
    scale = min(width / 1920, height / 1080)
    boxes = {node.id: _box_for(node, scale, ranks[node.id]) for node in spec.nodes}
    _place(boxes, ranks, direction, width, height, scale, spec, back)
    for node in spec.nodes:
        if node.position is not None:
            boxes[node.id].x = node.position.x * width
            boxes[node.id].y = node.position.y * height
    zoom = _zoom(len(spec.nodes))
    edges = [_edge_path(edge, boxes, edge.id in back) for edge in spec.edges]
    cameras = {
        box.id: Camera(box.x, box.y, zoom)
        for box in boxes.values()
    }
    ordered = sorted(boxes.values(), key=lambda box: (box.rank, box.y, box.x))
    return LayoutResult(
        nodes=ordered,
        edges=edges,
        ignored_edge_ids=sorted(back),
        cameras=cameras,
        width=width,
        height=height,
        direction=direction,
        zoom=zoom,
    )


def _back_edges(spec: FlowSpec) -> set[str]:
    adjacency: dict[str, list[tuple[str, str]]] = {node.id: [] for node in spec.nodes}
    for edge in spec.edges:
        adjacency.setdefault(edge.from_node, []).append((edge.to, edge.id))
    color = {node.id: 0 for node in spec.nodes}
    ignored: set[str] = set()

    def visit(node_id: str) -> None:
        color[node_id] = 1
        for target, edge_id in adjacency.get(node_id, []):
            if color.get(target, 0) == 1:
                ignored.add(edge_id)
            elif color.get(target, 0) == 0:
                visit(target)
        color[node_id] = 2

    for node in spec.nodes:
        if color[node.id] == 0:
            visit(node.id)
    return ignored


def _ranks(spec: FlowSpec, ignored: set[str]) -> dict[str, int]:
    preds: dict[str, list[str]] = {node.id: [] for node in spec.nodes}
    for edge in spec.edges:
        if edge.id in ignored:
            continue
        preds.setdefault(edge.to, []).append(edge.from_node)
    rank: dict[str, int] = {}

    def longest(node_id: str, stack: set[str]) -> int:
        if node_id in rank:
            return rank[node_id]
        if node_id in stack:
            return 0
        stack.add(node_id)
        parents = preds.get(node_id) or []
        rank[node_id] = 0 if not parents else 1 + max(longest(parent, stack) for parent in parents)
        stack.remove(node_id)
        return rank[node_id]

    for node in spec.nodes:
        longest(node.id, set())
    return rank


def _direction(spec: FlowSpec, ranks: dict[str, int]) -> str:
    if spec.layout != "auto":
        return spec.layout
    columns: dict[int, int] = {}
    for value in ranks.values():
        columns[value] = columns.get(value, 0) + 1
    widest = max(columns.values(), default=1)
    return "left_to_right" if len(columns) >= widest else "top_to_bottom"


def _box_for(node, scale: float, rank: int) -> NodeBox:
    min_w = 220 * scale
    min_h = 96 * scale
    width = max(min_w, (len(node.label) * 14 + 88) * scale)
    height = min_h + (22 * scale if node.subtitle else 0)
    return NodeBox(node.id, node.label, node.subtitle, node.icon or "generic", node.group, rank, 0, 0, width, height)


def _place(boxes: dict[str, NodeBox], ranks: dict[str, int], direction: str, width: int, height: int, scale: float, spec: FlowSpec, ignored: set[str]) -> None:
    columns: dict[int, list[str]] = {}
    for node_id, rank in ranks.items():
        columns.setdefault(rank, []).append(node_id)
    order = sorted(columns)
    preds = _predecessors(spec, ignored)
    for _ in range(4):
        positions = {node_id: index for ids in columns.values() for index, node_id in enumerate(ids)}
        for rank in order:
            columns[rank] = sorted(columns[rank], key=lambda node_id: _barycenter(node_id, positions, preds))
    margin_x = width * 0.08
    margin_y = height * 0.08
    gap = 60 * scale
    if direction == "radial":
        _place_radial(boxes, spec, ignored, width, height)
        return
    if direction in ("left_to_right", "right_to_left"):
        usable = width - 2 * margin_x
        slot = usable / max(1, len(order))
        for index, rank in enumerate(order):
            ids = columns[rank]
            total = sum(boxes[node_id].h for node_id in ids) + gap * (len(ids) - 1)
            cursor = max(margin_y, (height - total) / 2)
            center_x = margin_x + slot * index + slot / 2
            for node_id in ids:
                box = boxes[node_id]
                box.x = center_x
                box.y = cursor + box.h / 2
                cursor += box.h + gap
    else:
        usable = height - 2 * margin_y
        slot = usable / max(1, len(order))
        for index, rank in enumerate(order):
            ids = columns[rank]
            total = sum(boxes[node_id].w for node_id in ids) + gap * (len(ids) - 1)
            cursor = max(margin_x, (width - total) / 2)
            center_y = margin_y + slot * index + slot / 2
            for node_id in ids:
                box = boxes[node_id]
                box.y = center_y
                box.x = cursor + box.w / 2
                cursor += box.w + gap
    for box in boxes.values():
        if direction == "right_to_left":
            box.x = width - box.x
        elif direction == "bottom_to_top":
            box.y = height - box.y


def radial_hub(spec: FlowSpec, ignored: set[str]) -> str:
    """The node with the most connections; ties go to the earliest node."""
    degree = {node.id: 0 for node in spec.nodes}
    for edge in spec.edges:
        if edge.id in ignored:
            continue
        degree[edge.from_node] = degree.get(edge.from_node, 0) + 1
        degree[edge.to] = degree.get(edge.to, 0) + 1
    return max(spec.nodes, key=lambda node: (degree.get(node.id, 0), -spec.nodes.index(node))).id


def _place_radial(boxes: dict[str, NodeBox], spec: FlowSpec, ignored: set[str], width: int, height: int) -> None:
    hub = radial_hub(spec, ignored)
    ring = [boxes[node.id] for node in spec.nodes if node.id != hub]
    ring.sort(key=lambda box: box.rank)
    boxes[hub].x, boxes[hub].y = width / 2, height / 2
    for index, box in enumerate(ring):
        angle = -math.pi / 2 + 2 * math.pi * index / max(1, len(ring))
        box.x = width / 2 + width * 0.33 * math.cos(angle)
        box.y = height / 2 + height * 0.32 * math.sin(angle)


def _predecessors(spec: FlowSpec, ignored: set[str]) -> dict[str, list[str]]:
    preds: dict[str, list[str]] = {}
    for edge in spec.edges:
        if edge.id in ignored:
            continue
        preds.setdefault(edge.to, []).append(edge.from_node)
    return preds


def _barycenter(node_id: str, positions: dict[str, int], preds: dict[str, list[str]]) -> float:
    parents = preds.get(node_id) or []
    if not parents:
        return float(positions.get(node_id, 0))
    return sum(positions.get(parent, 0) for parent in parents) / len(parents)


def _edge_path(edge, boxes: dict[str, NodeBox], ignored: bool) -> EdgePath:
    source = boxes[edge.from_node]
    target = boxes[edge.to]
    x0, y0 = _border(source, target.x, target.y)
    x1, y1 = _border(target, source.x, source.y)
    c1x = x0 + (x1 - x0) * 0.4
    c1y = y0 + (y1 - y0) * 0.4
    c2x = x1 - (x1 - x0) * 0.4
    c2y = y1 - (y1 - y0) * 0.4
    label_x, label_y = _cubic(x0, y0, c1x, c1y, c2x, c2y, x1, y1, 0.5)
    path = f"M {x0:.1f} {y0:.1f} C {c1x:.1f} {c1y:.1f}, {c2x:.1f} {c2y:.1f}, {x1:.1f} {y1:.1f}"
    packets = max(0, min(3, int(edge.packets)))
    return EdgePath(edge.id, edge.from_node, edge.to, edge.label, packets, path, label_x, label_y, ignored)


def _border(box: NodeBox, toward_x: float, toward_y: float) -> tuple[float, float]:
    dx = toward_x - box.x
    dy = toward_y - box.y
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return box.x, box.y
    hw = box.w / 2
    hh = box.h / 2
    scales = []
    if abs(dx) > 1e-6:
        scales.append(hw / abs(dx))
    if abs(dy) > 1e-6:
        scales.append(hh / abs(dy))
    scale = min(scales) if scales else 0
    return box.x + dx * scale, box.y + dy * scale


def _cubic(x0, y0, c1x, c1y, c2x, c2y, x1, y1, t: float) -> tuple[float, float]:
    u = 1 - t
    x = u**3 * x0 + 3 * u**2 * t * c1x + 3 * u * t**2 * c2x + t**3 * x1
    y = u**3 * y0 + 3 * u**2 * t * c1y + 3 * u * t**2 * c2y + t**3 * y1
    return x, y


def _zoom(count: int) -> float:
    if count <= 1:
        return 1.5
    zoom = 1.5 - (count - 1) * (0.25 / 11)
    return max(1.25, min(1.5, zoom))


def summary(result: LayoutResult) -> dict:
    return {
        "direction": result.direction,
        "ignored_edges": result.ignored_edge_ids,
        "zoom": round(result.zoom, 3),
        "nodes": [
            {"id": box.id, "rank": box.rank, "x": round(box.x, 1), "y": round(box.y, 1), "w": round(box.w, 1), "h": round(box.h, 1)}
            for box in result.nodes
        ],
        "edges": [{"id": edge.id, "d": edge.d, "ignored": edge.ignored} for edge in result.edges],
    }
