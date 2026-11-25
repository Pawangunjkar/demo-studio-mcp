"""
Chromium and FFmpeg integration tests for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Skipped when Chromium or FFmpeg is not installed. No network is required
except the optional title-card narration test, which uses a fake provider.
"""

from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

_HOME = tempfile.mkdtemp(prefix="demo-studio-render-")
os.environ["DEMO_STUDIO_HOME"] = _HOME
os.environ["DEMO_STUDIO_CACHE_DIR"] = str(Path(_HOME) / "creds")
os.environ["DEMO_STUDIO_ALLOW_FILE_URLS"] = "1"

from demo_studio_mcp.binaries import chromium_executable, resolve_ffmpeg  # noqa: E402


def _need_media(test: unittest.TestCase) -> None:
    if not resolve_ffmpeg():
        test.skipTest("ffmpeg is not installed")
    if not chromium_executable():
        test.skipTest("Playwright Chromium is not installed")


class RenderIntegrationTests(unittest.TestCase):
    def test_flow_preview_frames_differ(self):
        _need_media(self)
        from demo_studio_mcp import server

        created = server.demo_create_project(
            name="Preview Flow", theme="saas-dark", aspect_ratio="16:9", fps=24, resolution="1280x720"
        )
        self.assertIn("project_id:", created)
        project_id = created.split("project_id: ")[1].splitlines()[0].strip()
        spec = """
        {"layout":"left_to_right","nodes":[
          {"id":"client","label":"Web Client","icon":"browser"},
          {"id":"api","label":"API Gateway","icon":"gateway"},
          {"id":"svc","label":"Order Service","icon":"server"},
          {"id":"db","label":"PostgreSQL","icon":"database"}],
         "edges":[
          {"id":"e1","from":"client","to":"api","packets":2},
          {"id":"e2","from":"api","to":"svc","packets":1},
          {"id":"e3","from":"svc","to":"db","packets":1}],
         "steps":[
          {"at":{"time_sec":0.2},"activate":["client"],"camera":"client","caption":"Start"},
          {"at":{"time_sec":6.2},"activate":["svc","db"],"reveal_edges":["e2","e3"],"send_packets":["e3"],"camera":"svc","caption":"Stored"}]}
        """
        added = server.demo_add_flow_diagram_scene(project_id=project_id, title="Checkout", flow_spec=spec)
        self.assertTrue(added.startswith("✅"), added)
        scene_id = added.split("scene_id: ")[1].splitlines()[0].strip()
        early = server.demo_preview_frame(project_id=project_id, scene_id=scene_id, timestamp_sec=0.5)
        late = server.demo_preview_frame(project_id=project_id, scene_id=scene_id, timestamp_sec=6.0)
        self.assertTrue(early.startswith("✅"), early)
        self.assertTrue(late.startswith("✅"), late)
        early_path = Path(early.split("png: ")[1].splitlines()[0].strip())
        late_path = Path(late.split("png: ")[1].splitlines()[0].strip())
        self.assertNotEqual(hashlib.sha256(early_path.read_bytes()).hexdigest(), hashlib.sha256(late_path.read_bytes()).hexdigest())

    def test_cancel_render_stops_quickly(self):
        _need_media(self)
        from demo_studio_mcp import server

        created = server.demo_create_project(
            name="Cancel Me", theme="minimal", aspect_ratio="16:9", fps=24, resolution="1280x720"
        )
        project_id = created.split("project_id: ")[1].splitlines()[0].strip()
        server.demo_add_title_scene(project_id=project_id, title="Long", duration_sec=20, style="intro")
        queued = server._jobs.create(
            server._store.load(project_id),
            voice=None,
            tts_provider="edge",
            burn_subtitles=False,
            caption_style="lower_third",
            transition_type="none",
            bg_music_path=None,
            write_vtt=False,
            overwrite=False,
        )
        deadline = time.time() + 8
        while time.time() < deadline and server._jobs.get(queued.job_id).state == "queued":
            time.sleep(0.1)
        cancelled = server.demo_cancel_render(job_id=queued.job_id)
        self.assertIn("Cancel requested", cancelled)
        limit = time.time() + 5
        state = server._jobs.get(queued.job_id).state
        while time.time() < limit and state not in ("cancelled", "failed", "succeeded"):
            time.sleep(0.2)
            state = server._jobs.get(queued.job_id).state
        self.assertEqual(state, "cancelled", server.demo_get_render_status(job_id=queued.job_id))

    def test_local_web_recording_renders(self):
        _need_media(self)
        from demo_studio_mcp import server

        page = Path(_HOME) / "walk.html"
        page.write_text(
            "<!doctype html><html><body><button id='go'>Go</button><p id='out'>waiting</p>"
            "<script>document.getElementById('go').onclick=()=>{document.getElementById('out').textContent='done'};</script>"
            "</body></html>",
            encoding="utf-8",
        )
        created = server.demo_create_project(
            name="Web Walk", theme="saas-dark", aspect_ratio="16:9", fps=24, resolution="1280x720"
        )
        project_id = created.split("project_id: ")[1].splitlines()[0].strip()
        actions = '[{"type":"click","selector":"#go"},{"type":"wait","ms":200}]'
        recorded = server.demo_record_web_clip(project_id=project_id, url=page.as_uri(), actions=actions, narration_script=None)
        self.assertTrue(recorded.startswith("✅"), recorded)
        import asyncio

        result = asyncio.run(
            server.demo_render_project(project_id=project_id, async_mode=False, burn_subtitles=False, transition_type="none")
        )
        self.assertIn("Render finished", result, result)
        self.assertIn(".mp4", result)


if __name__ == "__main__":
    unittest.main()
