"""
Stdio transport test for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Starts demo_studio_mcp and checks that every stdout line is JSON-RPC.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"


class StdioTests(unittest.TestCase):
    def test_initialize_and_tools_list_are_json(self):
        home = tempfile.mkdtemp(prefix="demo-studio-stdio-")
        env = os.environ.copy()
        env["DEMO_STUDIO_HOME"] = home
        env["DEMO_STUDIO_CACHE_DIR"] = str(Path(home) / "creds")
        env["MCP_TRANSPORT"] = "stdio"
        env["PYTHONPATH"] = str(SRC) + os.pathsep + env.get("PYTHONPATH", "")
        python = ROOT / ".venv" / "Scripts" / "python.exe"
        if not python.is_file():
            python = Path(sys.executable)
        process = subprocess.Popen(
            [str(python), "-m", "demo_studio_mcp"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=str(ROOT),
            env=env,
            text=True,
            encoding="utf-8",
        )
        messages = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "demo-test", "version": "0.0.1"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ]
        payload = "".join(json.dumps(message) + "\n" for message in messages)
        timer = threading.Timer(60, process.kill)
        timer.start()
        received: list[str] = []
        try:
            process.stdin.write(payload)
            process.stdin.flush()
            while True:
                line = process.stdout.readline()
                if not line:
                    break
                received.append(line)
                try:
                    if json.loads(line).get("id") == 2:
                        break
                except json.JSONDecodeError:
                    pass
            stdout_rest, stderr = process.communicate(timeout=20)
        finally:
            timer.cancel()
        if process.returncode not in (0, None) and not received:
            self.fail(f"server timed out or crashed\nstderr:\n{stderr}")
        stdout = "".join(received) + stdout_rest
        lines = [line for line in stdout.splitlines() if line.strip()]
        self.assertTrue(lines, f"no stdout\nstderr:\n{stderr}")
        parsed = []
        for line in lines:
            try:
                parsed.append(json.loads(line))
            except json.JSONDecodeError as exc:
                self.fail(f"stdout line is not JSON: {line!r} ({exc})\nstderr:\n{stderr}")
        init = next(item for item in parsed if item.get("id") == 1)
        self.assertIn("result", init, stderr)
        self.assertEqual(init["result"]["serverInfo"]["name"], "demo-studio")
        tools = next(item for item in parsed if item.get("id") == 2)
        listed = tools["result"]["tools"]
        names = [tool["name"] for tool in listed]
        required = {
            "demo_check_environment",
            "demo_set_tts_credentials",
            "demo_list_voices",
            "demo_create_project",
            "demo_list_projects",
            "demo_get_project",
            "demo_update_project_settings",
            "demo_delete_project",
            "demo_add_title_scene",
            "demo_add_screenshot_scene",
            "demo_add_summary_slide",
            "demo_update_scene",
            "demo_validate_flow_spec",
            "demo_add_flow_diagram_scene",
            "demo_record_web_clip",
            "demo_add_video_clip_scene",
            "demo_import_audio_or_transcript",
            "demo_reorder_scenes",
            "demo_delete_scene",
            "demo_preview_frame",
            "demo_render_project",
            "demo_get_render_status",
            "demo_cancel_render",
            "demo_export_presentation",
            "demo_list_themes",
            "demo_create_theme",
            "demo_preview_theme",
            "demo_delete_theme",
            "demo_set_project_theme",
            "demo_add_hero_scene",
            "demo_add_demo_split_scene",
            "demo_add_story_scene",
            "demo_add_timeline_scene",
            "demo_add_process_kpi_scene",
            "demo_add_tiles_scene",
            "demo_add_bullets_scene",
            "demo_add_compare_scene",
            "demo_add_chart_scene",
            "demo_add_quote_scene",
            "demo_add_code_scene",
            "demo_add_multi_clip_scene",
            "demo_add_scene",
            "demo_duplicate_scene",
            "demo_export_storyboard",
            "demo_import_storyboard",
            "demo_list_scene_types",
            "demo_contact_sheet",
            "demo_verify_render",
        }
        self.assertEqual(set(names), required)
        for tool in listed:
            self.assertTrue(tool.get("description"), tool["name"])


if __name__ == "__main__":
    unittest.main()
