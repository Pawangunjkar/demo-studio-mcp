"""
Tests for summary slides, scene updates, video padding/cleanup, and PPTX export.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

_TMP = tempfile.mkdtemp(prefix="demo-studio-pptx-")
os.environ["DEMO_STUDIO_HOME"] = _TMP
os.environ["DEMO_STUDIO_CACHE_DIR"] = str(Path(_TMP) / "creds")

from demo_studio_mcp import server  # noqa: E402
from demo_studio_mcp.binaries import chromium_executable, resolve_ffmpeg  # noqa: E402
from demo_studio_mcp.ffmpeg_composer import build_video_clip_filter  # noqa: E402


def _json_block(text: str) -> dict:
    start = text.find("```json")
    body = text[start + len("```json") : text.find("```", start + 3)]
    return json.loads(body)


def _make_sample_png(path: Path) -> None:
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (960, 540), "#0F172A")
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((40, 80, 420, 240), radius=14, fill="#312E81")
    draw.text((64, 140), "Orders Dashboard", fill="#F8FAFC")
    im.save(path, "PNG")


class PresentationAndVideoImprovementTests(unittest.TestCase):
    def setUp(self):
        created = server.demo_create_project(
            name="Deck Demo", theme="saas-dark", aspect_ratio="16:9", fps=24, resolution="1280x720"
        )
        self.assertTrue(created.startswith("✅"), created)
        self.project_id = _json_block(created)["project_id"]

    def _build_storyboard(self) -> dict[str, str]:
        intro = server.demo_add_title_scene(
            project_id=self.project_id,
            title="Order Platform",
            subtitle="Architecture and live metrics",
            narration_script="Welcome to the order platform walkthrough.",
            style="intro",
        )
        self.assertTrue(intro.startswith("✅"), intro)
        summary = server.demo_add_summary_slide(
            project_id=self.project_id,
            title="Key Highlights",
            subtitle="Why we built the new pipeline",
            bullets='["Zero-downtime rolling updates","Sub-50ms p99 API latency","Automated canary rollback"]',
            layout="cards",
            narration_script="Here are the three key highlights.",
        )
        self.assertTrue(summary.startswith("✅"), summary)
        flow_spec = {
            "layout": "left_to_right",
            "nodes": [
                {"id": "client", "label": "Web Client", "icon": "browser"},
                {"id": "api", "label": "API Gateway", "icon": "gateway"},
                {"id": "db", "label": "PostgreSQL", "icon": "database"},
            ],
            "edges": [
                {"id": "e1", "from": "client", "to": "api", "label": "HTTPS", "packets": 2},
                {"id": "e2", "from": "api", "to": "db", "label": "SQL", "packets": 1},
            ],
            "steps": [
                {"at": {"time_sec": 0.2}, "activate": ["client"], "reveal_edges": ["e1"], "camera": "client", "caption": "Request"},
                {"at": {"time_sec": 2.4}, "activate": ["api", "db"], "reveal_edges": ["e2"], "camera": "db", "caption": "Persisted"},
            ],
        }
        flow = server.demo_add_flow_diagram_scene(
            project_id=self.project_id,
            title="Checkout Flow",
            flow_spec=json.dumps(flow_spec),
            narration_script="Requests enter the gateway and persist to PostgreSQL.",
        )
        self.assertTrue(flow.startswith("✅"), flow)
        shot_path = Path(_TMP) / "shot.png"
        _make_sample_png(shot_path)
        shot = server.demo_add_screenshot_scene(
            project_id=self.project_id,
            image_path=str(shot_path),
            window_frame="browser",
            highlights=json.dumps([{"x": 40, "y": 80, "w": 380, "h": 160}]),
            callouts=json.dumps([{"x": 200, "y": 150, "text": "Live orders"}]),
            narration_script="Operators inspect live orders here.",
        )
        self.assertTrue(shot.startswith("✅"), shot)
        outro = server.demo_add_title_scene(
            project_id=self.project_id,
            title="Thank You",
            narration_script="Thanks for watching.",
            style="outro",
        )
        self.assertTrue(outro.startswith("✅"), outro)
        return {
            "intro": _json_block(intro)["scene_id"],
            "summary": _json_block(summary)["scene_id"],
            "flow": _json_block(flow)["scene_id"],
            "shot": _json_block(shot)["scene_id"],
            "outro": _json_block(outro)["scene_id"],
        }

    def test_summary_slide_validation_and_update_scene(self):
        bad = server.demo_add_summary_slide(project_id=self.project_id, title="Empty", bullets="[]")
        self.assertTrue(bad.startswith("❌"), bad)
        too_many = server.demo_add_summary_slide(
            project_id=self.project_id, title="Too Many", bullets=json.dumps([f"Item {i}" for i in range(9)])
        )
        self.assertTrue(too_many.startswith("❌"), too_many)
        ok = server.demo_add_summary_slide(
            project_id=self.project_id,
            title="Initial Title",
            bullets="- Point one\n- Point two",
            narration_script="First script.",
        )
        self.assertTrue(ok.startswith("✅"), ok)
        scene_id = _json_block(ok)["scene_id"]
        upd = server.demo_update_scene(
            project_id=self.project_id,
            scene_id=scene_id,
            title="Updated Summary",
            subtitle="New subtitle",
            narration_script="Updated script.",
            duration_sec=5.0,
        )
        self.assertTrue(upd.startswith("✅"), upd)
        project = server._store.load(self.project_id)
        scene = next(item for item in project.scenes if item.scene_id == scene_id)
        self.assertEqual(scene.title, "Updated Summary")
        self.assertEqual(scene.subtitle, "New subtitle")
        self.assertEqual(scene.narration_script, "Updated script.")
        self.assertEqual(scene.requested_duration_sec, 5.0)
        self.assertEqual(scene.status, "pending")

    def test_export_pptx_vector_and_notes(self):
        self._build_storyboard()
        out = server.demo_export_presentation(
            project_id=self.project_id,
            flow_mode="overview",
            include_agenda=True,
            include_notes=True,
            render_visuals=False,
        )
        self.assertTrue(out.startswith("✅"), out)
        payload = _json_block(out)
        pptx_path = Path(payload["pptx"])
        self.assertTrue(pptx_path.is_file())
        # Intro + Agenda + Summary + Flow + Screenshot + Outro = 6 slides
        self.assertEqual(payload["slide_count"], 6)
        with zipfile.ZipFile(pptx_path, "r") as zf:
            names = set(zf.namelist())
            self.assertIn("ppt/presentation.xml", names)
            self.assertIn("ppt/slides/slide6.xml", names)
            self.assertIn("ppt/notesSlides/notesSlide1.xml", names)
            for name in names:
                if name.endswith(".xml") or name.endswith(".rels"):
                    ET.fromstring(zf.read(name))
            pres = ET.fromstring(zf.read("ppt/presentation.xml"))
            sld_sz = pres.find("{http://schemas.openxmlformats.org/presentationml/2006/main}sldSz")
            self.assertIsNotNone(sld_sz)
            self.assertEqual(sld_sz.attrib["cx"], "12192000")
            self.assertEqual(sld_sz.attrib["cy"], "6858000")
            notes3 = zf.read("ppt/notesSlides/notesSlide3.xml").decode("utf-8")
            self.assertIn("Here are the three key highlights.", notes3)

    def test_export_pptx_rejects_outside_output_path(self):
        self._build_storyboard()
        outside = Path(ROOT) / "outside-deck.pptx"
        out = server.demo_export_presentation(project_id=self.project_id, output_path=str(outside))
        self.assertTrue(out.startswith("❌"), out)
        self.assertFalse(outside.exists())

    def test_export_pptx_with_rendered_visuals_and_step_by_step(self):
        if not chromium_executable():
            self.skipTest("Playwright Chromium is not installed")
        self._build_storyboard()
        out = server.demo_export_presentation(
            project_id=self.project_id,
            flow_mode="step_by_step",
            include_agenda=True,
            include_notes=False,
            render_visuals=True,
        )
        self.assertTrue(out.startswith("✅"), out)
        payload = _json_block(out)
        # Intro + Agenda + Summary + Flow Overview + 2 Flow Steps + Screenshot + Outro = 8 slides
        self.assertEqual(payload["slide_count"], 8)
        self.assertGreaterEqual(payload["media_count"], 4)
        with zipfile.ZipFile(payload["pptx"], "r") as zf:
            names = zf.namelist()
            self.assertTrue(any(n.startswith("ppt/media/image") and n.endswith(".png") for n in names))
            self.assertFalse(any(n.startswith("ppt/notesSlides/") for n in names))

    def test_summary_slide_preview_and_overwrite_clean_compose(self):
        if not resolve_ffmpeg() or not chromium_executable():
            self.skipTest("ffmpeg or Playwright Chromium is not installed")
        added = server.demo_add_summary_slide(
            project_id=self.project_id,
            title="Release Summary",
            bullets='["Fast startup","Clean deliverables"]',
            duration_sec=2.5,
        )
        scene_id = _json_block(added)["scene_id"]
        prev = server.demo_preview_frame(project_id=self.project_id, scene_id=scene_id, timestamp_sec=1.5)
        self.assertTrue(prev.startswith("✅"), prev)
        self.assertTrue(Path(_json_block(prev)["png"]).is_file())

        first = asyncio.run(
            server.demo_render_project(project_id=self.project_id, async_mode=False, transition_type="none")
        )
        self.assertIn("Render finished", first, first)
        second = asyncio.run(
            server.demo_render_project(project_id=self.project_id, async_mode=False, transition_type="none", overwrite=True)
        )
        self.assertIn("Render finished", second, second)
        p1 = _json_block(first)
        p2 = _json_block(second)
        self.assertEqual(p1["mp4"], p2["mp4"])
        out_dir = Path(p2["mp4"]).parent
        self.assertEqual(
            sorted(p.name for p in out_dir.iterdir() if p.is_file()),
            sorted([Path(p2["mp4"]).name, Path(p2["srt"]).name, Path(p2["timeline"]).name]),
        )
        compose_dir = Path(server._store.load(self.project_id).folder) / "scenes" / "_compose"
        self.assertFalse(compose_dir.exists())

    def test_video_clip_filter_pads_tail_when_min_duration_set(self):
        graph = build_video_clip_filter(1280, 720, 30, 1.0, 0.0, 2.0, True, [], min_duration=6.0)
        self.assertIn("tpad=stop_mode=clone:stop_duration=6.000", graph)


if __name__ == "__main__":
    unittest.main()
