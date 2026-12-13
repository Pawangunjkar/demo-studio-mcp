"""Tests for Demo Studio plugin hook, clash refusal, broken plugin resilience, and theme cleanup."""

from __future__ import annotations

import asyncio
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

os.environ.setdefault("DEMO_STUDIO_HOME", tempfile.mkdtemp(prefix="demo-studio-plugins-test-"))

from demo_studio_mcp import server  # noqa: E402
from demo_studio_mcp.catalog import RECIPES, unregister_recipes  # noqa: E402
from demo_studio_mcp.ffmpeg_composer import require_ffmpeg, run_ffmpeg  # noqa: E402
from demo_studio_mcp.music import builtin_bed, builtin_name, unregister_music_bed  # noqa: E402
from demo_studio_mcp.plugins import PluginContext, load_plugins  # noqa: E402
from demo_studio_mcp.themes import resolve_theme, unregister_theme_dir  # noqa: E402


class _FakeEntryPoint:
    def __init__(self, name: str, fn, value: str = "fake:plugin"):
        self.name = name
        self.value = value
        self._fn = fn

    def load(self):
        return self._fn


def _json_block(text: str) -> dict:
    marker = "```json\n"
    start = text.index(marker) + len(marker)
    end = text.index("\n```", start)
    return json.loads(text[start:end])


class PluginHookTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = Path(tempfile.mkdtemp(prefix="ds-plugin-"))
        self._added_theme_dirs: list[Path] = []
        self._added_recipes: list[str] = []
        self._added_beds: list[str] = []

    def tearDown(self) -> None:
        for tdir in self._added_theme_dirs:
            unregister_theme_dir(tdir)
        unregister_recipes(self._added_recipes)
        for bed in self._added_beds:
            unregister_music_bed(bed)
        shutil.rmtree(self._tmp, ignore_errors=True)

    def test_plugin_adds_theme_recipe_and_music_bed_and_tools_see_all(self) -> None:
        tdir = self._tmp / "themes"
        tdir.mkdir()
        (tdir / "plugin-slate.json").write_text(
            json.dumps({
                "name": "plugin-slate",
                "label": "Plugin Slate",
                "description": "Added by test plugin",
                "mode": "dark",
                "palette": {
                    "bg": "#0B1120", "bg2": "#111827", "text": "#F8FAFC", "muted": "#94A3B8",
                    "primary": "#38BDF8", "accent": "#818CF8", "card": "#1E293B", "line": "#334155",
                    "caption_bg": "rgba(11, 17, 32, 0.86)",
                },
            }),
            encoding="utf-8",
        )

        def _build_tone(seconds: float, cache_dir: Path) -> Path:
            cache_dir.mkdir(parents=True, exist_ok=True)
            out = cache_dir / "test_chime.wav"
            cmd = [
                require_ffmpeg(), "-y", "-f", "lavfi",
                "-i", f"sine=frequency=440:duration={max(1.0, seconds):.2f}",
                "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out),
            ]
            run_ffmpeg(cmd, cache_dir / "test_chime.log", 30)
            return out

        def _plugin(pctx: PluginContext) -> None:
            self.assertEqual(
                set(PluginContext.__slots__) | {"add_theme_dir", "add_recipes", "add_music_bed"},
                {"mcp", "store", "jobs", "add_theme_dir", "add_recipes", "add_music_bed"},
            )
            pctx.add_theme_dir(tdir)
            self._added_theme_dirs.append(tdir)
            added = pctx.add_recipes({
                "plugin_demo": {
                    "title": "Plugin test recipe",
                    "length": "20 s",
                    "use": "Plugin test storyboard",
                    "settings": {"theme": "plugin-slate"},
                    "scenes": [
                        {"type": "title", "title": "Plugin Hello", "narration_script": "Hello from plugin."},
                    ],
                }
            })
            self._added_recipes.extend(added)
            b = pctx.add_music_bed("test_chime", _build_tone)
            self._added_beds.append(b)

        loaded = load_plugins(
            server.mcp,
            server._store,
            server._jobs,
            entry_points_fn=lambda: [_FakeEntryPoint("test-plugin", _plugin)],
        )
        self.assertEqual(loaded, ["test-plugin"])

        # Theme visible to demo_list_themes and resolve_theme
        themes_out = server.demo_list_themes(query="plugin-slate")
        self.assertIn("plugin-slate", themes_out)
        self.assertEqual(resolve_theme("plugin-slate").label, "Plugin Slate")

        # Recipe visible to demo_list_scene_types and demo_import_storyboard
        types_out = server.demo_list_scene_types()
        self.assertIn("plugin_demo", types_out)
        self.assertIn("plugin_demo", RECIPES)

        created = server.demo_create_project(name="Plugin Check", theme="plugin-slate")
        pid = _json_block(created)["project_id"]
        imported = server.demo_import_storyboard(project_id=pid, storyboard="recipe:plugin_demo")
        self.assertTrue(imported.startswith("✅"), imported)

        # Music bed accepted by builtin_name and demo_render_project bg_music_path
        self.assertEqual(builtin_name("builtin:test_chime"), "test_chime")
        wav = builtin_bed("test_chime", 1.5, self._tmp / "bed_cache")
        self.assertTrue(wav.is_file() and wav.stat().st_size > 1000)

        rendered = asyncio.run(
            server.demo_render_project(project_id=pid, bg_music_path="builtin:test_chime", async_mode=True)
        )
        self.assertTrue(rendered.startswith("✅"), rendered)
        job_id = _json_block(rendered)["job_id"]
        server.demo_cancel_render(job_id=job_id)

    def test_broken_plugin_logs_one_line_to_stderr_and_clashes_are_refused(self) -> None:
        def _boom(_pctx: PluginContext) -> None:
            raise RuntimeError("plugin exploded intentionally")

        buf = io.StringIO()
        old_err = sys.stderr
        try:
            sys.stderr = buf
            loaded = load_plugins(
                server.mcp,
                server._store,
                server._jobs,
                entry_points_fn=lambda: [_FakeEntryPoint("broken-plugin", _boom)],
            )
        finally:
            sys.stderr = old_err

        self.assertEqual(loaded, [])
        lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
        self.assertEqual(len(lines), 1)
        self.assertIn("broken-plugin", lines[0])

        # Clash checks
        ctx = PluginContext(server.mcp, server._store, server._jobs)
        with self.assertRaises(ValueError):
            ctx.add_recipes({"product_demo": {"title": "Dup", "scenes": [{"type": "title", "title": "x"}]}})
        with self.assertRaises(ValueError):
            ctx.add_music_bed("ambient", lambda s, d: d / "a.wav")

        clash_dir = self._tmp / "clash_themes"
        clash_dir.mkdir()
        (clash_dir / "saas-dark.json").write_text("{}", encoding="utf-8")
        with self.assertRaises(ValueError):
            ctx.add_theme_dir(clash_dir)

    def test_telecom_ai_replaces_legacy_name_with_hidden_alias(self) -> None:
        listed = server.demo_list_themes()
        self.assertIn("telecom-ai", listed)
        self.assertNotIn("Amdocs", listed)
        # Hidden alias still resolves existing projects
        legacy = "-".join(("amdocs", "aos"))
        self.assertNotIn(legacy, listed)
        self.assertEqual(resolve_theme(legacy).name, "telecom-ai")


if __name__ == "__main__":
    unittest.main()
