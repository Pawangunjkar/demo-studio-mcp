"""
FFmpeg argument-list tests for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

These tests never run ffmpeg. They check the command lists.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from demo_studio_mcp.ffmpeg_composer import (  # noqa: E402
    build_caption_command,
    build_concat_command,
    build_duck_script,
    build_xfade_script,
    write_concat_list,
)
from demo_studio_mcp.subtitles import Cue, write_lower_third_ass  # noqa: E402


class FfmpegCommandTests(unittest.TestCase):
    def test_three_scene_xfade_offsets(self):
        graph, offsets = build_xfade_script([4, 5, 6], "fade", 0.5)
        self.assertEqual(len(offsets), 2)
        self.assertAlmostEqual(offsets[0], 3.5)
        self.assertAlmostEqual(offsets[1], 8.0)
        self.assertEqual(graph.count("xfade="), 2)
        self.assertEqual(graph.count("acrossfade="), 2)
        self.assertIn("transition=fade", graph)

    def test_per_boundary_transitions_and_overlaps(self):
        from demo_studio_mcp.ffmpeg_composer import output_duration, scene_start_times

        graph, offsets = build_xfade_script([4, 5, 6], ["circleopen", "zoomin"], [0.5, 1.0])
        self.assertEqual(offsets, [3.5, 7.5])
        self.assertIn("xfade=transition=circleopen:duration=0.5:offset=3.500", graph)
        self.assertIn("xfade=transition=zoomin:duration=1:offset=7.500", graph)
        self.assertIn("acrossfade=d=1:", graph)
        self.assertEqual(scene_start_times([4, 5, 6], ["circleopen", "zoomin"], [0.5, 1.0]), [0.0, 3.5, 7.5])
        self.assertEqual(output_duration([4, 5, 6], ["circleopen", "zoomin"], [0.5, 1.0]), 13.5)
        self.assertEqual(scene_start_times([4, 5], "none", 0.5), [0.0, 4.0], "none overlaps nothing")

    def test_none_transition_uses_concat_demuxer(self):
        folder = Path(tempfile.mkdtemp())
        listing = write_concat_list([folder / "a.mp4", folder / "b.mp4"], folder / "concat.txt")
        cmd = build_concat_command("ffmpeg", listing, folder / "out.mp4")
        self.assertEqual(cmd[1:5], ["-y", "-f", "concat", "-safe"])
        self.assertIn("0", cmd)
        text = listing.read_text(encoding="utf-8")
        self.assertIn("file '", text)

    def test_caption_burn_uses_bare_name_for_windows_path(self):
        folder = Path(tempfile.mkdtemp())
        source = Path(tempfile.mkdtemp(prefix="demo-studio-captions-src-"))
        caption = source / "demo-studio-captions.ass"
        caption.write_text(write_lower_third_ass([Cue(0, 1, "Hello")], 1920, 1080), encoding="utf-8")
        work = folder / "work"
        video = work / "in.mp4"
        work.mkdir()
        video.write_bytes(b"mp4")
        output = work / "out.mp4"
        cmd, graph = build_caption_command("ffmpeg", video, caption, work, "lower_third", 1080, output)
        self.assertIn("ass=captions.ass", graph)
        self.assertNotIn("subtitles=captions.srt", graph)
        self.assertNotIn("C:", graph)
        self.assertNotIn("C:\\", " ".join(cmd))
        burned = (work / "captions.ass").read_text(encoding="utf-8")
        self.assertIn("PlayResX: 1920", burned)
        self.assertIn("PlayResY: 1080", burned)
        self.assertIn("caption_filter.txt", cmd)

    def test_ducking_chain(self):
        graph = build_duck_script(12.5)
        self.assertIn("loudnorm=I=-16:TP=-1.5:LRA=11", graph)
        self.assertIn("volume=0.15", graph)
        self.assertIn("sidechaincompress=threshold=0.02:ratio=8:attack=20:release=400", graph)
        self.assertIn("amix=", graph)
        self.assertIn("asplit=2[narr][key]", graph)
        self.assertLess(graph.index("amix="), graph.index("loudnorm="), "loudness is normalised after the mix")
        self.assertEqual(graph.count("[narr]"), 2, "each label is produced once and consumed once")


if __name__ == "__main__":
    unittest.main()
