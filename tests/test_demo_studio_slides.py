"""
Tests for the slide templates, the per-line narration clock, storyboards,
draft renders, timeline.json, and the review tools.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Page captures are skipped when Chromium is missing; nothing calls a real TTS service.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
import wave
from array import array
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

_TMP = tempfile.mkdtemp(prefix="demo-studio-slides-")
os.environ["DEMO_STUDIO_HOME"] = _TMP
os.environ["DEMO_STUDIO_CACHE_DIR"] = str(Path(_TMP) / "creds")

from pydantic import ValidationError  # noqa: E402

from demo_studio_mcp import narration, render_tools, review_tools, server  # noqa: E402
from demo_studio_mcp.binaries import chromium_executable, resolve_ffmpeg  # noqa: E402
from demo_studio_mcp.flow_renderer import capture_html_png, render_slide_html  # noqa: E402
from demo_studio_mcp.models import StepAt, WordTiming, parse_scene  # noqa: E402
from demo_studio_mcp.slides import scene_underlay  # noqa: E402

_STORE = server._store


def _json_block(text: str) -> dict:
    start = text.find("```json")
    body = text[start + len("```json") : text.find("```", start + 3)]
    return json.loads(body)


def _project(name: str, resolution: str = "1280x720") -> str:
    """resolution is 1280x720 or 1920x1080 (16:9)."""
    created = server.demo_create_project(name=name, resolution=resolution)
    return _json_block(created)["project_id"]


def _video(path: Path, seconds: float = 4, size: str = "640x360") -> Path:
    cmd = [resolve_ffmpeg(), "-y", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=30:duration={seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True, capture_output=True)
    return path


STORY = {
    "type": "story", "title": "How it works", "subtitle": "One question in, one answer out",
    "cards": [
        {"id": "cust", "title": "Customer", "icon": "user", "color": "accent"},
        {"id": "core", "title": "Cognitive Core", "icon": "spark", "color": "primary", "items": [{"text": "Billing Care Agent"}, {"text": "Sales Agent"}]},
        {"id": "ces", "title": "CES Classic", "icon": "layers", "color": "warning", "badge": {"text": "CORE UNCHANGED", "icon": "lock", "color": "success"}},
    ],
    "links": [{"id": "l1", "from": "cust", "to": "core"}, {"id": "l2", "from": "core", "to": "ces"}],
    "bubbles": [{"id": "q", "text": "Has my bill gone up?", "card": "cust", "color": "accent"}],
    "counters": [{"id": "calls", "template": "{n} calls", "final_text": "7-8 calls", "link": "l2"}],
    "banner": [{"text": "One question", "color": "accent"}, {"text": "One answer", "color": "success"}],
    "steps": [
        {"at": {"sentence": 0}, "focus": ["cust"], "show": ["q"], "send": [{"link": "l1"}]},
        {"at": {"sentence": 1}, "focus": ["core", "ces"], "send": [{"link": "l2", "count": 4, "counter": "calls"}]},
    ],
    "narration_lines": ["A customer asks a question.", "The agent fetches what it needs from Classic."],
}
TIMELINE = {
    "type": "timeline", "title": "Where we are", "today": 1.5,
    "milestones": [
        {"title": "Billing Care", "status": "ADOPTED", "text": "Live", "at": {"sentence": 0}},
        {"title": "Sales", "status": "ADOPTED", "text": "Live", "at": {"sentence": 0, "frac": 0.5}},
        {"title": "Customer 360", "status": "PILOT", "text": "In build", "at": {"sentence": 1}},
    ],
    "narration_lines": ["Billing Care and Sales are adopted.", "Customer 360 is in pilot."],
}
PROCESS = {
    "type": "process_kpi", "title": "Built for speed",
    "steps": [{"title": "Classic service", "icon": "server"}, {"title": "AI code generation", "icon": "spark", "highlight": True}, {"title": "Production API", "icon": "check"}],
    "stats": [{"value": "1 week", "label": "per API", "color": "warning"}, {"value": "1 month", "label": "per agent", "blocks": 5, "blocks_optional": 1, "block_label": "API"}],
    "footnote": "ESTIMATE",
    "narration_lines": ["We built it for speed.", "One week per API."],
}
TILES = {
    "type": "tiles", "title": "Why it matters", "subtitle": "Value for our customers",
    "tiles": [
        {"title": "Instant answers, 24×7", "text": "Accurate, in plain language, any time of day", "icon": "bolt", "color": "accent"},
        {"title": "Fewer billing calls", "text": "Care teams focus on the complex cases", "icon": "headset", "color": "primary"},
        {"title": "More of the right offers", "text": "Every sales chat ends with a best-fit plan", "icon": "shop", "color": "warning"},
        {"title": "Low risk", "text": "No change to the Classic core", "icon": "lock", "color": "success"},
    ],
    "narration_lines": ["Why does this matter?", "Instant answers.", "Fewer calls.", "The right offer.", "And low risk."],
}
BULLETS = {
    "type": "bullets", "title": "What you get", "style": "list",
    "items": [
        {"text": "Set up in minutes", "sub": "No code, no install", "icon": "bolt"},
        {"text": "Works with your stack", "icon": "integration"},
        {"text": "Enterprise-grade security", "icon": "shield"},
    ],
    "narration_lines": ["Here is what you get.", "Set up in minutes.", "It works with your stack.", "And it is secure."],
}
COMPARE = {
    "type": "compare", "title": "Before and after", "highlight": 1,
    "columns": [{"title": "Before", "icon": "clock"}, {"title": "With Acme", "icon": "bolt"}],
    "rows": [{"label": "Setup time", "cells": ["2 weeks", "10 minutes"]}, {"label": "Self-service", "cells": ["no", "yes"]}, {"label": "Audit trail", "cells": ["partial", "yes"]}],
    "narration_lines": ["Setup took two weeks.", "Customers serve themselves.", "Every step is audited."],
}
CHART = {
    "type": "chart", "title": "Resolution time", "kind": "column", "unit": "min", "highlight": 2, "caption": "7x faster",
    "points": [{"label": "2023", "value": 42}, {"label": "2024", "value": 18}, {"label": "2025", "value": 6}],
    "narration_lines": ["42 minutes.", "18 minutes.", "6 minutes today."],
}
DONUT = {
    "type": "chart", "title": "Where tickets come from", "kind": "donut", "highlight": 0,
    "points": [{"label": "Billing", "value": 46}, {"label": "Plan changes", "value": 22}, {"label": "Technical", "value": 18}, {"label": "Other", "value": 14}],
    "narration_lines": ["Mostly billing."],
}
QUOTE = {
    "type": "quote", "title": "What customers say", "quote": "We cut our support costs by 40% in the first quarter.",
    "author": "Dana Lee", "role": "COO, Northwind", "emphasis": ["40%"],
    "narration_lines": ["We cut our support costs by forty percent in the first quarter."],
}
CODE = {
    "type": "code", "title": "Three lines to integrate", "language": "python", "file_name": "app.py",
    "code": "from acme import Client\n\nclient = Client(api_key=KEY)  # once\nclient.send(order)",
    "steps": [{"lines": [3], "note": "Authenticate once"}, {"lines": [4], "note": "Send the order"}],
    "narration_lines": ["Integration takes three lines.", "Create a client.", "Send the order."],
}
GENERIC = (BULLETS, COMPARE, CHART, DONUT, QUOTE, CODE)
HERO = {
    "type": "hero", "title": "AI Agents", "title_line2": "for CES Classic", "kicker": "AMDOCS", "subtitle": "Connected to Classic",
    "chips": [{"text": "Billing Care", "color": "primary"}], "badge": {"text": "NO CHANGE TO THE CORE", "icon": "lock", "color": "success"},
    "narration_lines": ["Our Classic customers are asking for AI.", "Today, we have an answer."],
}


class FakeTTS:
    """Writes 0.3 s silence, a tone whose length follows the word count, then 0.4 s silence; reports one word timing per word."""

    name = "fake"

    def __init__(self):
        self.calls: list[str] = []

    async def synthesize(self, text, voice, out_path, prosody=None):
        self.calls.append(text)
        words = text.split()
        speech = 0.25 * len(words)
        rate = 24000
        samples = array("h", [0] * int(0.3 * rate))
        samples += array("h", [int(8000 * math.sin(2 * math.pi * 440 * n / rate)) for n in range(int(speech * rate))])
        samples += array("h", [0] * int(0.4 * rate))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(out_path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(rate)
            handle.writeframes(samples.tobytes())
        return [WordTiming(text=word, start_sec=0.3 + index * 0.25, end_sec=0.3 + (index + 1) * 0.25) for index, word in enumerate(words)]


class NarrationClockTests(unittest.TestCase):
    def test_pronunciations_replace_whole_words_only(self):
        mapping = {"CES": "C E S", "SQL": "sequel"}
        self.assertEqual(narration.apply_pronunciations("CES runs SQL, not CESAR.", mapping), "C E S runs sequel, not CESAR.")
        self.assertEqual(narration.apply_pronunciations("unchanged", {}), "unchanged")

    def test_trim_silence_keeps_a_small_pad(self):
        rate = narration.SAMPLE_RATE
        quiet, loud = [0] * (rate // 2 * 2), [5000, 5000] * (rate // 4)
        trimmed, cut = narration.trim_silence(array("h", quiet + loud + quiet))
        self.assertAlmostEqual(cut, 0.5 - narration.TRIM_PAD_SEC, places=2)
        self.assertAlmostEqual(len(trimmed) / 2 / rate, 0.25 + 2 * narration.TRIM_PAD_SEC, places=2)
        silent, cut = narration.trim_silence(array("h", quiet))
        self.assertEqual(cut, 0.0)
        self.assertEqual(len(silent), len(quiet))

    def test_layout_and_anchors(self):
        starts = narration.layout_lines([1.0, 2.0, 0.5], lead=0.8, gap=0.4)
        self.assertEqual(starts, [0.8, 2.2, 4.6])
        durations = [1.0, 2.0, 0.5]
        self.assertEqual(narration.anchor_time(StepAt(sentence=1, frac=0.5), starts, durations, 10), 3.2)
        self.assertEqual(narration.anchor_time(StepAt(time_sec=2.5), starts, durations, 10), 2.5)
        self.assertEqual(narration.anchor_time(StepAt(sentence=0, offset_sec=-2), starts, durations, 10), 0.0, "clamped at the scene start")
        self.assertEqual(narration.anchor_time(StepAt(sentence=9), starts, durations, 10), 5.6, "past the last line")
        self.assertEqual(narration.anchor_time(None, starts, durations, 10, default=1.0), 1.0)

    def test_lines_mode_synthesizes_each_line_once(self):
        project_id = _project("Lines")
        server.demo_update_project_settings(project_id=project_id, narration_mode="lines", line_gap_sec=0.5, pronunciations='{"CES": "C E S"}')
        project = _STORE.load(project_id)
        scene = parse_scene({"scene_id": _STORE.new_scene_id(), **STORY, "lead_sec": 1.0})
        scene.narration_source = "tts"
        project.scenes.append(scene)
        self.assertTrue(narration.uses_lines(project, scene))
        provider = FakeTTS()
        narration.prepare_lines(project, scene, provider, None, "fake")
        self.assertEqual(len(provider.calls), 2)
        self.assertEqual(scene.line_starts[0], 1.0)
        first = scene.line_durations[0]
        self.assertAlmostEqual(first, 0.25 * 5 + 2 * narration.TRIM_PAD_SEC, delta=0.03, msg="leading and trailing silence are trimmed")
        self.assertAlmostEqual(scene.line_starts[1], 1.0 + first + 0.5, places=2)
        self.assertTrue((Path(project.folder) / scene.audio_path).is_file())
        self.assertLess(scene.word_timings[0].start_sec, 1.0 + 0.1, "word times follow the trimmed audio")
        narration.prepare_lines(project, scene, provider, None, "fake")
        self.assertEqual(len(provider.calls), 2, "the second run reuses the line cache")
        scene.narration_lines = ["Built on CES Classic."]
        narration.prepare_lines(project, scene, provider, None, "fake")
        self.assertEqual(provider.calls[-1], "Built on C E S Classic.", "pronunciations are applied before TTS")


class SlideModelTests(unittest.TestCase):
    def test_every_template_parses(self):
        for spec in (STORY, TIMELINE, PROCESS, HERO, TILES, *GENERIC):
            scene = parse_scene({"scene_id": "scn_test0001", **spec})
            self.assertEqual(scene.type, spec["type"])

    def test_focus_is_only_for_demo_split(self):
        segment = {"start_sec": 0, "end_sec": 2, "focus": {"box": {"x": 10, "y": 10, "w": 100, "h": 40}}}
        scene = parse_scene({"scene_id": "scn_test0004", "type": "demo_split", "title": "Demo", "video_path": "a.mp4", "segments": [segment]})
        self.assertEqual(scene.segments[0].focus.at_frac, 0.5)
        with self.assertRaises(ValidationError):
            parse_scene({"scene_id": "scn_test0005", "type": "multi_clip", "title": "Clips", "video_path": "a.mp4", "segments": [segment]})
        with self.assertRaises(ValidationError):
            parse_scene({"scene_id": "scn_test0006", **TILES, "tiles": TILES["tiles"][:1]})

    def test_focus_box_fits_with_margin_and_stays_in_frame(self):
        from demo_studio_mcp.models import PixelRect
        from demo_studio_mcp.slides import focus_box

        geo = focus_box((0, 0, 640, 360), PixelRect(x=100, y=100, w=200, h=50), 640, 360, 1.55)
        self.assertEqual(geo["box"], [100, 100, 300, 150])
        zx, zy, zw, zh = geo["zoom"]
        self.assertAlmostEqual(zw, 640 / 1.55, places=2, msg="zoom is capped at zoom_max")
        self.assertAlmostEqual(zx, 0.0, places=2, msg="the view is clamped inside the frame")
        self.assertAlmostEqual(zy, 125 - zh / 2, places=2)
        cropped = focus_box((100, 50, 320, 180), PixelRect(x=100, y=50, w=320, h=180), 640, 360, 3.0)
        self.assertEqual(cropped["box"], [0, 0, 640, 360], "the box follows the segment crop")
        self.assertEqual(cropped["zoom"], [0.0, 0.0, 640.0, 360.0], "a box filling the frame does not zoom")

    def test_story_links_must_name_cards(self):
        bad = {**STORY, "links": [{"id": "l1", "from": "cust", "to": "nobody"}]}
        with self.assertRaises(ValidationError):
            parse_scene({"scene_id": "scn_test0002", **bad})

    def test_requested_duration_is_bounded(self):
        with self.assertRaises(ValidationError):
            parse_scene({"scene_id": "scn_test0003", **PROCESS, "requested_duration_sec": 0})

    def test_generic_templates_validate_their_shape(self):
        bad = [
            {**COMPARE, "rows": [{"label": "Setup", "cells": ["2 weeks"]}]},
            {**COMPARE, "highlight": 2},
            {**CHART, "highlight": 3},
            {**DONUT, "points": [{"label": "A", "value": -1}]},
            {**CODE, "code": "\n".join(f"line {n}" for n in range(23)), "steps": []},
            {**CODE, "steps": [{"lines": [9]}]},
            {**BULLETS, "items": []},
        ]
        for index, spec in enumerate(bad):
            with self.assertRaises(ValidationError, msg=str(index)):
                parse_scene({"scene_id": f"scn_bad{index:05d}", **spec})


class SlideRenderTests(unittest.TestCase):
    def _html(self, project_id: str, spec: dict) -> tuple[str, Path, float, object]:
        project = _STORE.load(project_id)
        scene = parse_scene({"scene_id": _STORE.new_scene_id(), **spec})
        project.scenes.append(scene)
        duration = render_tools.plan_duration(project, scene)
        folder = Path(project.folder) / "scenes" / scene.scene_id
        folder.mkdir(parents=True, exist_ok=True)
        html = render_slide_html(project, scene, duration, folder)
        return Path(html).read_text(encoding="utf-8"), Path(html), duration, project

    def test_templates_render_with_header_and_data(self):
        project_id = _project("Templates")
        server.demo_update_project_settings(project_id=project_id, kicker="ACME  ·  TOUR")
        for spec in (STORY, TIMELINE, PROCESS, HERO, TILES, *GENERIC):
            text, _path, duration, _project_obj = self._html(project_id, spec)
            self.assertIn("const DATA", text, spec["type"])
            self.assertIn(spec["title"], text)
            self.assertGreater(duration, 2)
            if spec["type"] != "hero":
                self.assertIn("ACME", text, "the project kicker reaches the slide header")

    @unittest.skipUnless(chromium_executable(), "Chromium is not installed")
    def test_slides_capture_without_layout_problems(self):
        project_id = _project("Capture")
        for spec in (STORY, TIMELINE, PROCESS, TILES, *GENERIC):
            _text, html, duration, project = self._html(project_id, spec)
            png = Path(project.folder) / f"{spec['type']}.png"
            issues = capture_html_png(html, png, 1280, 720, duration * 0.9)
            self.assertTrue(png.is_file())
            self.assertEqual(issues, [], f"{spec['type']}: {issues}")

    @unittest.skipUnless(chromium_executable(), "Chromium is not installed")
    def test_generic_slides_fit_portrait_and_square(self):
        for aspect, size, specs in (("9:16", (1080, 1920), (BULLETS, DONUT, CODE)), ("1:1", (1080, 1080), (COMPARE, QUOTE))):
            created = server.demo_create_project(name=f"Frame {aspect}", aspect_ratio=aspect)
            project_id = _json_block(created)["project_id"]
            for spec in specs:
                _text, html, duration, project = self._html(project_id, spec)
                png = Path(project.folder) / f"{spec['type']}.png"
                issues = capture_html_png(html, png, size[0], size[1], duration * 0.9)
                self.assertEqual(issues, [], f"{aspect} {spec['type']}: {issues}")

    @unittest.skipUnless(chromium_executable(), "Chromium is not installed")
    def test_opening_a_hole_over_video_drops_no_frames(self):
        from demo_studio_mcp.flow_renderer import capture_html_to_mp4

        folder = Path(tempfile.mkdtemp(dir=_TMP))
        page = folder / "frame.html"
        page.write_text(
            "<html><body style='margin:0;background:transparent'><div id='c' style='position:absolute;inset:0;background:#234'></div>"
            "<script>window.seekTo=(t)=>{window.__ready=false;document.getElementById('c').style.opacity=t<0.5?1:0.4;"
            "requestAnimationFrame(()=>{window.__ready=true;});};window.__ready=true;</script></body></html>",
            encoding="utf-8",
        )
        background = _video(folder / "bg.mp4", seconds=2, size="320x180")
        out = folder / "out.mp4"
        capture_html_to_mp4(page, out, 320, 180, 10, 1.0, folder / "cap.log", background_video=background)
        _black, _silence, video_sec = review_tools.analyse_media(out, 1.0)
        self.assertAlmostEqual(video_sec, 1.0, places=2, msg="every frame survives the switch from opaque to see-through")
        self.assertNotIn("Reconfiguring filter graph", (folder / "cap.log").read_text(encoding="utf-8", errors="replace"))

    def test_tiles_light_one_at_a_time_after_the_intro_line(self):
        project = _STORE.load(_project("Tiles"))
        scene = parse_scene({"scene_id": _STORE.new_scene_id(), **TILES})
        scene.line_starts, scene.line_durations = [0.8, 2.6, 4.4, 6.2, 8.0], [1.4] * 5
        from demo_studio_mcp.slides import tiles_data

        data = tiles_data(project, scene, 10.0)["tiles"]
        self.assertEqual([tile["t"] for tile in data], [2.45, 4.25, 6.05, 7.85], "tile k lights on line k+1")
        self.assertEqual(data[0]["off"], data[1]["t"])
        self.assertEqual(data[-1]["off"], 11.0, "the last tile stays lit")
        self.assertEqual({tile["x"] for tile in data}, {120, 1000}, "four tiles make a 2 x 2 grid")
        self.assertEqual(data[2]["icon"], "cart", "icon aliases resolve")

    def test_demo_split_focus_retimes_freezes_and_extracts_the_still(self):
        project_id = _project("Focus")
        source = _video(Path(_TMP) / "focus.mp4", seconds=6)
        added = server.demo_add_demo_split_scene(
            project_id=project_id, title="Focus demo", video_path=str(source),
            segments=json.dumps([
                {"start_sec": 0, "end_sec": 2},
                {"start_sec": 2, "end_sec": 5, "focus": {"box": {"x": 100, "y": 80, "w": 200, "h": 60}, "at_frac": 0.5}},
            ]),
            cards=json.dumps([{"title": "Ask", "color": "accent"}, {"title": "Answer", "color": "success"}]),
            extra=json.dumps({"requested_duration_sec": 8}),
        )
        self.assertTrue(added.startswith("✅"), added)
        project = _STORE.load(project_id)
        scene = project.scenes[0]
        duration = render_tools.plan_duration(project, scene)
        from demo_studio_mcp.slides import _segment_plan, demo_split_data

        data = demo_split_data(project, scene, duration)
        out = data["geo"]["video_out"]
        plan = _segment_plan(project, scene, data["segments"], duration, out["w"], out["h"])
        self.assertNotIn("play", plan[0])
        self.assertAlmostEqual(plan[1]["play"], 0.5 * (duration - plan[1]["at"]), places=2, msg="footage fills the first half of its slot")
        focus = data["focus"][0]
        self.assertEqual(focus["segment"], 1)
        self.assertAlmostEqual(focus["t"], plan[1]["at"] + plan[1]["play"], places=2, msg="the page freezes when the footage ends")
        self.assertEqual(focus["color"], data["cards"][1]["color"], "the highlight takes the card colour")
        folder = Path(project.folder) / "scenes" / scene.scene_id
        scene_underlay(project, scene, duration, folder)
        still = folder / focus["src"]
        self.assertTrue(still.is_file(), "the frozen frame is cut from the underlay")
        if chromium_executable():
            html = render_slide_html(project, scene, duration, folder, transparent=True, has_video=True)
            issues = capture_html_png(html, folder / "zoomed.png", 1280, 720, focus["t"] + focus["zs"] + 0.6)
            self.assertEqual(issues, [])

    def test_multi_clip_underlay_has_the_scene_length(self):
        project_id = _project("Underlay")
        source = _video(Path(_TMP) / "clip.mp4")
        added = server.demo_add_multi_clip_scene(
            project_id=project_id, title="Clips", video_path=str(source),
            segments=json.dumps([{"start_sec": 0, "end_sec": 1.5}, {"start_sec": 2, "end_sec": 3.5, "crop": {"x": 0, "y": 0, "w": 320, "h": 180}}]),
        )
        self.assertTrue(added.startswith("✅"), added)
        project = _STORE.load(project_id)
        scene = project.scenes[0]
        duration = render_tools.plan_duration(project, scene)
        self.assertAlmostEqual(duration, 3.0, delta=0.6, msg="footage length when there is no narration")
        folder = Path(project.folder) / "scenes" / scene.scene_id
        underlay = scene_underlay(project, scene, duration, folder)
        from demo_studio_mcp.binaries import probe_media

        self.assertAlmostEqual(probe_media(underlay)["duration"], duration, delta=0.15)
        self.assertEqual(scene_underlay(project, scene, duration, folder), underlay, "cached")


class SlideToolTests(unittest.TestCase):
    def test_add_insert_duplicate_and_storyboard_round_trip(self):
        project_id = _project("Storyboard")
        story = server.demo_add_story_scene(
            project_id=project_id, title=STORY["title"], cards=json.dumps(STORY["cards"]), links=json.dumps(STORY["links"]),
            steps=json.dumps(STORY["steps"]), bubbles=json.dumps(STORY["bubbles"]), counters=json.dumps(STORY["counters"]),
            banner=json.dumps(STORY["banner"]), narration_lines=json.dumps(STORY["narration_lines"]),
        )
        self.assertTrue(story.startswith("✅"), story)
        story_id = _json_block(story)["scene_id"]
        timeline = server.demo_add_timeline_scene(
            project_id=project_id, title="Where we are", milestones=json.dumps(TIMELINE["milestones"]), today=1.5, insert_at=0,
        )
        self.assertEqual(_json_block(timeline)["position"], 0)
        duplicate = server.demo_duplicate_scene(project_id=project_id, scene_id=story_id, patch='{"title": "How it works, again"}')
        self.assertTrue(duplicate.startswith("✅"), duplicate)
        project = _STORE.load(project_id)
        self.assertEqual([scene.type for scene in project.scenes], ["timeline", "story", "story"])
        self.assertEqual(project.scenes[2].title, "How it works, again")
        self.assertNotEqual(project.scenes[2].scene_id, story_id)

        target = Path(_TMP) / "board.json"
        exported = server.demo_export_storyboard(project_id=project_id, path=str(target))
        self.assertTrue(exported.startswith("✅"), exported)
        board = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(len(board["scenes"]), 3)
        self.assertNotIn("scene_id", board["scenes"][0], "managed fields are not exported")

        other = _project("Imported")
        refused = server.demo_import_storyboard(project_id=other, storyboard=str(target), mode="replace")
        self.assertIn("Confirmation required", refused)
        imported = server.demo_import_storyboard(project_id=other, storyboard=str(target))
        self.assertEqual(_json_block(imported)["scenes"], 3)
        bad = dict(board, scenes=board["scenes"] + [{"type": "story", "title": "broken", "cards": []}])
        failed = server.demo_import_storyboard(project_id=other, storyboard=json.dumps(bad))
        self.assertTrue(failed.startswith("❌"), failed)
        self.assertEqual(len(_STORE.load(other).scenes), 3, "a bad storyboard changes nothing")

    def test_generic_add_scene_and_unknown_icon_warning(self):
        project_id = _project("Generic")
        spec = dict(PROCESS, steps=[{"title": "Odd", "icon": "no-such-icon"}])
        added = server.demo_add_scene(project_id=project_id, scene=json.dumps(spec))
        self.assertTrue(added.startswith("✅"), added)
        self.assertEqual(_json_block(added)["unknown_icons"], ["no-such-icon"])

    def test_set_project_theme_from_brand_file(self):
        project_id = _project("Brand")
        path = Path(_TMP) / "acme-brand.json"
        path.write_text(json.dumps({
            "name": "acme-brand-test", "mode": "dark",
            "colors": {"bg": "#07070E", "text": "#F6F7FB", "muted": "#A0A4B8", "primary": "#EC008C", "accent": "#00C2FF"},
            "header": {"chapter_chip": True, "kicker": "ACME"},
        }), encoding="utf-8")
        result = server.demo_set_project_theme(project_id=project_id, theme_path=str(path))
        self.assertNotIn("❌", result[:2], result)
        self.assertEqual(_STORE.load(project_id).settings.theme, "acme-brand-test")
        again = server.demo_set_project_theme(project_id=project_id, theme_path=str(path))
        self.assertTrue(again.startswith("❌"), "an existing theme needs overwrite=true")
        self.assertNotIn("❌", server.demo_set_project_theme(project_id=project_id, theme_path=str(path), overwrite=True)[:2])

    def test_settings_validate_narration_values(self):
        project_id = _project("Settings")
        ok = server.demo_update_project_settings(project_id=project_id, voice_rate="+5%", voice_pitch="-2Hz", kicker="ACME")
        self.assertTrue(ok.startswith("✅"), ok)
        bad = server.demo_update_project_settings(project_id=project_id, voice_rate="fast")
        self.assertTrue(bad.startswith("❌"), bad)
        self.assertTrue(server.demo_update_project_settings(project_id=project_id, narration_mode="words").startswith("❌"))
        self.assertTrue(server.demo_update_project_settings(project_id=project_id, pronunciations='{"SQL": 1}').startswith("❌"))


class DraftAndTimelineTests(unittest.TestCase):
    def test_draft_project_is_smaller_and_keeps_only_narration(self):
        project_id = _project("Draft", "1920x1080")
        server.demo_add_scene(project_id=project_id, scene=json.dumps(PROCESS))
        real = _STORE.load(project_id)
        draft = render_tools.draft_project(real)
        self.assertEqual(draft.settings.resolution, (960, 540))
        self.assertEqual(draft.settings.fps, render_tools.DRAFT_FPS)
        draft.scenes[0].line_starts = [0.4, 2.0]
        draft.scenes[0].line_durations = [1.2, 1.5]
        draft.scenes[0].title = "changed in the draft"
        render_tools.DraftStore(_STORE, real).save(draft)
        saved = _STORE.load(project_id)
        self.assertEqual(saved.settings.resolution, (1920, 1080))
        self.assertEqual(saved.scenes[0].line_starts, [0.4, 2.0])
        self.assertEqual(saved.scenes[0].title, PROCESS["title"])

    def test_timeline_places_scenes_and_lines(self):
        project_id = _project("Timeline")
        server.demo_add_scene(project_id=project_id, scene=json.dumps(PROCESS))
        server.demo_add_scene(project_id=project_id, scene=json.dumps(TIMELINE))
        project = _STORE.load(project_id)
        project.scenes[1].line_starts = [0.5, 2.0]
        project.scenes[1].line_durations = [1.2, 1.0]
        timeline = render_tools.render_timeline(project, [5.0, 6.0], "fade", 0.5, Path("out.mp4"))
        self.assertEqual(timeline["duration_sec"], 10.5)
        second = timeline["scenes"][1]
        self.assertEqual(second["start_sec"], 4.5)
        self.assertEqual(second["lines"][1], {"index": 1, "text": TIMELINE["narration_lines"][1], "start_sec": 6.5, "end_sec": 7.5})


class ReviewTests(unittest.TestCase):
    TIMELINE = {
        "duration_sec": 20.0,
        "scenes": [
            {"scene_id": "a", "type": "hero", "title": "Open", "start_sec": 0, "duration_sec": 5, "end_sec": 5,
             "lines": [{"index": 0, "text": "Hello there.", "start_sec": 1.0, "end_sec": 3.0}]},
            {"scene_id": "b", "type": "story", "title": "Story", "start_sec": 5, "duration_sec": 15, "end_sec": 20,
             "lines": [{"index": 0, "text": "This line is lost.", "start_sec": 8.0, "end_sec": 10.0}]},
        ],
    }

    def test_sheet_times_follow_scenes(self):
        picks = review_tools.sheet_times(self.TIMELINE, 20, 12)
        self.assertEqual(picks[0], (2.5, "1. Open"))
        self.assertEqual(len(picks), 3, "the 15 s scene gets two frames")
        self.assertEqual(len(review_tools.sheet_times(None, 20, 4)), 4)

    def test_check_render_flags_silent_lines_and_black_gaps(self):
        problems, notes = review_tools.check_render(Path("x.mp4"), self.TIMELINE, [(6.0, 7.0), (19.0, 20.0)], [(7.5, 10.5)], 20.0)
        self.assertTrue(any("line 0 is silent" in item and item.startswith("b") for item in problems), problems)
        self.assertTrue(any("black picture 6.0-7.0" in item for item in problems), problems)
        self.assertTrue(any("fade" in item for item in notes), notes)
        problems, _notes = review_tools.check_render(Path("x.mp4"), self.TIMELINE, [], [], 23.0)
        self.assertTrue(any("timeline expects" in item for item in problems))
        problems, _notes = review_tools.check_render(Path("x.mp4"), None, [], [], 20.0, video_sec=8.0)
        self.assertTrue(any("picture stops at 8.0s" in item for item in problems), problems)
        self.assertEqual(review_tools.check_render(Path("x.mp4"), None, [], [], 20.0, video_sec=19.8)[0], [])

    def test_contact_sheet_and_verify_on_a_real_file(self):
        project_id = _project("Review")
        project = _STORE.load(project_id)
        out = Path(project.folder) / "out"
        out.mkdir(exist_ok=True)
        mp4 = _video(out / "review.mp4", seconds=3)
        sheet = server.demo_contact_sheet(project_id=project_id, frames=4, columns=2, thumb_width=240)
        self.assertTrue(sheet.startswith("✅"), sheet)
        self.assertTrue(mp4.with_name("review-sheet.png").is_file())
        self.assertEqual(sorted(path.name for path in out.iterdir()), ["review-sheet.png", "review.mp4"], "frame grabs are not left in out/")
        verify = server.demo_verify_render(project_id=project_id)
        self.assertIn("no timeline.json", verify)


class RenderLockTests(unittest.TestCase):
    def test_second_render_waits_and_stale_locks_are_taken_over(self):
        import threading
        import time

        from demo_studio_mcp import render_jobs

        folder = Path(tempfile.mkdtemp(dir=_TMP))
        order: list[str] = []
        saved = render_jobs.LOCK_POLL_SEC
        render_jobs.LOCK_POLL_SEC = 0.05
        try:
            def second():
                with render_jobs.project_render_lock(folder, on_wait=lambda: order.append("waiting")):
                    order.append("second")

            with render_jobs.project_render_lock(folder):
                worker = threading.Thread(target=second)
                worker.start()
                time.sleep(0.3)
                order.append("first done")
            worker.join(5)
            self.assertEqual(order, ["waiting", "first done", "second"])
            self.assertFalse((folder / "render.lock").exists(), "the lock is released")
            import socket

            (folder / "render.lock").write_text(f"999999@{socket.gethostname()}:1", encoding="utf-8")
            with render_jobs.project_render_lock(folder, on_wait=lambda: self.fail("a dead owner's lock must not block")):
                pass
        finally:
            render_jobs.LOCK_POLL_SEC = saved


class GenericSlideDataTests(unittest.TestCase):
    def _scene(self, project, spec, starts=None, durations=None):
        scene = parse_scene({"scene_id": _STORE.new_scene_id(), **spec})
        if starts:
            scene.line_starts, scene.line_durations = starts, durations
        project.scenes.append(scene)
        return scene

    def test_items_follow_the_last_lines_or_spread_over_the_slide(self):
        from demo_studio_mcp.slides_generic import bullets_data

        project = _STORE.load(_project("Bullets"))
        scene = self._scene(project, BULLETS, [0.8, 2.6, 4.4, 6.2], [1.4] * 4)
        items = bullets_data(project, scene, 8.0)["items"]
        self.assertEqual([item["t"] for item in items], [2.45, 4.25, 6.05], "point k comes in on line k+1")
        self.assertEqual(items[0]["off"], items[1]["t"])
        self.assertEqual(items[1]["icon"], "puzzle", "icon aliases resolve")
        self.assertNotIn("danger", " ".join(item["color"] for item in items), "default colours never use danger")
        short = self._scene(project, {**BULLETS, "narration_lines": ["Three things."]}, [0.8], [1.0])
        times = [item["t"] for item in bullets_data(project, short, 8.0)["items"]]
        self.assertEqual(times[0], 0.65)
        self.assertAlmostEqual(times[-1], 8.0 - 1.8, places=2, msg="with one line the points spread over the slide")

    def test_short_narration_gets_a_minimum_length(self):
        project = _STORE.load(_project("Minimum"))
        scene = self._scene(project, {**DONUT, "narration_lines": None})
        self.assertGreaterEqual(render_tools.plan_duration(project, scene), 3.0 + 0.8 * 4)
        fixed = self._scene(project, {**DONUT, "narration_lines": None, "requested_duration_sec": 2.5})
        self.assertEqual(render_tools.plan_duration(project, fixed), 2.5, "an explicit duration wins")

    def test_chart_geometry_scales_values(self):
        from demo_studio_mcp.slides_generic import chart_data, nice_max

        self.assertEqual(nice_max(45.4), 50)
        self.assertEqual(nice_max(0.9), 1.0)
        project = _STORE.load(_project("Chart"))
        data = chart_data(project, self._scene(project, CHART), 9.0)
        geo, points = data["geo"], data["points"]
        self.assertEqual(geo["zero"], geo["y_bot"])
        heights = [geo["zero"] - point["y"] for point in points]
        self.assertAlmostEqual(heights[0] / heights[2], 42 / 6, places=2)
        self.assertEqual(points[0]["text"], "42 min")
        self.assertEqual((data["pre"], data["suf"]), ("", " min"))
        donut = chart_data(project, self._scene(project, DONUT), 9.0)
        self.assertAlmostEqual(sum(point["share"] for point in donut["points"]), 1.0, places=4)
        self.assertEqual(donut["points"][0]["pct"], "46%")
        money = chart_data(project, self._scene(project, {**CHART, "unit": "$", "unit_position": "prefix", "decimals": 1}), 9.0)
        self.assertEqual(money["points"][1]["text"], "$18.0")

    def test_compare_marks_and_highlight(self):
        from demo_studio_mcp.slides_generic import compare_data

        project = _STORE.load(_project("Compare"))
        data = compare_data(project, self._scene(project, COMPARE), 9.0)
        self.assertEqual([cell["mark"] for cell in data["rows"][1]["cells"]], ["cross", "check"])
        self.assertEqual(data["rows"][2]["cells"][0]["mark"], "half")
        self.assertEqual(data["rows"][0]["cells"][0]["text"], "2 weeks")
        self.assertGreater(data["highlight_t"], data["rows"][-1]["t"])

    def test_code_highlighting_escapes_and_classifies(self):
        from demo_studio_mcp.slides_generic import highlight_line

        line = str(highlight_line('if x < 3: print("a<b")  # done', "python"))
        self.assertIn('<span class="tk">if</span>', line)
        self.assertIn("&lt;", line)
        self.assertIn('<span class="ts">"a&lt;b"</span>', line)
        self.assertIn('<span class="tc"># done</span>', line)
        self.assertIn('<span class="tf">print</span>', line)
        js = str(highlight_line("for (let i = n; i--; ) run(i)", "javascript"))
        self.assertIn('<span class="tf">run</span>', js, "-- is not a comment outside SQL")
        sql = str(highlight_line("select name from users order by name desc -- latest", "sql"))
        self.assertIn('<span class="tk">desc</span>', sql, "SQL keywords match in any case")
        self.assertIn('<span class="tc">-- latest</span>', sql)
        self.assertNotIn("tk", str(highlight_line("DEFAULT_SIZE = 3", "python")), "SQL words are not Python keywords")

    def test_code_steps_wait_for_the_typing_and_stack_notes_in_portrait(self):
        from demo_studio_mcp.slides_generic import code_data, frame_of

        project = _STORE.load(_project("Code"))
        scene = self._scene(project, CODE, [0.8, 3.0, 5.0], [1.8, 1.6, 1.6])
        data = code_data(project, scene, 8.0)
        self.assertLessEqual(data["typing"], 0.8 + 0.95 * 1.8 - 0.5 + 0.001, "the typing ends with the first line")
        self.assertGreaterEqual(data["steps"][0]["t"], data["t0"] + data["typing"])
        self.assertEqual([step["lines"] for step in data["steps"]], [[3], [4]])
        self.assertGreater(data["note_x"], data["win"]["x"] + data["win"]["w"], "notes sit beside the code in 16:9")
        portrait = _STORE.load(_json_block(server.demo_create_project(name="Code tall", aspect_ratio="9:16"))["project_id"])
        frame = frame_of(portrait)
        self.assertEqual(frame.s, 1.5)
        self.assertTrue(frame.narrow)
        tall = code_data(portrait, self._scene(portrait, CODE, [0.8, 3.0, 5.0], [1.8, 1.6, 1.6]), 8.0)
        self.assertEqual(tall["note_x"], tall["win"]["x"])
        self.assertGreater(tall["steps"][0]["note_y"], tall["win"]["y"] + tall["win"]["h"], "notes go under the code in portrait")

    def test_quote_words_light_in_order_and_emphasis_marks_words(self):
        from demo_studio_mcp.slides_generic import quote_data

        project = _STORE.load(_project("Quote"))
        data = quote_data(project, self._scene(project, QUOTE, [0.8], [3.0]), 5.0)
        self.assertEqual([word["w"] for word in data["words"] if word["em"]], ["40%"])
        self.assertLess(data["w0"], data["w1"])
        self.assertGreater(data["author_t"], data["w1"])

    def test_tools_add_generic_scenes(self):
        project_id = _project("Generic tools")
        result = server.demo_add_chart_scene(project_id=project_id, title="Growth", points=json.dumps(CHART["points"]), kind="line", unit="%")
        self.assertIn("scene added", result)
        result = server.demo_add_compare_scene(project_id=project_id, title="Plans", columns=json.dumps(COMPARE["columns"]), rows=json.dumps(COMPARE["rows"]))
        self.assertIn("scene added", result)
        result = server.demo_add_code_scene(project_id=project_id, title="Code", code=CODE["code"], language="python", steps=json.dumps(CODE["steps"]))
        self.assertIn("scene added", result)
        result = server.demo_add_quote_scene(project_id=project_id, title="Quote", quote="Great.", author="Dana", emphasis='["Great"]')
        self.assertIn("scene added", result)
        result = server.demo_add_bullets_scene(project_id=project_id, title="Points", items='[{"text": "One"}, {"text": "Two", "icon": "nonsense"}]')
        self.assertIn("nonsense", result, "unknown icons are reported")
        types = [scene.type for scene in _STORE.load(project_id).scenes]
        self.assertEqual(types, ["chart", "compare", "code", "quote", "bullets"])
        self.assertIn("not valid JSON", server.demo_add_chart_scene(project_id=project_id, title="Bad", points="[oops"))


class TransitionPlanTests(unittest.TestCase):
    def _project_with(self, *specs):
        project = _STORE.load(_project("Transitions"))
        for index, extra in enumerate(specs):
            scene = parse_scene({"scene_id": f"scn_tr{index:06d}", "type": "title", "title": f"Scene {index}", **extra})
            scene.duration_sec = 4.0
            project.scenes.append(scene)
        return project

    def test_scenes_override_the_default_and_cuts_become_one_frame(self):
        project = self._project_with({}, {"transition_in": "circleopen", "transition_sec": 1.0}, {"transition_in": "none"}, {})
        kinds, gaps = render_tools.transition_plan(project, "fade")
        self.assertEqual(kinds, ["circleopen", "fade", "fade"], "the cut becomes a fade so one xfade chain carries everything")
        self.assertEqual(gaps, [1.0, 1 / 30, 0.5], "the cut lasts one frame")
        project.scenes[1].transition_sec = 2.0
        self.assertEqual(render_tools.transition_plan(project, "fade")[1][0], 1.8, "capped at 45% of the shorter scene")
        cuts = self._project_with({}, {}, {})
        self.assertEqual(render_tools.transition_plan(cuts, "none"), (["none", "none"], [0.0, 0.0]), "all cuts stay on the concat path")

    def test_transition_names_and_aliases(self):
        from demo_studio_mcp.models import transition_name

        self.assertEqual(transition_name("Zoom"), "zoomin")
        self.assertEqual(transition_name("cut"), "none")
        self.assertEqual(transition_name("smoothleft"), "smoothleft")
        with self.assertRaises(ValueError):
            transition_name("spin")
        project_id = _project("Transition settings")
        self.assertIn("transition_type", server.demo_update_project_settings(project_id=project_id, transition_type="iris"))
        self.assertEqual(_STORE.load(project_id).settings.transition.type, "circleopen")
        self.assertIn("unknown transition", server.demo_update_project_settings(project_id=project_id, transition_type="spin"))
        self.assertEqual(parse_scene({"scene_id": "scn_alias00001", "type": "title", "title": "A", "transition_in": "Zoom"}).transition_in, "zoomin", "aliases work in scene JSON")
        with self.assertRaises(ValueError):
            parse_scene({"scene_id": "scn_alias00001", "type": "title", "title": "A", "transition_in": "spin"})

    def test_timeline_records_each_transition(self):
        project = self._project_with({}, {"transition_in": "zoomin", "transition_sec": 0.8}, {})
        kinds, gaps = render_tools.transition_plan(project, "fade")
        timeline = render_tools.render_timeline(project, [4.0, 4.0, 4.0], kinds, gaps, Path("out.mp4"))
        self.assertEqual(timeline["transition"], {"type": "per_scene"})
        self.assertEqual(timeline["scenes"][1]["transition_in"], {"type": "zoomin", "duration_sec": 0.8})
        self.assertEqual(timeline["scenes"][2]["start_sec"], 4.0 - 0.8 + 4.0 - 0.5)
        self.assertNotIn("transition_in", timeline["scenes"][0])


class LogoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PIL import Image

        cls.logo = Path(tempfile.mkdtemp()) / "brand.png"
        Image.new("RGBA", (300, 100), (0, 180, 230, 255)).save(cls.logo)

    def _project_with_logo(self, position: str = "bottom-right") -> str:
        project_id = _project("Logo")
        result = server.demo_update_project_settings(project_id=project_id, logo_path=str(self.logo), logo_position=position)
        self.assertIn("logo: assets/", result)
        return project_id

    def test_settings_copy_the_logo_and_validate_it(self):
        project_id = self._project_with_logo()
        logo = _STORE.load(project_id).settings.logo
        self.assertTrue((Path(_STORE.load(project_id).folder) / logo.path).is_file())
        self.assertEqual((logo.position, logo.size, logo.corner), ("bottom-right", 0.06, True))
        server.demo_update_project_settings(project_id=project_id, logo_size=0.1, logo_corner=False)
        self.assertEqual(_STORE.load(project_id).settings.logo.size, 0.1)
        self.assertIn("SVG", server.demo_update_project_settings(project_id=project_id, logo_path="C:/brand/logo.svg"))
        self.assertIn("nothing was saved", server.demo_update_project_settings(project_id=project_id, logo_position="middle"))
        server.demo_update_project_settings(project_id=project_id, logo_path="none")
        self.assertIsNone(_STORE.load(project_id).settings.logo)
        self.assertIn("no logo yet", server.demo_update_project_settings(project_id=project_id, logo_size=0.1))

    def test_overlay_script_places_and_hides_the_logo(self):
        from demo_studio_mcp.ffmpeg_composer import build_logo_script

        graph = build_logo_script(1920, 1080, "top-left", 0.06, 0.8, 0.035, [(0.0, 3.75), (20.0, 26.0)])
        self.assertIn("scale=-2:64,colorchannelmixer=aa=0.80", graph)
        self.assertIn("overlay=x=38:y=38:enable='not(between(t,0.000,3.750)+between(t,20.000,26.000))'", graph)
        self.assertIn("overlay=x=W-w-38:y=H-h-38,format", build_logo_script(1920, 1080, "bottom-right", 0.06, 0.8, 0.035, []))

    def test_hero_cards_and_opted_out_scenes_hide_the_corner_logo(self):
        project = _STORE.load(_project("Logo spans"))
        specs = [{"type": "hero", "title": "Hi"}, {"type": "title", "title": "A"}, {"type": "title", "title": "B", "corner_logo": False},
                 {"type": "hero", "title": "Bye"}, {"type": "hero", "title": "Shown", "corner_logo": True}]
        project.scenes = [parse_scene({"scene_id": f"scn_logo{index:05d}", **spec}) for index, spec in enumerate(specs)]
        spans = render_tools.logo_hidden_spans(project, [4.0] * 5, ["fade"] * 4, [0.5] * 4)
        self.assertEqual(spans, [(0.0, 3.75), (7.25, 14.25)], "the logo switches mid-transition; touching spans merge; corner_logo=true shows it")

    def test_hero_draws_the_logo_and_slide_headers_make_room(self):
        from demo_studio_mcp.slides import header_data, hero_data, logo_room

        project_id = self._project_with_logo("top-right")
        server.demo_add_hero_scene(project_id=project_id, title="Launch", duration_sec=3)
        server.demo_add_hero_scene(project_id=project_id, title="Plain", show_logo=False, duration_sec=3)
        server.demo_add_bullets_scene(project_id=project_id, title="Points", items='[{"text": "One"}]')
        project = _STORE.load(project_id)
        hero, plain, bullets = project.scenes
        self.assertTrue(hero_data(project, hero, 3.0, False)["logo"].startswith("file:"))
        self.assertIsNone(hero_data(project, plain, 3.0, False)["logo"])
        side, room = logo_room(project, bullets)
        self.assertEqual(side, "right")
        self.assertGreater(room, 96)
        self.assertEqual(header_data(project, bullets, "KICK", True)["kick_right"], room)
        server.demo_update_project_settings(project_id=project_id, logo_position="bottom-left")
        self.assertIsNone(logo_room(_STORE.load(project_id), bullets))

    def test_storyboard_carries_the_logo(self):
        project_id = self._project_with_logo()
        path = Path(_json_block(server.demo_export_storyboard(project_id=project_id))["path"])
        board = json.loads(path.read_text(encoding="utf-8"))
        self.assertTrue(Path(board["settings"]["logo"]["path"]).is_absolute())
        target = _project("Logo import")
        board["scenes"] = [{"type": "title", "title": "Hello"}]
        self.assertIn("imported: 1", server.demo_import_storyboard(project_id=target, storyboard=json.dumps(board)))
        logo = _STORE.load(target).settings.logo
        self.assertTrue(logo.path.startswith("assets/") and (Path(_STORE.load(target).folder) / logo.path).is_file())


class CatalogTests(unittest.TestCase):
    def test_every_scene_type_is_listed_with_a_valid_example(self):
        from demo_studio_mcp.catalog import SCENE_TYPES, scene_classes
        from demo_studio_mcp.slides import unknown_icons

        self.assertEqual(set(SCENE_TYPES), set(scene_classes()), "the catalog covers every scene type")
        for name, info in SCENE_TYPES.items():
            with self.subTest(scene_type=name):
                scene = parse_scene({"scene_id": "scn_catalog01", **info["example"]})
                self.assertEqual(scene.type, name)
                self.assertEqual(unknown_icons(scene), [])
                self.assertTrue(hasattr(server, info["tool"]), f"{info['tool']} exists")

    def test_scene_fields_come_from_the_models(self):
        from demo_studio_mcp.catalog import scene_fields

        fields = scene_fields("chart")
        self.assertIn("points*", fields)
        self.assertIn("kind=column", fields)
        self.assertNotIn("subtitle", fields, "slide header fields are listed once as common")
        self.assertIn("flow_spec*", scene_fields("flow"))
        self.assertIn("show_logo=true", scene_fields("hero"))

    def test_recipes_import_as_starter_videos(self):
        from demo_studio_mcp.catalog import RECIPES
        from demo_studio_mcp.slides import unknown_icons
        from demo_studio_mcp.themes import resolve_theme

        for name, recipe in RECIPES.items():
            with self.subTest(recipe=name):
                resolve_theme(recipe["settings"]["theme"])
                project_id = _project(f"Recipe {name}")
                result = server.demo_import_storyboard(project_id=project_id, storyboard=f"recipe:{name}")
                self.assertIn(f"imported: {len(recipe['scenes'])}", result)
                self.assertEqual(_json_block(result)["warnings"], [])
                project = _STORE.load(project_id)
                self.assertEqual(project.settings.theme, recipe["settings"]["theme"])
                self.assertTrue(all(not unknown_icons(scene) for scene in project.scenes))
        self.assertIn("unknown recipe", server.demo_import_storyboard(project_id=_project("Recipe bad"), storyboard="recipe:nope"))

    def test_list_tool_overview_type_and_recipe(self):
        overview = server.demo_list_scene_types()
        self.assertIn("bullets:", overview)
        self.assertIn("product_demo:", overview)
        detail = _json_block(server.demo_list_scene_types(scene_type="Compare"))
        self.assertEqual(detail["example"]["type"], "compare")
        recipe = _json_block(server.demo_list_scene_types(recipe="exec-update"))
        self.assertEqual(recipe["storyboard_version"], 1)
        self.assertIn("unknown scene type", server.demo_list_scene_types(scene_type="poster"))


ZOOM = {"card": "core", "tag": "INSIDE", "heading": "What the core does", "items": [{"title": "Reads the bill", "icon": "bolt"}, {"title": "Explains it", "icon": "shield"}]}
ZOOM_STORY = dict(STORY, zoom=ZOOM, narration_lines=[*STORY["narration_lines"], "Look inside the core.", "It reads the bill.", "And it explains it."])


class StoryZoomTests(unittest.TestCase):
    def _data(self, zoom: dict, resolution: str = "1280x720") -> dict:
        from demo_studio_mcp.slides import story_data

        project = _STORE.load(_project("Zoom", resolution))
        scene = parse_scene({"scene_id": _STORE.new_scene_id(), **dict(ZOOM_STORY, zoom=zoom)})
        scene.line_starts, scene.line_durations = [0.8, 3.0, 5.2, 7.4, 9.6], [1.8] * 5
        return story_data(project, scene, 12.0)

    def test_zoom_card_and_items_are_validated(self):
        with self.assertRaisesRegex(ValidationError, "zoom: unknown card"):
            parse_scene({"scene_id": "scn_zoom00001", **dict(ZOOM_STORY, zoom=dict(ZOOM, card="nope"))})
        with self.assertRaises(ValidationError):
            parse_scene({"scene_id": "scn_zoom00001", **dict(ZOOM_STORY, zoom=dict(ZOOM, items=[{"title": "x"}] * 5))})
        with self.assertRaises(ValidationError):
            parse_scene({"scene_id": "scn_zoom00001", **dict(ZOOM_STORY, zoom=dict(ZOOM, scale=4))})

    def test_default_timing_follows_the_last_lines(self):
        data = self._data(ZOOM)
        zoom = data["zoom"]
        self.assertEqual(zoom["t"], 5.1, "the camera moves on the line before the item lines")
        self.assertEqual([item["t"] for item in zoom["items"]], [7.25, 9.45], "one item per closing line")
        self.assertEqual([item["off"] for item in zoom["items"]], [9.45, 13.0], "the last item stays lit")
        self.assertIsNone(zoom["out"])
        self.assertIn([5.1, 13.0], data["focus"]["core"], "the zoom card keeps the focus glow")
        self.assertEqual(zoom["items"][1]["icon"], "shield")

    def test_camera_centres_the_card_beside_the_panel(self):
        data = self._data(ZOOM)
        zoom = data["zoom"]
        box = next(card["box"] for card in data["cards"] if card["id"] == "core")
        self.assertEqual((zoom["side"], zoom["panel"]["x"]), ("right", 1010), "a middle card opens the panel on the right")
        self.assertGreater(zoom["scale"], 1.0)
        self.assertLessEqual(zoom["scale"], 1.6)
        self.assertLessEqual(zoom["scale"] * box["w"], 820, "the zoomed card leaves room for the panel")
        self.assertAlmostEqual(zoom["scale"] * (box["x"] + box["w"] / 2) + zoom["tx"], 560, delta=0.05)

    def test_last_card_opens_left_and_can_zoom_back_out(self):
        zoom = self._data(dict(ZOOM, card="ces", out_at={"sentence": 4, "frac": 0.5}))["zoom"]
        self.assertEqual((zoom["side"], zoom["panel"]["x"]), ("left", 90))
        self.assertEqual(zoom["out"], 10.5)
        self.assertEqual(zoom["items"][-1]["off"], 11.5)
        forced = self._data(dict(ZOOM, card="ces", side="right", at={"sentence": 2, "frac": 0.5}))["zoom"]
        self.assertEqual((forced["side"], forced["t"]), ("right", 6.1))

    def test_unknown_zoom_icons_are_reported(self):
        from demo_studio_mcp.slides import unknown_icons

        scene = parse_scene({"scene_id": "scn_zoom00001", **dict(ZOOM_STORY, zoom=dict(ZOOM, items=[{"title": "Odd", "icon": "no-such-icon"}]))})
        self.assertEqual(unknown_icons(scene), ["no-such-icon"])

    def test_story_tool_takes_a_zoom(self):
        project_id = _project("Zoom tool")
        common = {
            "project_id": project_id, "title": STORY["title"], "cards": json.dumps(STORY["cards"]), "links": json.dumps(STORY["links"]),
            "steps": json.dumps(STORY["steps"]), "bubbles": json.dumps(STORY["bubbles"]), "counters": json.dumps(STORY["counters"]),
            "narration_lines": json.dumps(ZOOM_STORY["narration_lines"]),
        }
        added = server.demo_add_story_scene(**common, zoom=json.dumps(ZOOM))
        self.assertTrue(added.startswith("✅"), added)
        scene = _STORE.load(project_id).scenes[0]
        self.assertEqual((scene.zoom.card, len(scene.zoom.items)), ("core", 2))
        bad = server.demo_add_story_scene(**common, zoom=json.dumps(dict(ZOOM, card="nope")))
        self.assertTrue(bad.startswith("❌"), bad)

    @unittest.skipUnless(chromium_executable(), "Chromium is not installed")
    def test_zoomed_frames_pass_the_layout_check(self):
        from demo_studio_mcp.slides import story_data

        project = _STORE.load(_project("Zoom capture"))
        for zoom in (ZOOM, dict(ZOOM, card="ces", out_at={"sentence": 4, "frac": 0.6})):
            scene = parse_scene({"scene_id": _STORE.new_scene_id(), **dict(ZOOM_STORY, zoom=zoom)})
            project.scenes.append(scene)
            duration = render_tools.plan_duration(project, scene)
            folder = Path(project.folder) / "scenes" / scene.scene_id
            folder.mkdir(parents=True, exist_ok=True)
            html = render_slide_html(project, scene, duration, folder)
            data = story_data(project, scene, duration)["zoom"]
            for label, t in (("before", data["t"] - 0.5), ("zoomed", data["t"] + 1.2), ("items", data["items"][-1]["t"] + 0.6), ("end", duration * 0.98)):
                with self.subTest(card=zoom["card"], moment=label):
                    issues = capture_html_png(html, folder / f"{label}.png", 1280, 720, t)
                    self.assertEqual(issues, [])


class MusicBedTests(unittest.TestCase):
    def test_builtin_names(self):
        from demo_studio_mcp.music import builtin_name

        self.assertEqual(builtin_name("builtin:Ambient"), "ambient")
        self.assertIsNone(builtin_name("C:/music/bed.mp3"))
        with self.assertRaises(ValueError):
            builtin_name("builtin:polka")

    def test_duck_script_starts_late_and_fades(self):
        from demo_studio_mcp.ffmpeg_composer import build_duck_script

        graph = build_duck_script(60.0, start_sec=9.0, volume=0.2, fade_in_sec=2.5, fade_out_sec=3.0)
        self.assertIn("atrim=0:51.000,volume=0.2,afade=t=in:st=0:d=2.500,afade=t=out:st=47.500:d=3.000,adelay=delays=9000:all=1", graph)
        self.assertNotIn("afade", build_duck_script(60.0), "plain music keeps the old chain")

    def test_auto_start_waits_for_an_opening_clip_with_sound(self):
        project = _STORE.load(_project("Music"))
        clip = parse_scene({"scene_id": "scn_music001", "type": "video_clip", "title": "Intro", "video_path": "a.mp4", "mute_original_audio": False})
        clip.duration_sec = 9.7
        project.scenes = [clip]
        self.assertAlmostEqual(render_tools._music_auto_start(project, 0.5), 8.9, places=3)
        clip.mute_original_audio = True
        self.assertEqual(render_tools._music_auto_start(project, 0.5), 0.0)

    def test_ambient_bed_is_generated_once(self):
        from demo_studio_mcp.binaries import probe_media
        from demo_studio_mcp.music import builtin_bed

        cache = Path(_TMP) / "music"
        bed = builtin_bed("ambient", 4.0, cache)
        info = probe_media(bed)
        self.assertAlmostEqual(info["duration"], 10.0, delta=0.1, msg="lengths round up to 10 s for reuse")
        self.assertEqual(builtin_bed("ambient", 9.0, cache), bed, "cached")


if __name__ == "__main__":
    unittest.main()
