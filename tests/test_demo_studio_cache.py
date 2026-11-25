"""
Cache and project-store tests for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

_TMP = tempfile.mkdtemp(prefix="demo-studio-cache-")
os.environ["DEMO_STUDIO_HOME"] = _TMP
os.environ["DEMO_STUDIO_CACHE_DIR"] = str(Path(_TMP) / "creds")

from demo_studio_mcp.models import TitleScene  # noqa: E402
from demo_studio_mcp.project_store import (  # noqa: E402
    ProjectStore,
    cache_clip_path,
    content_hash,
    cached_clip,
)


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.store = ProjectStore()
        self.project = self.store.create("Cache Demo", None, "saas-dark", "16:9", (1280, 720), 30)

    def test_atomic_project_json_and_ids(self):
        path = Path(self.project.folder) / "project.json"
        self.assertTrue(path.is_file())
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertTrue(self.project.project_id.startswith("cache-demo-"))
        self.assertEqual(len(self.project.project_id.split("-")[-1]), 6)
        scene = TitleScene(scene_id=self.store.new_scene_id(), title="Intro")
        self.assertRegex(scene.scene_id, r"^scn_[0-9a-f]{8}$")
        self.project.scenes.append(scene)
        self.store.save(self.project)
        loaded = self.store.load(self.project.project_id)
        self.assertEqual(loaded.scenes[0].title, "Intro")
        self.assertFalse((path.parent / "project.json.tmp").exists())

    def test_hash_ignores_status_and_changes_with_asset(self):
        scene = TitleScene(scene_id="scn_aabbccdd", title="Intro", narration_script="Hello there.")
        scene.status = "rendered"
        scene.duration_sec = 9
        first = content_hash(self.project, scene, "en-US-AriaNeural", "edge")
        scene.status = "error"
        scene.clip_path = "renders/nope.mp4"
        scene.word_timings = []
        second = content_hash(self.project, scene, "en-US-AriaNeural", "edge")
        self.assertEqual(first, second)
        self.assertNotEqual(first, content_hash(self.project, scene, "en-US-GuyNeural", "edge"))
        asset = Path(self.project.folder) / "assets" / "note.txt"
        asset.write_text("one", encoding="utf-8")
        scene.audio_path = "assets/note.txt"
        with_asset = content_hash(self.project, scene, "en-US-AriaNeural", "edge")
        asset.write_text("two", encoding="utf-8")
        changed = content_hash(self.project, scene, "en-US-AriaNeural", "edge")
        self.assertNotEqual(with_asset, changed)

    def test_cache_hit_uses_hash_filename(self):
        scene = TitleScene(scene_id="scn_11223344", title="Intro")
        digest = content_hash(self.project, scene, "en-US-AriaNeural", "edge")
        clip = cache_clip_path(self.project, scene.scene_id, digest)
        self.assertIsNone(cached_clip(self.project, scene, "en-US-AriaNeural", "edge"))
        clip.parent.mkdir(parents=True, exist_ok=True)
        clip.write_bytes(b"not-a-real-mp4-but-nonzero")
        found = cached_clip(self.project, scene, "en-US-AriaNeural", "edge")
        self.assertEqual(found, clip)
        self.assertTrue(clip.name.startswith("scn_11223344-"))
        self.assertEqual(len(clip.stem.split("-")[-1]), 12)

    def test_copy_asset_stays_inside_project(self):
        source = Path(self.project.folder).parent / "outside.txt"
        source.write_text("pixel", encoding="utf-8")
        relative = self.store.copy_asset(str(source), self.project)
        copied = Path(self.project.folder) / relative
        self.assertTrue(copied.is_file())
        self.assertEqual(copied.read_text(encoding="utf-8"), "pixel")
        self.assertTrue(str(relative).startswith("assets/"))


if __name__ == "__main__":
    unittest.main()
