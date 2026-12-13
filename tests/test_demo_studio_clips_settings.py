"""
Tests for clip timing, zoom regions, audio mixing, scene patches, project settings,
nested progress, badges, backgrounds, and previews of every scene type.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

_TMP = tempfile.mkdtemp(prefix="demo-studio-clips-")
os.environ["DEMO_STUDIO_HOME"] = _TMP
os.environ["DEMO_STUDIO_CACHE_DIR"] = str(Path(_TMP) / "creds")

from pydantic import ValidationError  # noqa: E402

from demo_studio_mcp import render_tools, server  # noqa: E402
from demo_studio_mcp.binaries import chromium_executable, probe_media, resolve_ffmpeg  # noqa: E402
from demo_studio_mcp.ffmpeg_composer import build_clip_audio_mix, build_video_clip_filter, zoom_crop_box  # noqa: E402
from demo_studio_mcp.models import RenderJob, VideoClipScene, ZoomRegion, display_badge, theme_css  # noqa: E402


def _json_block(text: str) -> dict:
    start = text.find("```json")
    body = text[start + len("```json") : text.find("```", start + 3)]
    return json.loads(body)


def _make_clip(path: Path, seconds: float, audio: bool = True) -> Path:
    ffmpeg = resolve_ffmpeg()
    cmd = [ffmpeg, "-y", "-f", "lavfi", "-i", f"testsrc2=size=1920x1080:rate=30:duration={seconds}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:a", "aac", "-shortest"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True, capture_output=True)
    return path


FLOW = {
    "layout": "left_to_right",
    "nodes": [{"id": "a", "label": "Client"}, {"id": "b", "label": "API"}],
    "edges": [{"id": "e1", "from": "a", "to": "b"}],
    "steps": [{"at": {"time_sec": 0.2}, "activate": ["a"], "reveal_edges": ["e1"], "camera": "b"}],
}


class PureLogicTests(unittest.TestCase):
    def test_zoom_regions_become_segments_without_enable(self):
        regions = [
            {"start_sec": 1, "end_sec": 2, "x": 100, "y": 100, "w": 400, "h": 600},
            {"start_sec": 3, "end_sec": 4, "x": 0, "y": 0, "w": 960, "h": 540},
        ]
        graph = build_video_clip_filter(1280, 720, 30, 1.5, 0, 6, True, regions, min_duration=5, source_size=(1920, 1080))
        self.assertNotIn("enable=", graph)
        self.assertIn("split=5", graph)
        self.assertIn("concat=n=5:v=1:a=0", graph)
        self.assertEqual(graph.count("crop="), 2)
        self.assertIn("setpts=PTS/1.5", graph)

    def test_crop_box_keeps_output_aspect_and_stays_inside(self):
        w, h, x, y = zoom_crop_box({"x": 1800, "y": 1000, "w": 300, "h": 400}, 1920, 1080, (1920, 1080))
        w, h, x, y = int(w), int(h), int(x), int(y)
        self.assertAlmostEqual(w / h, 16 / 9, delta=0.02)
        self.assertLessEqual(x + w, 1920)
        self.assertLessEqual(y + h, 1080)
        self.assertGreaterEqual(x, 0)
        self.assertEqual(w % 2, 0)
        self.assertEqual(h % 2, 0)

    def test_crop_box_without_source_size_uses_clamped_expressions(self):
        w, h, x, y = zoom_crop_box({"x": 10, "y": 10, "w": 160, "h": 90}, 1280, 720, None)
        self.assertIn("iw", w)
        self.assertIn("iw-ow", x)

    def test_zoom_region_validation(self):
        with self.assertRaises(ValidationError):
            ZoomRegion(start_sec=2, end_sec=1, x=0, y=0, w=10, h=10)
        with self.assertRaises(ValidationError):
            VideoClipScene(
                scene_id="s",
                title="t",
                video_path="v.mp4",
                zoom_regions=[
                    ZoomRegion(start_sec=0, end_sec=3, x=0, y=0, w=10, h=10),
                    ZoomRegion(start_sec=2, end_sec=4, x=0, y=0, w=10, h=10),
                ],
            )

    def test_badge_case(self):
        self.assertEqual(display_badge("cloudOS"), "cloudOS")
        self.assertEqual(display_badge("iPhone demo"), "iPhone demo")
        self.assertEqual(display_badge("intro"), "INTRO")
        self.assertEqual(display_badge("Next Steps"), "NEXT STEPS")
        self.assertEqual(display_badge("cloudOS", "upper"), "CLOUDOS")
        self.assertEqual(display_badge("intro", "as_typed"), "intro")

    def test_clip_audio_mix_ducks_original_under_narration(self):
        graph = build_clip_audio_mix(7.5, 400, True)
        self.assertIn("sidechaincompress", graph)
        self.assertIn("adelay=400|400", graph)
        self.assertIn("apad=whole_dur=7.500", graph)
        self.assertIn("normalize=0", graph)
        plain = build_clip_audio_mix(7.5, 400, False)
        self.assertNotIn("[1:a]", plain)
        self.assertNotIn("volume=", plain)
        quiet = build_clip_audio_mix(9.7, 0, False, volume=0.55, fade_out_sec=0.6)
        self.assertIn("volume=0.550,afade=t=out:st=9.100:d=0.600,apad", quiet)

    def test_title_html_marks_static_frames_and_keeps_badge_case(self):
        created = server.demo_create_project(name="Badge", fps=24, resolution="1280x720")
        project_id = _json_block(created)["project_id"]
        added = server.demo_add_title_scene(project_id=project_id, title="Hello", badge_text="cloudOS")
        self.assertTrue(added.startswith("✅"), added)
        project = server._store.load(project_id)
        scene = project.scenes[0]
        folder = Path(project.folder) / "scenes" / scene.scene_id
        html = render_tools.render_title_html(project, scene, 3.0, folder).read_text(encoding="utf-8")
        self.assertIn("window.__staticFrom", html)
        self.assertIn(">cloudOS<", html)
        self.assertNotIn("text-transform: uppercase", html)


class ProgressTests(unittest.TestCase):
    def test_progress_never_goes_backwards(self):
        created = server.demo_create_project(name="Progress", fps=24, resolution="1280x720")
        project_id = _json_block(created)["project_id"]
        for title in ("One", "Two", "Three"):
            server.demo_add_title_scene(project_id=project_id, title=title, duration_sec=2)
        project = server._store.load(project_id)
        seen: list[float] = []

        def fake_render(project, scene, dest, voice, cancel, frame_progress=None, show_step_captions=True):
            for index in (0, 10, 20, 30, 40):
                frame_progress(index, 48)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"x")

        def fake_compose(project, job, clips, voice):
            return {"mp4": "out.mp4", "srt": "out.srt", "vtt": None, "cached": 0, "rendered": 0}

        original = (render_tools._render_scene, render_tools._compose)
        render_tools._render_scene, render_tools._compose = fake_render, fake_compose
        try:
            job = RenderJob(job_id="t", project_id=project_id)
            render_tools.render_storyboard(project, server._store, job, lambda stage, pct, sid: seen.append(pct), lambda: False)
        finally:
            render_tools._render_scene, render_tools._compose = original
        self.assertEqual(seen, sorted(seen), seen)
        self.assertEqual(seen[-1], 100)


class SettingsAndPatchTests(unittest.TestCase):
    def setUp(self):
        created = server.demo_create_project(name="Settings", fps=24, resolution="1280x720")
        self.project_id = _json_block(created)["project_id"]

    def test_update_project_settings(self):
        result = server.demo_update_project_settings(
            project_id=self.project_id, primary_color="#E6007E", accent_color="#00B4E6", default_voice="en-GB-SoniaNeural"
        )
        self.assertTrue(result.startswith("✅"), result)
        settings = server._store.load(self.project_id).settings
        self.assertEqual(settings.brand.primary, "#E6007E")
        self.assertEqual(settings.brand.accent, "#00B4E6")
        self.assertEqual(settings.default_voice, "en-GB-SoniaNeural")

    def test_update_project_settings_rejects_bad_values(self):
        self.assertTrue(server.demo_update_project_settings(project_id=self.project_id, primary_color="magenta").startswith("❌"))
        self.assertTrue(server.demo_update_project_settings(project_id=self.project_id, font_family="x; } body {").startswith("❌"))
        self.assertTrue(server.demo_update_project_settings(project_id=self.project_id, fps=25).startswith("❌"))
        self.assertTrue(server.demo_update_project_settings(project_id=self.project_id).startswith("❌"))
        self.assertIsNone(server._store.load(self.project_id).settings.brand.primary)

    def test_theme_change_resets_brand_unless_colours_given(self):
        server.demo_update_project_settings(project_id=self.project_id, primary_color="#E6007E")
        server.demo_update_project_settings(project_id=self.project_id, theme="saas-light")
        project = server._store.load(self.project_id)
        self.assertIsNone(project.settings.brand.primary)
        self.assertEqual(theme_css("saas-light", project.settings.brand)["--bg"], "#F8FAFC")
        server.demo_update_project_settings(project_id=self.project_id, theme="terminal", primary_color="#123456")
        project = server._store.load(self.project_id)
        css = theme_css("terminal", project.settings.brand)
        self.assertEqual(css["--primary"], "#123456")
        self.assertEqual(css["--bg"], "#0C0F0A")
        server.demo_update_project_settings(project_id=self.project_id, primary_color="theme")
        self.assertIsNone(server._store.load(self.project_id).settings.brand.primary)

    def test_patch_flow_camera_mode(self):
        added = server.demo_add_flow_diagram_scene(project_id=self.project_id, title="Flow", flow_spec=json.dumps(FLOW))
        scene_id = _json_block(added)["scene_id"]
        result = server.demo_update_scene(project_id=self.project_id, scene_id=scene_id, patch='{"flow_spec": {"camera_mode": "static"}}')
        self.assertTrue(result.startswith("✅"), result)
        scene = server._store.load(self.project_id).scenes[0]
        self.assertEqual(scene.flow_spec.camera_mode, "static")
        self.assertEqual(len(scene.flow_spec.edges), 1)

    def test_patch_rejects_locked_unknown_and_invalid_fields(self):
        added = server.demo_add_title_scene(project_id=self.project_id, title="Card")
        scene_id = _json_block(added)["scene_id"]
        for patch in ('{"scene_id": "x"}', '{"colour": "red"}', '{"style": "banner"}', '[1]', "{bad"):
            result = server.demo_update_scene(project_id=self.project_id, scene_id=scene_id, patch=patch)
            self.assertTrue(result.startswith("❌"), (patch, result))
        self.assertEqual(server._store.load(self.project_id).scenes[0].style, "intro")

    def test_patch_narration_clears_cached_audio(self):
        added = server.demo_add_title_scene(project_id=self.project_id, title="Card", narration_script="Hello there.")
        scene_id = _json_block(added)["scene_id"]
        project = server._store.load(self.project_id)
        project.scenes[0].audio_path = "audio/old.mp3"
        server._store.save(project)
        result = server.demo_update_scene(
            project_id=self.project_id, scene_id=scene_id, patch='{"narration_script": "New words.", "badge_case": "as_typed"}'
        )
        self.assertTrue(result.startswith("✅"), result)
        scene = server._store.load(self.project_id).scenes[0]
        self.assertIsNone(scene.audio_path)
        self.assertEqual(scene.badge_case, "as_typed")


@unittest.skipUnless(resolve_ffmpeg(), "ffmpeg is not installed")
class ClipMediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.media = Path(tempfile.mkdtemp(prefix="clip-media-"))
        cls.clip = _make_clip(cls.media / "take.mp4", 6.0)

    def setUp(self):
        created = server.demo_create_project(name="Clips", fps=24, resolution="1280x720")
        self.project_id = _json_block(created)["project_id"]

    def _add(self, **kwargs) -> str:
        result = server.demo_add_video_clip_scene(project_id=self.project_id, video_path=str(self.clip), **kwargs)
        self.assertTrue(result.startswith("✅"), result)
        return _json_block(result)["scene_id"]

    def _scene(self, scene_id):
        project = server._store.load(self.project_id)
        return project, next(item for item in project.scenes if item.scene_id == scene_id)

    def test_probe_media_reads_size_and_audio(self):
        info = probe_media(self.clip)
        self.assertEqual((info["width"], info["height"]), (1920, 1080))
        self.assertTrue(info["has_audio"])
        self.assertAlmostEqual(info["duration"], 6.0, delta=0.1)

    def test_silent_clip_lasts_as_long_as_its_footage(self):
        project, scene = self._scene(self._add(start_sec=1, end_sec=5, speed=2))
        self.assertAlmostEqual(render_tools.plan_duration(project, scene), 2.0, delta=0.05)
        project, scene = self._scene(self._add(start_sec=0.5))
        self.assertAlmostEqual(render_tools.plan_duration(project, scene), 5.5, delta=0.1)

    def test_fit_speed_matches_narration_length(self):
        project, scene = self._scene(self._add(speed_mode="fit", narration_script=" ".join(["word"] * 26)))
        speed = render_tools.clip_speed(project, scene)
        target = render_tools.scene_duration(project.settings, 12.0, 0)
        self.assertAlmostEqual(speed, 6.0 / target, places=3)
        self.assertAlmostEqual(render_tools.plan_duration(project, scene), target, delta=0.05)

    def test_insert_at_prepends(self):
        server.demo_add_title_scene(project_id=self.project_id, title="Existing")
        scene_id = self._add(insert_at=0)
        self.assertEqual(server._store.load(self.project_id).scenes[0].scene_id, scene_id)

    def test_unmuted_clip_keeps_original_audio_and_narration(self):
        scene_id = self._add(start_sec=0, end_sec=3, mute_original_audio=False)
        project, scene = self._scene(scene_id)
        narration = Path(project.folder) / "audio" / "voice.mp3"
        narration.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [resolve_ffmpeg(), "-y", "-f", "lavfi", "-i", "sine=frequency=880:duration=4", str(narration)],
            check=True,
            capture_output=True,
        )
        scene.audio_path = "audio/voice.mp3"
        scene.narration_source = "tts"
        duration = render_tools.plan_duration(project, scene)
        self.assertGreater(duration, 4.0)
        dest = Path(project.folder) / "renders" / "clip.mp4"
        log = Path(project.folder) / "scenes" / scene_id / "ffmpeg.log"
        render_tools._render_video(project, scene, dest, duration, log)
        info = probe_media(dest)
        self.assertTrue(info["has_audio"])
        self.assertAlmostEqual(info["duration"], duration, delta=0.1)
        self.assertEqual((info["width"], info["height"]), (1280, 720))
        self.assertFalse(dest.with_name("clip-raw.mp4").exists())

    def test_zoomed_clip_renders_at_constant_size(self):
        regions = json.dumps([{"start_sec": 1, "end_sec": 3, "x": 100, "y": 100, "w": 300, "h": 500}])
        scene_id = self._add(end_sec=4, zoom_regions=regions)
        project, scene = self._scene(scene_id)
        duration = render_tools.plan_duration(project, scene)
        dest = Path(project.folder) / "renders" / "zoom.mp4"
        render_tools._render_video(project, scene, dest, duration, Path(project.folder) / "zoom.log")
        info = probe_media(dest)
        self.assertEqual((info["width"], info["height"]), (1280, 720))
        self.assertAlmostEqual(info["duration"], 4.0, delta=0.1)

    def test_preview_video_clip_scene(self):
        regions = json.dumps([{"start_sec": 1, "end_sec": 3, "x": 0, "y": 0, "w": 960, "h": 540}])
        scene_id = self._add(zoom_regions=regions)
        result = server.demo_preview_frame(project_id=self.project_id, scene_id=scene_id, timestamp_sec=2.0)
        self.assertTrue(result.startswith("✅"), result)
        png = Path(_json_block(result)["png"])
        from PIL import Image

        with Image.open(png) as image:
            self.assertEqual(image.size, (1280, 720))

    @unittest.skipUnless(chromium_executable(), "Playwright Chromium is not installed")
    def test_title_over_background_video_preview(self):
        added = server.demo_add_title_scene(
            project_id=self.project_id, title="Over video", background_path=str(self.clip), background_dim=0.3, duration_sec=2
        )
        self.assertTrue(added.startswith("✅"), added)
        scene_id = _json_block(added)["scene_id"]
        result = server.demo_preview_frame(project_id=self.project_id, scene_id=scene_id, timestamp_sec=1.0)
        self.assertTrue(result.startswith("✅"), result)
        from PIL import Image

        with Image.open(Path(_json_block(result)["png"])) as image:
            colours = image.convert("RGB").resize((64, 36)).getcolors(64 * 36)
        self.assertGreater(len(colours or []), 40)

    def test_background_rejects_unknown_type(self):
        bogus = self.media / "notes.txt"
        bogus.write_text("x", encoding="utf-8")
        result = server.demo_add_title_scene(project_id=self.project_id, title="Bad", background_path=str(bogus))
        self.assertTrue(result.startswith("❌"), result)


if __name__ == "__main__":
    unittest.main()
