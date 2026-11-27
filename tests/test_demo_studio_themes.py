"""
Tests for the theme engine: curated, generated, and custom themes, backdrops,
flow diagram styles, layout directions, and the theme tools.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Page checks are skipped when Chromium is missing.
"""

from __future__ import annotations

import json
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

_TMP = tempfile.mkdtemp(prefix="demo-studio-themes-")
os.environ["DEMO_STUDIO_HOME"] = _TMP
os.environ["DEMO_STUDIO_CACHE_DIR"] = str(Path(_TMP) / "creds")

from pydantic import ValidationError  # noqa: E402

from demo_studio_mcp import server  # noqa: E402
from demo_studio_mcp.binaries import chromium_executable  # noqa: E402
from demo_studio_mcp.flow_layout import layout_flow  # noqa: E402
from demo_studio_mcp.models import (  # noqa: E402
    BACKDROP_STYLES,
    BRAND_DEFAULTS,
    LEGACY_FONT,
    FlowScene,
    FlowSpec,
    Settings,
    TitleScene,
    theme_css,
)
from demo_studio_mcp.project_store import content_hash  # noqa: E402
from demo_studio_mcp.themes import BUILTIN, HARMONIES, MOODS, contrast, resolve_theme, scene_theme  # noqa: E402


def _json_block(text: str) -> dict:
    start = text.find("```json")
    body = text[start + len("```json") : text.find("```", start + 3)]
    return json.loads(body)


CHAIN = {
    "layout": "left_to_right",
    "nodes": [
        {"id": "a", "label": "Client", "icon": "browser"},
        {"id": "b", "label": "Gateway", "icon": "gateway"},
        {"id": "c", "label": "Service", "icon": "server"},
        {"id": "d", "label": "Database", "icon": "database"},
    ],
    "edges": [
        {"id": "e1", "from": "a", "to": "b", "label": "HTTPS"},
        {"id": "e2", "from": "b", "to": "c"},
        {"id": "e3", "from": "c", "to": "d"},
    ],
    "steps": [{"at": {"time_sec": 0.1}, "activate": ["a", "b"], "reveal_edges": ["e1", "e2", "e3"], "send_packets": ["e1"]}],
    "camera_mode": "static",
}

HUB = {
    "layout": "radial",
    "nodes": [{"id": "bus", "label": "Event Bus", "icon": "queue"}]
    + [{"id": f"s{index}", "label": f"Service {index}", "icon": "server"} for index in range(6)],
    "edges": [{"id": f"e{index}", "from": "bus", "to": f"s{index}"} for index in range(6)],
    "steps": [{"at": {"time_sec": 0.1}, "activate": ["bus"], "reveal_edges": [f"e{index}" for index in range(6)]}],
    "camera_mode": "static",
}


class ThemeEngineTests(unittest.TestCase):
    def test_legacy_themes_keep_their_colours(self):
        for name, brand in BRAND_DEFAULTS.items():
            css = theme_css(name)
            self.assertEqual(css["--bg"], brand["background"])
            self.assertEqual(css["--primary"], brand["primary"])
            self.assertEqual(css["--accent"], brand["accent"])
            self.assertEqual(css["--text"], brand["text"])

    def test_curated_themes_are_readable(self):
        self.assertGreaterEqual(len(BUILTIN), 20)
        for spec in BUILTIN.values():
            self.assertGreaterEqual(contrast(spec.palette.text, spec.palette.bg), 7, spec.name)
            self.assertGreaterEqual(contrast(spec.palette.text, spec.palette.card), 4.5, spec.name)

    def test_generated_names_resolve_to_readable_themes(self):
        spec = resolve_theme("gen-e6007e-light-triadic-aurora")
        self.assertEqual(spec.mode, "light")
        self.assertEqual(spec.palette.primary, "#E6007E")
        self.assertEqual(spec.backdrop.style, "aurora")
        rng = random.Random(7)
        for _ in range(150):
            color = f"{rng.randrange(0x1000000):06x}"
            for mode in ("dark", "light"):
                harmony = rng.choice(HARMONIES)
                spec = resolve_theme(f"gen-{color}-{mode}-{harmony}")
                palette = spec.palette
                self.assertGreaterEqual(contrast(palette.text, palette.bg), 7, spec.name)
                self.assertGreaterEqual(contrast(palette.muted, palette.bg), 4.5, spec.name)
                self.assertGreaterEqual(contrast(palette.primary, palette.bg), 3, spec.name)

    def test_every_mood_and_backdrop_resolves(self):
        for mood in MOODS:
            for mode in ("dark", "light"):
                spec = resolve_theme(f"mood-{mood}-{mode}")
                self.assertGreaterEqual(contrast(spec.palette.text, spec.palette.bg), 7, spec.name)
        for style in BACKDROP_STYLES:
            self.assertEqual(resolve_theme(f"gen-336699-dark-{style}").backdrop.style, style)

    def test_unknown_theme_suggests_close_names(self):
        with self.assertRaises(ValueError) as caught:
            resolve_theme("saas-drak")
        self.assertIn("saas-dark", str(caught.exception))
        with self.assertRaises(ValueError):
            resolve_theme("gen-zzzzzz")

    def test_old_projects_drop_stored_theme_colours(self):
        settings = Settings.model_validate(
            {"theme": "saas-light", "brand": BRAND_DEFAULTS["saas-light"], "font_family": LEGACY_FONT}
        )
        self.assertIsNone(settings.brand.primary)
        self.assertIsNone(settings.font_family)
        custom = Settings.model_validate({"theme": "saas-light", "brand": {**BRAND_DEFAULTS["saas-light"], "primary": "#E6007E"}})
        self.assertEqual(custom.brand.primary, "#E6007E")

    def test_scene_theme_override_ignores_project_brand(self):
        created = server.demo_create_project(name="Override", resolution="1280x720")
        project_id = _json_block(created)["project_id"]
        server.demo_update_project_settings(project_id=project_id, primary_color="#E6007E")
        project = server._store.load(project_id)
        plain = TitleScene(scene_id="t1", title="A")
        themed = TitleScene(scene_id="t2", title="B", theme_override="terminal")
        self.assertEqual(scene_theme(project, plain).css["--primary"], "#E6007E")
        self.assertEqual(scene_theme(project, themed).css["--primary"], "#22C55E")

    def test_project_and_scene_style_overrides_layer(self):
        created = server.demo_create_project(name="Layers", theme="saas-dark", resolution="1280x720")
        project_id = _json_block(created)["project_id"]
        result = server.demo_update_project_settings(
            project_id=project_id,
            backdrop='{"style": "grid", "animated": true}',
            flow_style='{"edge": {"curve": "elbow"}}',
        )
        self.assertTrue(result.startswith("✅"), result)
        project = server._store.load(project_id)
        spec = FlowSpec.model_validate({**CHAIN, "style": {"edge": {"arrow": True}}})
        scene = FlowScene(scene_id="f1", title="F", flow_spec=spec, backdrop={"intensity": 0.9})
        looks = scene_theme(project, scene)
        self.assertEqual(looks.backdrop["style"], "grid")
        self.assertTrue(looks.backdrop["animated"])
        self.assertEqual(looks.backdrop["intensity"], 0.9)
        self.assertEqual(looks.flow_style["edge"]["curve"], "elbow")
        self.assertTrue(looks.flow_style["edge"]["arrow"])
        self.assertTrue(server.demo_update_project_settings(project_id=project_id, backdrop='{"style": "lava"}').startswith("❌"))
        self.assertTrue(server.demo_update_project_settings(project_id=project_id, flow_style='{"wire": {}}').startswith("❌"))
        server.demo_update_project_settings(project_id=project_id, backdrop="theme")
        self.assertIsNone(server._store.load(project_id).settings.backdrop)

    def test_invalid_styles_are_rejected(self):
        with self.assertRaises(ValidationError):
            FlowSpec.model_validate({**CHAIN, "style": {"edge": {"curve": "zigzag"}}})
        with self.assertRaises(ValidationError):
            FlowSpec.model_validate({**CHAIN, "layout": "diagonal"})
        with self.assertRaises(ValidationError):
            TitleScene(scene_id="t", title="T", backdrop={"style": "lava"})


class LayoutDirectionTests(unittest.TestCase):
    def test_right_to_left_and_bottom_to_top_mirror(self):
        ltr = {box.id: box for box in layout_flow(FlowSpec.model_validate(CHAIN), 1920, 1080).nodes}
        rtl = {box.id: box for box in layout_flow(FlowSpec.model_validate({**CHAIN, "layout": "right_to_left"}), 1920, 1080).nodes}
        self.assertLess(ltr["a"].x, ltr["d"].x)
        self.assertGreater(rtl["a"].x, rtl["d"].x)
        self.assertAlmostEqual(rtl["a"].x, 1920 - ltr["a"].x, places=3)
        ttb = {box.id: box for box in layout_flow(FlowSpec.model_validate({**CHAIN, "layout": "top_to_bottom"}), 1920, 1080).nodes}
        btt = {box.id: box for box in layout_flow(FlowSpec.model_validate({**CHAIN, "layout": "bottom_to_top"}), 1920, 1080).nodes}
        self.assertLess(ttb["a"].y, ttb["d"].y)
        self.assertGreater(btt["a"].y, btt["d"].y)

    def test_radial_puts_the_hub_in_the_middle(self):
        laid = layout_flow(FlowSpec.model_validate(HUB), 1920, 1080)
        boxes = {box.id: box for box in laid.nodes}
        self.assertEqual((boxes["bus"].x, boxes["bus"].y), (960, 540))
        for index in range(6):
            box = boxes[f"s{index}"]
            self.assertGreater(abs(box.x - 960) + abs(box.y - 540), 200)


class ThemeToolTests(unittest.TestCase):
    def test_create_list_use_and_delete_a_custom_theme(self):
        result = server.demo_create_theme(
            name="acme-dark",
            base_color="#E6007E",
            mode="dark",
            harmony="complementary",
            backdrop='{"style": "aurora", "animated": true}',
            edge_style='{"curve": "elbow", "arrow": true}',
            heading_font="serif",
        )
        self.assertTrue(result.startswith("✅"), result)
        spec = resolve_theme("acme-dark")
        self.assertEqual(spec.palette.primary, "#E6007E")
        self.assertEqual(spec.edge.curve, "elbow")
        self.assertIn("acme-dark", server.demo_list_themes(query="custom"))
        self.assertTrue(server.demo_create_theme(name="acme-dark", base_color="#000000").startswith("❌"))

        created = server.demo_create_project(name="Custom", theme="acme-dark", resolution="1280x720")
        self.assertTrue(created.startswith("✅"), created)
        project_id = _json_block(created)["project_id"]
        project = server._store.load(project_id)
        scene = TitleScene(scene_id="t1", title="A")
        before = content_hash(project, scene, "v", "edge")
        changed = server.demo_create_theme(name="acme-dark", extends="acme-dark", palette='{"primary": "#00B4E6"}', overwrite=True)
        self.assertTrue(changed.startswith("✅"), changed)
        self.assertNotEqual(content_hash(project, scene, "v", "edge"), before)

        preview = server.demo_delete_theme(name="acme-dark")
        self.assertIn("Confirmation required", preview)
        self.assertIn(project_id, preview)
        self.assertTrue(server.demo_delete_theme(name="acme-dark", confirm=True).startswith("✅"))
        with self.assertRaises(ValueError):
            resolve_theme("acme-dark")

    def test_create_theme_rejects_bad_input(self):
        self.assertTrue(server.demo_create_theme(name="saas-dark", base_color="#123456").startswith("❌"))
        self.assertTrue(server.demo_create_theme(name="gen-abc", base_color="#123456").startswith("❌"))
        self.assertTrue(server.demo_create_theme(name="Bad Name", base_color="#123456").startswith("❌"))
        self.assertTrue(server.demo_create_theme(name="x1", base_color="magenta").startswith("❌"))
        self.assertTrue(server.demo_create_theme(name="x2", extends="saas-dark", font="Arial; } body {").startswith("❌"))
        self.assertTrue(server.demo_create_theme(name="x3", extends="saas-dark", palette='{"bg": "url(x)"}').startswith("❌"))
        self.assertTrue(server.demo_create_theme(name="x4").startswith("❌"))
        self.assertTrue(server.demo_delete_theme(name="saas-dark", confirm=True).startswith("❌"))

    def test_low_contrast_theme_warns(self):
        result = server.demo_create_theme(name="murky", extends="saas-dark", palette='{"text": "#1A1F33"}')
        self.assertTrue(result.startswith("⚠️"), result)
        self.assertIn("low contrast", result)

    def test_scene_tools_validate_theme_names(self):
        created = server.demo_create_project(name="Scenes", resolution="1280x720")
        project_id = _json_block(created)["project_id"]
        self.assertTrue(server.demo_add_title_scene(project_id=project_id, title="T", theme_override="nope").startswith("❌"))
        added = server.demo_add_title_scene(
            project_id=project_id, title="T", theme_override="royal", layout="split", backdrop='{"style": "bokeh"}'
        )
        self.assertTrue(added.startswith("✅"), added)
        scene_id = _json_block(added)["scene_id"]
        self.assertTrue(server.demo_update_scene(project_id=project_id, scene_id=scene_id, patch='{"theme_override": "nope"}').startswith("❌"))
        self.assertTrue(server.demo_update_scene(project_id=project_id, scene_id=scene_id, patch='{"theme_override": "mood-calm-light"}').startswith("✅"))
        self.assertTrue(server.demo_add_flow_diagram_scene(project_id=project_id, title="F", flow_spec=json.dumps(CHAIN), theme="nope").startswith("❌"))
        self.assertTrue(server.demo_create_project(name="Bad", theme="nope").startswith("❌"))


class ThemePageTests(unittest.TestCase):
    def setUp(self):
        if not chromium_executable():
            self.skipTest("Playwright Chromium is not installed")

    def _project(self, theme: str):
        created = server.demo_create_project(name="Page", theme=theme, resolution="1280x720")
        return server._store.load(_json_block(created)["project_id"])

    def _open(self, playwright, html: Path):
        from demo_studio_mcp.binaries import launch_browser

        browser = launch_browser(playwright, headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1)
        page.goto(html.as_uri())
        page.wait_for_function("() => window.__ready === true", timeout=20000)
        return browser, page

    def _seek(self, page, t: float) -> None:
        page.evaluate("(t) => window.seekTo(t)", t)
        page.wait_for_function("() => window.__ready === true")

    def test_animated_backdrop_moves_and_disables_still_frames(self):
        from playwright.sync_api import sync_playwright

        from demo_studio_mcp.flow_renderer import render_title_html

        project = self._project("midnight-aurora")
        folder = Path(project.folder) / "scenes" / "anim"
        html = render_title_html(project, TitleScene(scene_id="anim", title="Hello"), 4.0, folder)
        still_folder = Path(project.folder) / "scenes" / "still"
        still = render_title_html(project, TitleScene(scene_id="still", title="Hello", backdrop={"animated": False}), 4.0, still_folder)
        with sync_playwright() as playwright:
            browser, page = self._open(playwright, html)
            self.assertIsNone(page.evaluate("() => (typeof window.__staticFrom === 'number') ? window.__staticFrom : null"))
            self._seek(page, 1.5)
            first = page.screenshot(type="png")
            self._seek(page, 3.5)
            second = page.screenshot(type="png")
            self.assertNotEqual(first, second)
            browser.close()
            browser, page = self._open(playwright, still)
            self.assertIsNotNone(page.evaluate("() => (typeof window.__staticFrom === 'number') ? window.__staticFrom : null"))
            browser.close()

    def test_every_backdrop_style_draws(self):
        from playwright.sync_api import sync_playwright

        from demo_studio_mcp.flow_renderer import render_title_html

        project = self._project("saas-dark")
        with sync_playwright() as playwright:
            for style in BACKDROP_STYLES:
                scene = TitleScene(scene_id=f"bd-{style}", title=style, backdrop={"style": style, "animated": True, "vignette": True, "grain": True})
                html = render_title_html(project, scene, 3.0, Path(project.folder) / "scenes" / scene.scene_id)
                browser, page = self._open(playwright, html)
                errors = []
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                self._seek(page, 1.0)
                self.assertTrue(page.evaluate("() => !!document.getElementById('bd')"), style)
                self.assertEqual(errors, [], style)
                browser.close()

    def test_flow_styles_and_directions_render_in_frame(self):
        from playwright.sync_api import sync_playwright

        from demo_studio_mcp.flow_renderer import render_flow_html

        project = self._project("blueprint")
        cases = [
            ("rtl", {**CHAIN, "layout": "right_to_left", "style": {"edge": {"dash": "dashed", "flow": True}, "packet": {"shape": "diamond"}}}),
            ("radial", {**HUB, "style": {"node": {"shape": "pill", "fill": "glass"}, "edge": {"curve": "straight"}}}),
            ("btt", {**CHAIN, "layout": "bottom_to_top", "style": {"edge": {"dash": "dotted"}, "packet": {"shape": "ring"}}}),
            ("fork", {**CHAIN, "edges": [{"id": "e1", "from": "a", "to": "b"}, {"id": "e2", "from": "a", "to": "c"}, {"id": "e3", "from": "a", "to": "d"}]}),
        ]
        with sync_playwright() as playwright:
            for name, spec in cases:
                scene = FlowScene(scene_id=f"flow-{name}", title=name, flow_spec=FlowSpec.model_validate(spec))
                html = render_flow_html(project, scene, 3.0, Path(project.folder) / "scenes" / scene.scene_id)
                browser, page = self._open(playwright, html)
                self._seek(page, 2.0)
                boxes = page.evaluate(
                    "() => DATA.nodes.map((n) => { const r = document.querySelector('#node-' + n.id + ' .node-card').getBoundingClientRect();"
                    " return {id: n.id, x: r.x, y: r.y, w: r.width, h: r.height}; })"
                )
                for box in boxes:
                    self.assertGreaterEqual(box["x"], -1, (name, box))
                    self.assertGreaterEqual(box["y"], -1, (name, box))
                    self.assertLessEqual(box["x"] + box["w"], 1281, (name, box))
                    self.assertLessEqual(box["y"] + box["h"], 721, (name, box))
                by_id = {box["id"]: box for box in boxes}
                first_edge = page.evaluate("() => document.querySelector('.edge')")
                self.assertIsNotNone(first_edge)
                if name == "rtl":
                    self.assertGreater(by_id["a"]["x"], by_id["d"]["x"])
                    self.assertEqual(page.evaluate("() => document.getElementById('edge-e1').getAttribute('marker-end')"), "url(#arrow)")
                    dash = page.evaluate("() => document.getElementById('edge-e1').style.strokeDasharray")
                    self.assertTrue(dash and dash != "none", dash)
                    offset_a = page.evaluate("() => document.getElementById('edge-e1').style.strokeDashoffset")
                    self._seek(page, 2.3)
                    offset_b = page.evaluate("() => document.getElementById('edge-e1').style.strokeDashoffset")
                    self.assertNotEqual(offset_a, offset_b)
                    self.assertEqual(page.evaluate("() => document.querySelector('#pkt-e1-0 .shape').tagName"), "polygon")
                    path = page.evaluate("() => document.getElementById('edge-e2').getAttribute('d')")
                    self.assertNotIn("C", path)
                if name == "radial":
                    hub = by_id["bus"]
                    self.assertAlmostEqual(hub["x"] + hub["w"] / 2, 640, delta=40)
                    self.assertAlmostEqual(hub["y"] + hub["h"] / 2, 360, delta=40)
                    rx = page.evaluate("() => Number(document.querySelector('#node-bus .node-card').getAttribute('rx'))")
                    height = page.evaluate("() => Number(document.querySelector('#node-bus .node-card').getAttribute('height'))")
                    self.assertAlmostEqual(rx, height / 2, delta=0.5)
                    self.assertTrue(page.evaluate("() => document.getElementById('surface').classList.contains('fill-glass')"))
                if name == "btt":
                    self.assertGreater(by_id["a"]["y"], by_id["d"]["y"])
                    self.assertEqual(page.evaluate("() => document.querySelector('#edge-e1').style.strokeLinecap"), "round")
                if name == "fork":
                    paths = page.evaluate("() => ['e1', 'e2', 'e3'].map((id) => document.getElementById('edge-' + id).getAttribute('d'))")
                    self.assertTrue(any("Q" in path for path in paths), paths)
                browser.close()

    def test_background_image_shows_through(self):
        from PIL import Image
        from playwright.sync_api import sync_playwright

        from demo_studio_mcp.flow_renderer import render_title_html

        project = self._project("saas-dark")
        image = Path(project.folder) / "assets" / "red.png"
        Image.new("RGB", (64, 36), (255, 0, 0)).save(image)
        scene = TitleScene(scene_id="bgimg", title="Hi", background_path="assets/red.png", background_dim=0.2)
        html = render_title_html(project, scene, 2.0, Path(project.folder) / "scenes" / "bgimg")
        with sync_playwright() as playwright:
            browser, page = self._open(playwright, html)
            self._seek(page, 1.0)
            shot = Path(project.folder) / "bgimg.png"
            page.screenshot(path=str(shot))
            browser.close()
        with Image.open(shot) as frame:
            red, green, blue = frame.convert("RGB").getpixel((10, 10))
        self.assertGreater(red, 150)
        self.assertLess(green, 80)

    def test_title_layouts_render(self):
        from playwright.sync_api import sync_playwright

        from demo_studio_mcp.flow_renderer import render_title_html

        project = self._project("royal")
        with sync_playwright() as playwright:
            for layout in ("center", "left", "split"):
                scene = TitleScene(scene_id=f"title-{layout}", title="Launch", badge_text="New", layout=layout)
                html = render_title_html(project, scene, 3.0, Path(project.folder) / "scenes" / scene.scene_id)
                browser, page = self._open(playwright, html)
                self._seek(page, 2.0)
                has_panel = page.evaluate("() => !!document.querySelector('.panel')")
                self.assertEqual(has_panel, layout == "split")
                align = page.evaluate("() => getComputedStyle(document.querySelector('.card')).textAlign")
                self.assertEqual(align, "center" if layout == "center" else "left")
                browser.close()

    def test_preview_theme_writes_a_png(self):
        result = server.demo_preview_theme(theme="gen-0ea5e9-light-complementary-waves", kind="flow")
        self.assertTrue(result.startswith("✅"), result)
        png = Path(_json_block(result)["png"])
        self.assertTrue(png.is_file())
        self.assertEqual(png.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        self.assertTrue(server.demo_preview_theme(theme="nope").startswith("❌"))


if __name__ == "__main__":
    unittest.main()
