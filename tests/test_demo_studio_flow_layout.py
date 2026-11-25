"""
Flow layout tests for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from demo_studio_mcp.flow_layout import layout_flow  # noqa: E402
from demo_studio_mcp.models import FlowSpec  # noqa: E402


def _spec(**extra) -> FlowSpec:
    payload = {
        "layout": "left_to_right",
        "nodes": [
            {"id": "client", "label": "Web Client", "icon": "browser"},
            {"id": "api", "label": "API Gateway", "icon": "gateway"},
            {"id": "svc", "label": "Order Service", "icon": "server"},
            {"id": "db", "label": "PostgreSQL", "icon": "database"},
        ],
        "edges": [
            {"id": "e1", "from": "client", "to": "api"},
            {"id": "e2", "from": "api", "to": "svc"},
            {"id": "e3", "from": "svc", "to": "db"},
        ],
    }
    payload.update(extra)
    return FlowSpec.model_validate(payload)


class FlowLayoutTests(unittest.TestCase):
    def test_ranks_follow_the_longest_path(self):
        laid = layout_flow(_spec(), 1920, 1080)
        ranks = {box.id: box.rank for box in laid.nodes}
        self.assertEqual([ranks["client"], ranks["api"], ranks["svc"], ranks["db"]], [0, 1, 2, 3])
        self.assertLess(laid.nodes[0].x, next(box.x for box in laid.nodes if box.id == "db"))

    def test_cycle_is_broken_and_recorded(self):
        spec = _spec(
            edges=[
                {"id": "e1", "from": "client", "to": "api"},
                {"id": "back", "from": "api", "to": "client"},
            ],
            nodes=[
                {"id": "client", "label": "Web Client"},
                {"id": "api", "label": "API Gateway"},
            ],
        )
        laid = layout_flow(spec, 1920, 1080)
        self.assertIn("back", laid.ignored_edge_ids)
        self.assertTrue(all(edge.d.startswith("M ") for edge in laid.edges))

    def test_boxes_respect_minimum_and_margins(self):
        laid = layout_flow(_spec(), 1920, 1080)
        for box in laid.nodes:
            self.assertGreaterEqual(box.w, 220 - 0.1)
            self.assertGreaterEqual(box.h, 96 - 0.1)
            self.assertGreater(box.x, 1920 * 0.05)
            self.assertLess(box.x, 1920 * 0.95)

    def test_zoom_shrinks_as_nodes_grow(self):
        small = layout_flow(_spec(nodes=[{"id": "a", "label": "A"}], edges=[]), 1920, 1080)
        wide = layout_flow(_spec(), 1920, 1080)
        self.assertGreater(small.zoom, wide.zoom)
        self.assertGreaterEqual(wide.zoom, 1.25)
        self.assertLessEqual(small.zoom, 1.5)

    def test_camera_mode_is_guided_or_static(self):
        from demo_studio_mcp.flow_tools import validate_flow_payload

        payload = _spec().model_dump(by_alias=True)
        spec, errors, _warnings = validate_flow_payload(payload)
        self.assertEqual(errors, [])
        self.assertEqual(spec.camera_mode, "guided")
        payload["camera_mode"] = "static"
        spec, errors, _warnings = validate_flow_payload(payload)
        self.assertEqual(errors, [])
        self.assertEqual(spec.camera_mode, "static")
        payload["camera_mode"] = "orbit"
        spec, errors, _warnings = validate_flow_payload(payload)
        self.assertIsNone(spec)
        self.assertTrue(any("camera_mode" in error for error in errors))

    def test_position_override(self):
        spec = _spec()
        spec.nodes[0].position = {"x": 0.1, "y": 0.2}  # type: ignore[assignment]
        from demo_studio_mcp.models import NormPoint

        spec.nodes[0].position = NormPoint(x=0.1, y=0.2)
        laid = layout_flow(spec, 1920, 1080)
        client = next(box for box in laid.nodes if box.id == "client")
        self.assertAlmostEqual(client.x, 192.0, delta=1)
        self.assertAlmostEqual(client.y, 216.0, delta=1)

    def test_vertical_layout(self):
        spec = _spec(layout="top_to_bottom")
        laid = layout_flow(spec, 1920, 1080)
        client = next(box for box in laid.nodes if box.id == "client")
        db = next(box for box in laid.nodes if box.id == "db")
        self.assertLess(client.y, db.y)


if __name__ == "__main__":
    unittest.main()
