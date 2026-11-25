"""
Model tests for Demo Studio MCP.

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

from pydantic import ValidationError  # noqa: E402

from demo_studio_mcp.models import FlowSpec, Settings, TitleScene  # noqa: E402


class SettingsTests(unittest.TestCase):
    def test_default_16_9_is_1080p(self):
        settings = Settings()
        self.assertEqual(settings.resolution, (1920, 1080))
        self.assertEqual(settings.fps, 30)

    def test_720p_is_allowed_for_16_9(self):
        settings = Settings(resolution=(1280, 720))
        self.assertEqual(settings.resolution, (1280, 720))

    def test_rejects_mismatched_resolution(self):
        with self.assertRaises(ValidationError):
            Settings(aspect_ratio="9:16", resolution=(1920, 1080))

    def test_square_and_vertical(self):
        self.assertEqual(Settings(aspect_ratio="1:1", resolution=(1080, 1080)).aspect_ratio, "1:1")
        self.assertEqual(Settings(aspect_ratio="9:16", resolution=(1080, 1920)).resolution, (1080, 1920))


class SceneTests(unittest.TestCase):
    def test_title_scene_defaults(self):
        scene = TitleScene(scene_id="scn_abcd1234", title="Hello")
        self.assertEqual(scene.type, "title")
        self.assertEqual(scene.narration_source, "none")
        self.assertEqual(scene.status, "pending")

    def test_flow_spec_round_trip_uses_from(self):
        spec = FlowSpec.model_validate(
            {
                "layout": "left_to_right",
                "nodes": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}],
                "edges": [{"id": "e1", "from": "a", "to": "b", "label": "HTTPS"}],
                "steps": [{"at": {"sentence": 0}, "activate": ["a"], "camera": "a"}],
            }
        )
        dumped = spec.model_dump(mode="json", by_alias=True)
        self.assertEqual(dumped["edges"][0]["from"], "a")
        self.assertNotIn("from_node", dumped["edges"][0])


if __name__ == "__main__":
    unittest.main()
