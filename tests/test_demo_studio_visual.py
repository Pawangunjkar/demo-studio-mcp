"""
Pixel and page checks for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Skipped when Chromium or FFmpeg is missing. Narration is a local silent file,
so the test does not call a TTS service.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_HOME = tempfile.mkdtemp(prefix="demo-studio-visual-")
os.environ["DEMO_STUDIO_HOME"] = _HOME
os.environ["DEMO_STUDIO_CACHE_DIR"] = str(Path(_HOME) / "creds")

from binaries import chromium_executable, resolve_ffmpeg  # noqa: E402
from models import WordTiming  # noqa: E402

FLOW = {
    "layout": "left_to_right",
    "nodes": [
        {"id": "client", "label": "Web Client", "icon": "browser"},
        {"id": "api", "label": "API Gateway", "icon": "gateway"},
        {"id": "svc", "label": "Order Service", "icon": "server"},
        {"id": "db", "label": "PostgreSQL", "icon": "database"},
    ],
    "edges": [
        {"id": "e1", "from": "client", "to": "api", "packets": 1},
        {"id": "e2", "from": "api", "to": "svc", "packets": 1},
        {"id": "e3", "from": "svc", "to": "db", "packets": 1},
    ],
    "steps": [
        {"at": {"time_sec": 0.2}, "activate": ["client"], "camera": "client", "caption": "Place order"},
        {
            "at": {"time_sec": 1.5},
            "activate": ["db"],
            "reveal_edges": ["e1", "e2", "e3"],
            "camera": "db",
            "caption": "Stored",
        },
    ],
}
SCRIPT = "A user clicks Place Order. The gateway stores the row."


def _need_media(test: unittest.TestCase) -> None:
    if not resolve_ffmpeg():
        test.skipTest("ffmpeg is not installed")
    if not chromium_executable():
        test.skipTest("Playwright Chromium is not installed")


def _fake_speech(provider, text: str, voice: str, out_path: Path):
    del provider, voice
    ffmpeg = resolve_ffmpeg()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [ffmpeg, "-y", "-f", "lavfi", "-i", "anullsrc=channel_layout=mono:sample_rate=24000", "-t", "1.2", "-q:a", "9", str(out_path)],
        check=True,
        capture_output=True,
    )
    tokens = [part.strip(".,!?") for part in text.split()]
    step = 1.2 / max(1, len(tokens))
    return [WordTiming(text=token, start_sec=index * step, end_sec=(index + 1) * step) for index, token in enumerate(tokens)]


def _json_block(text: str) -> dict:
    start = text.find("```json")
    body = text[start + len("```json") : text.find("```", start + 3)]
    return json.loads(body)


class VisualTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not resolve_ffmpeg() or not chromium_executable():
            return
        import render_tools
        import server

        render_tools.synthesize_to_file = _fake_speech
        created = server.demo_create_project(
            name="Visual Gate", theme="saas-dark", aspect_ratio="16:9", fps=24, resolution="1280x720"
        )
        cls.project_id = _json_block(created)["project_id"]
        added = server.demo_add_flow_diagram_scene(
            project_id=cls.project_id, title="Checkout", flow_spec=json.dumps(FLOW), narration_script=SCRIPT
        )
        if not added.startswith("✅"):
            raise RuntimeError(added)
        cls.scene_id = added.split("scene_id: ")[1].splitlines()[0].strip()
        cls.server = server
        cls.early = server.demo_preview_frame(project_id=cls.project_id, scene_id=cls.scene_id, timestamp_sec=1.15)
        cls.late = server.demo_preview_frame(project_id=cls.project_id, scene_id=cls.scene_id, timestamp_sec=2.35)
        folder = Path(server._store.folder_of(server._store.load(cls.project_id))) / "scenes" / cls.scene_id
        cls.html_on = folder / "frame-on.html"
        shutil.copyfile(folder / "frame.html", cls.html_on)
        cls.hidden = server.demo_preview_frame(
            project_id=cls.project_id, scene_id=cls.scene_id, timestamp_sec=1.2, burn_subtitles=True
        )
        cls.html_off = folder / "frame-off.html"
        shutil.copyfile(folder / "frame.html", cls.html_off)

    def setUp(self):
        _need_media(self)
        if not getattr(self, "project_id", ""):
            self.skipTest("class setup did not run")

    def test_camera_centers_far_nodes(self):
        from playwright.sync_api import sync_playwright

        html = self.html_on
        offsets = {}
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1)
            page.goto(html.as_uri())
            page.wait_for_function("() => window.__ready === true")
            for timestamp, node_id in ((1.15, "client"), (2.35, "db")):
                page.evaluate("(t) => window.seekTo(t)", timestamp)
                page.wait_for_function("() => window.__ready === true")
                box = page.locator(f"#node-{node_id}").bounding_box()
                dx = abs((box["x"] + box["width"] / 2) - 640) / 1280
                dy = abs((box["y"] + box["height"] / 2) - 360) / 720
                offsets[node_id] = (dx, dy)
                self.assertLess(dx, 0.06, f"{node_id} x offset {dx:.3f}")
                self.assertLess(dy, 0.06, f"{node_id} y offset {dy:.3f}")
            browser.close()
        print("CAMERA", offsets)

    def test_step_caption_and_glow(self):
        from playwright.sync_api import sync_playwright

        html = self.html_on
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1)
            page.goto(html.as_uri())
            page.wait_for_function("() => window.__ready === true")
            page.evaluate("(t) => window.seekTo(t)", 1.15)
            page.wait_for_function("() => window.__ready === true")
            pill = page.locator("#caption").bounding_box()
            self.assertIsNotNone(pill)
            self.assertLessEqual(pill["height"] / 720, 0.07)
            self.assertIn("Place order", page.locator("#caption").inner_text())
            active = page.locator("#halo-client").evaluate("el => getComputedStyle(el).filter")
            idle = page.locator("#halo-db").evaluate("el => getComputedStyle(el).filter")
            self.assertIn("drop-shadow", active)
            self.assertNotIn("drop-shadow", idle)
            page.evaluate("(t) => window.seekTo(t)", 2.35)
            page.wait_for_function("() => window.__ready === true")
            later = page.locator("#halo-client").evaluate("el => getComputedStyle(el).filter")
            focused = page.locator("#halo-db").evaluate("el => getComputedStyle(el).filter")
            self.assertNotIn("drop-shadow", later)
            self.assertIn("drop-shadow", focused)
            page.goto(self.html_off.as_uri())
            page.wait_for_function("() => window.__ready === true")
            page.evaluate("(t) => window.seekTo(t)", 1.15)
            page.wait_for_function("() => window.__ready === true")
            self.assertEqual(page.locator("#caption").evaluate("el => getComputedStyle(el).display"), "none")
            browser.close()
        self.assertTrue(self.hidden.startswith("✅"), self.hidden)

    def test_default_render_has_sidecar_and_no_burn(self):
        import inspect

        from PIL import Image, ImageChops

        self.assertIs(inspect.signature(self.server.demo_render_project).parameters["burn_subtitles"].default, False)
        result = asyncio.run(
            self.server.demo_render_project(project_id=self.project_id, async_mode=False, transition_type="none")
        )
        self.assertIn("Render finished", result, result)
        payload = _json_block(result)
        srt = Path(payload["srt"])
        self.assertTrue(srt.is_file() and srt.stat().st_size > 16)
        text = srt.read_text(encoding="utf-8")
        self.assertGreaterEqual(text.count("-->"), 2)
        cues = [block for block in text.strip().split("\n\n") if "-->" in block]
        for cue in cues:
            body = " ".join(cue.splitlines()[1:])
            parts = [part for part in body.split(".") if part.strip()]
            self.assertLessEqual(len(parts), 1, body)
            self.assertTrue(body.rstrip().endswith("."), body)
        preview = Path(self.early.split("png: ")[1].splitlines()[0].strip())
        frame = preview.with_name("video-frame.png")
        ffmpeg = resolve_ffmpeg()
        subprocess.run(
            [ffmpeg, "-y", "-ss", "1.15", "-i", payload["mp4"], "-frames:v", "1", str(frame)],
            check=True,
            capture_output=True,
        )
        mean = _mean_diff(preview, frame, 0.70)
        print("BOTTOM_DIFF", round(mean, 3))
        self.assertLess(mean, 18, "burned captions changed the bottom of the frame")

    def test_burned_caption_stays_in_the_bottom_strip(self):
        from PIL import Image

        result = asyncio.run(
            self.server.demo_render_project(
                project_id=self.project_id, async_mode=False, burn_subtitles=True, transition_type="none", overwrite=True
            )
        )
        self.assertIn("Render finished", result, result)
        payload = _json_block(result)
        frame = Path(payload["mp4"]).with_name("burned-frame.png")
        ffmpeg = resolve_ffmpeg()
        subprocess.run(
            [ffmpeg, "-y", "-ss", "0.8", "-i", payload["mp4"], "-frames:v", "1", str(frame)],
            check=True,
            capture_output=True,
        )
        image = Image.open(frame).convert("RGB")
        width, height = image.size
        top = int(height * 0.6)
        pixels = image.load()
        points = []
        for y in range(top, height):
            for x in range(0, width, 2):
                red, green, blue = pixels[x, y]
                if red > 200 and green > 200 and blue > 200:
                    points.append((x, y))
        self.assertTrue(points, "no caption pixels in the lower band")
        ys = [point[1] for point in points]
        box_height = (max(ys) - min(ys) + 1) / height
        box_top = min(ys) / height
        print("CAPTION", round(box_height, 3), round(box_top, 3))
        self.assertLessEqual(box_height, 0.12)
        self.assertGreaterEqual(box_top, 0.78)


def _mean_diff(left: Path, right: Path, top_frac: float) -> float:
    from PIL import Image, ImageChops

    first = Image.open(left).convert("RGB")
    second = Image.open(right).convert("RGB").resize(first.size)
    height = first.height
    band = (0, int(height * top_frac), first.width, height)
    diff = ImageChops.difference(first.crop(band), second.crop(band))
    hist = diff.histogram()
    total = sum((index % 256) * count for index, count in enumerate(hist))
    return total / (diff.width * diff.height * 3)


if __name__ == "__main__":
    unittest.main()
