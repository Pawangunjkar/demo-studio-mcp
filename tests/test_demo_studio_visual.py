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
SRC = ROOT / "src"
for _path in (ROOT, SRC):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

_HOME = tempfile.mkdtemp(prefix="demo-studio-visual-")
os.environ["DEMO_STUDIO_HOME"] = _HOME
os.environ["DEMO_STUDIO_CACHE_DIR"] = str(Path(_HOME) / "creds")

from demo_studio_mcp.binaries import chromium_executable, resolve_ffmpeg  # noqa: E402
from demo_studio_mcp.models import WordTiming  # noqa: E402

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
            "at": {"time_sec": 2.4},
            "activate": ["db"],
            "reveal_edges": ["e1", "e2", "e3"],
            "camera": "db",
            "caption": "Stored",
        },
        {"at": {"time_sec": 4.5}, "activate": ["svc"], "camera": "svc", "caption": "Service"},
    ],
}
SCRIPT = "A user clicks Place Order. The gateway stores the row."


def _need_media(test: unittest.TestCase) -> None:
    if not resolve_ffmpeg():
        test.skipTest("ffmpeg is not installed")
    if not chromium_executable():
        test.skipTest("Playwright Chromium is not installed")


def _fake_speech(provider, text: str, voice: str, out_path: Path, prosody: dict | None = None):
    del provider, voice, prosody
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
        from demo_studio_mcp import render_tools
        from demo_studio_mcp import server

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

        from demo_studio_mcp.binaries import launch_browser

        html = self.html_on
        offsets = {}
        with sync_playwright() as playwright:
            browser = launch_browser(playwright, headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1)
            page.goto(html.as_uri())
            page.wait_for_function("() => window.__ready === true")
            for timestamp, node_id in ((1.9, "client"), (3.4, "db")):
                page.evaluate("(t) => window.seekTo(t)", timestamp)
                page.wait_for_function("() => window.__ready === true")
                box = page.locator(f"#node-{node_id}").bounding_box()
                dx = abs((box["x"] + box["width"] / 2) - 640) / 1280
                dy = abs((box["y"] + box["height"] / 2) - 360) / 720
                offsets[node_id] = (dx, dy)
                self.assertLess(dx, 0.06, f"{node_id} x offset {dx:.3f}")
                self.assertLess(dy, 0.06, f"{node_id} y offset {dy:.3f}")
            browser.close()
        self.assertTrue(offsets, "camera offsets were not measured")

    def test_step_caption_and_glow(self):
        from playwright.sync_api import sync_playwright

        from demo_studio_mcp import binaries

        html = self.html_on
        with sync_playwright() as playwright:
            browser = binaries.launch_browser(playwright)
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
            page.evaluate("(t) => window.seekTo(t)", 2.7)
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
        self.assertLess(mean, 18, f"burned captions changed the bottom of the frame (mean diff {mean:.3f})")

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
        self.assertLessEqual(box_height, 0.12, f"caption height {box_height:.3f}")
        self.assertGreaterEqual(box_top, 0.78, f"caption top {box_top:.3f}")

    def test_long_labels_fit_and_clear_the_edge(self):
        spec = {
            "layout": "left_to_right",
            "nodes": [
                {"id": "pay", "label": "Payment Authorization Service", "subtitle": "PCI zone", "icon": "lock"},
                {"id": "db", "label": "PostgreSQL Primary", "icon": "database"},
            ],
            "edges": [{"id": "e1", "from": "pay", "to": "db", "label": "SQL", "packets": 1}],
            "steps": [
                {"at": {"time_sec": 0.2}, "activate": ["pay"], "reveal_edges": ["e1"], "camera": "pay", "caption": "Authorize"},
                {"at": {"time_sec": 2.0}, "activate": ["db"], "camera": "db", "caption": "Stored"},
            ],
        }
        page = self._open_flow(spec, 6.0)
        try:
            page.evaluate("(t) => window.seekTo(t)", 0.4)
            page.wait_for_function("() => window.__ready === true")
            measured = page.evaluate(
                """() => {
                  const nodes = DATA.nodes.map((node) => {
                    const card = document.querySelector("#node-" + node.id + " .node-card").getBoundingClientRect();
                    const label = document.querySelector("#node-" + node.id + " .node-label").getBoundingClientRect();
                    const subEl = document.querySelector("#node-" + node.id + " .node-sub");
                    const sub = subEl ? subEl.getBoundingClientRect() : null;
                    return {
                      id: node.id,
                      card: {x: card.x, y: card.y, w: card.width, h: card.height},
                      label: {x: label.x, y: label.y, w: label.width, h: label.height},
                      sub: sub ? {x: sub.x, y: sub.y, w: sub.width, h: sub.height} : null
                    };
                  });
                  const path = document.getElementById("edge-e1");
                  const text = document.getElementById("label-e1").getBoundingClientRect();
                  const mid = path.getPointAtLength(path.getTotalLength() / 2);
                  const screen = new DOMPoint(mid.x, mid.y).matrixTransform(path.getScreenCTM());
                  return {nodes, dist: Math.hypot((text.x + text.width / 2) - screen.x, (text.y + text.height / 2) - screen.y), height: DATA.height};
                }"""
            )
        finally:
            self._close_flow(page)
        limit = 10 * (measured["height"] / 1080)
        cards = []
        for node in measured["nodes"]:
            cards.append(node["card"])
            for key in ("label", "sub"):
                box = node[key]
                if not box:
                    continue
                self.assertGreaterEqual(box["x"], node["card"]["x"] - 1, node["id"])
                self.assertGreaterEqual(box["y"], node["card"]["y"] - 1, node["id"])
                self.assertLessEqual(box["x"] + box["w"], node["card"]["x"] + node["card"]["w"] + 1, node["id"])
                self.assertLessEqual(box["y"] + box["h"], node["card"]["y"] + node["card"]["h"] + 1, node["id"])
        overlap = min(cards[0]["x"] + cards[0]["w"], cards[1]["x"] + cards[1]["w"]) - max(cards[0]["x"], cards[1]["x"])
        self.assertLessEqual(overlap, 1)
        self.assertGreaterEqual(measured["dist"], limit - 0.5)

    def test_overview_keeps_every_node_in_frame(self):
        from playwright.sync_api import sync_playwright

        from demo_studio_mcp import binaries

        with sync_playwright() as playwright:
            browser = binaries.launch_browser(playwright)
            page = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1)
            page.goto(self.html_on.as_uri())
            page.wait_for_function("() => window.__ready === true")
            duration = page.evaluate("() => DATA.duration")
            for timestamp in (0.4, duration - 0.3):
                page.evaluate("(t) => window.seekTo(t)", timestamp)
                page.wait_for_function("() => window.__ready === true")
                boxes = page.evaluate(
                    """() => DATA.nodes.map((node) => {
                      const box = document.querySelector("#node-" + node.id + " .node-card").getBoundingClientRect();
                      return {id: node.id, x: box.x, y: box.y, w: box.width, h: box.height};
                    })"""
                )
                self._assert_overview(boxes, 1280, 720)
            browser.close()

    def test_three_node_gaps_fill_and_clear_chips(self):
        spec = {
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
                {"at": {"time_sec": 0.2}, "activate": ["client"], "reveal_edges": ["e1"], "camera": "client", "caption": "Place order"},
                {"at": {"time_sec": 2.2}, "activate": ["db"], "reveal_edges": ["e2"], "camera": "db", "caption": "Stored"},
            ],
        }
        self._assert_flow_gaps_and_chips(spec)

    def test_four_node_gaps_fill_and_clear_chips(self):
        from examples.build_sample_demo import FLOW as SAMPLE_FLOW

        self._assert_flow_gaps_and_chips(
            SAMPLE_FLOW,
            narration_script="A user clicks Place Order. The gateway forwards the request. The order service stores the row.",
        )

    def _assert_flow_gaps_and_chips(self, spec: dict, narration_script: str | None = None) -> None:
        page = self._open_flow(spec, 6.0, narration_script=narration_script)
        try:
            page.evaluate("(t) => window.seekTo(t)", 0.4)
            page.wait_for_function("() => window.__ready === true")
            measured = page.evaluate(
                """() => {
                  const cards = DATA.nodes.map((node) => {
                    const box = document.querySelector("#node-" + node.id + " .node-card").getBoundingClientRect();
                    const label = document.querySelector("#node-" + node.id + " .node-label").getBoundingClientRect();
                    return {id: node.id, x: box.x, y: box.y, w: box.width, h: box.height, labelH: label.height};
                  });
                  const chips = Array.from(document.querySelectorAll(".edge-chip rect")).map((rect) => {
                    const box = rect.getBoundingClientRect();
                    return {x: box.x, y: box.y, w: box.width, h: box.height};
                  });
                  return {cards, chips};
                }"""
            )
        finally:
            self._close_flow(page)
        self._assert_overview(measured["cards"], 1280, 720)
        for card in measured["cards"]:
            self.assertGreaterEqual(card["labelH"] / 720, 0.022, card["id"])
        for chip in measured["chips"]:
            for card in measured["cards"]:
                self.assertFalse(_intersects(chip, card), f"chip overlaps {card['id']}")

    def test_output_folder_keeps_only_deliverables(self):
        created = self.server.demo_create_project(
            name="Clean Out", theme="saas-dark", aspect_ratio="16:9", fps=24, resolution="1280x720"
        )
        project_id = _json_block(created)["project_id"]
        added = self.server.demo_add_title_scene(
            project_id=project_id, title="Clean output", narration_script="Hello there.", style="intro"
        )
        self.assertTrue(added.startswith("✅"), added)
        result = asyncio.run(
            self.server.demo_render_project(project_id=project_id, async_mode=False, transition_type="none")
        )
        self.assertIn("Render finished", result, result)
        payload = _json_block(result)
        out = Path(payload["mp4"]).parent
        names = sorted(path.name for path in out.iterdir() if path.is_file())
        expect = sorted([Path(payload["mp4"]).name, Path(payload["srt"]).name, Path(payload["timeline"]).name])
        self.assertEqual(names, expect, names)
        work = Path(self.server._store.load(project_id).folder) / "scenes" / "_compose"
        leftover = [path.name for path in work.rglob("*")] if work.exists() else []
        self.assertEqual(leftover, [], leftover)

    def _assert_overview(self, boxes, width, height) -> None:
        for box in boxes:
            self.assertGreaterEqual(box["x"], -2, box["id"])
            self.assertGreaterEqual(box["y"], -2, box["id"])
            self.assertLessEqual(box["x"] + box["w"], width + 2, box["id"])
            self.assertLessEqual(box["y"] + box["h"], height + 2, box["id"])
        span = max(box["x"] + box["w"] for box in boxes) - min(box["x"] for box in boxes)
        self.assertGreaterEqual(span / width, 0.70, f"diagram span {span:.1f}")
        ordered = sorted(boxes, key=lambda box: box["x"])
        for left, right in zip(ordered, ordered[1:]):
            gap = right["x"] - (left["x"] + left["w"])
            self.assertGreaterEqual(gap / width, 0.12, f"{left['id']} to {right['id']} gap {gap:.1f}")

    def test_static_camera_holds_the_fitted_overview(self):
        spec = json.loads(json.dumps(FLOW))
        spec["camera_mode"] = "static"
        for node in spec["nodes"]:
            node["label"] = node["label"] + " With A Longer Name"
        page = self._open_flow(spec, 4.0)
        try:
            transforms = []
            boxes = []
            for timestamp in (0.2, 1.5, 3.2):
                page.evaluate("(t) => window.seekTo(t)", timestamp)
                page.wait_for_function("() => window.__ready === true")
                transforms.append(page.evaluate("() => document.getElementById('camera').getAttribute('transform')"))
                boxes = page.evaluate(
                    """() => DATA.nodes.map((node) => {
                      const box = document.querySelector("#node-" + node.id + " .node-card").getBoundingClientRect();
                      return {id: node.id, x: box.x, y: box.y, w: box.width, h: box.height};
                    })"""
                )
        finally:
            self._close_flow(page)
        self.assertEqual(len(set(transforms)), 1, transforms)
        for box in boxes:
            self.assertGreaterEqual(box["x"], -1, box)
            self.assertGreaterEqual(box["y"], -1, box)
            self.assertLessEqual(box["x"] + box["w"], 1281, box)
            self.assertLessEqual(box["y"] + box["h"], 721, box)

    def test_node_subtitles_have_a_readable_screen_size(self):
        spec = json.loads(json.dumps(FLOW))
        for node in spec["nodes"]:
            node["subtitle"] = "Adopted"
        page = self._open_flow(spec, 4.0)
        try:
            page.evaluate("(t) => window.seekTo(t)", 0.1)
            page.wait_for_function("() => window.__ready === true")
            sizes = page.evaluate(
                """() => DATA.nodes.map((node) => {
                  const sub = document.querySelector("#node-" + node.id + " .node-sub");
                  const card = document.querySelector("#node-" + node.id + " .node-card").getBoundingClientRect();
                  const screen = parseFloat(getComputedStyle(sub).fontSize) * sub.getScreenCTM().a;
                  const box = sub.getBoundingClientRect();
                  return {id: node.id, screen: screen, subBottom: box.bottom, cardBottom: card.bottom};
                })"""
            )
        finally:
            self._close_flow(page)
        for item in sizes:
            self.assertGreaterEqual(item["screen"], 720 * 0.02 - 0.3, item)
            self.assertLessEqual(item["subBottom"], item["cardBottom"] + 1, item)

    def _open_flow(self, spec: dict, duration: float, narration_script: str | None = None):
        from playwright.sync_api import sync_playwright

        from demo_studio_mcp.binaries import launch_browser
        from demo_studio_mcp.flow_renderer import render_flow_html

        added = self.server.demo_add_flow_diagram_scene(
            project_id=self.project_id,
            title="Measured",
            flow_spec=json.dumps(spec),
            narration_script=narration_script,
        )
        self.assertTrue(added.startswith("✅"), added)
        scene_id = added.split("scene_id: ")[1].splitlines()[0].strip()
        project = self.server._store.load(self.project_id)
        scene = next(item for item in project.scenes if item.scene_id == scene_id)
        folder = Path(self.server._store.folder_of(project)) / "scenes" / scene_id
        html = render_flow_html(project, scene, duration, folder)
        playwright = sync_playwright().start()
        browser = launch_browser(playwright, headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1)
        page.goto(html.as_uri())
        page.wait_for_function("() => window.__ready === true", timeout=15000)
        page._driver = playwright
        return page

    def _close_flow(self, page) -> None:
        driver = getattr(page, "_driver", None)
        page.context.browser.close()
        if driver:
            driver.stop()


def _intersects(left: dict, right: dict) -> bool:
    return (
        left["x"] < right["x"] + right["w"]
        and left["x"] + left["w"] > right["x"]
        and left["y"] < right["y"] + right["h"]
        and left["y"] + left["h"] > right["y"]
    )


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
