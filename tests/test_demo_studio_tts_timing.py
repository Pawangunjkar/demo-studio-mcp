"""
TTS timing tests for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Uses a fake provider so the test stays offline.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from demo_studio_mcp.models import Settings  # noqa: E402
from demo_studio_mcp.tts_engine import estimate_timings, scene_duration, shift_timings  # noqa: E402


class FakeTTS:
    name = "fake"

    async def synthesize(self, text: str, voice: str, out_path: Path):
        out_path.write_bytes(b"not-audio")
        return estimate_timings(text, 2.0)


class TimingTests(unittest.TestCase):
    def test_padding_shifts_words_and_duration_includes_audio(self):
        folder = Path(tempfile.mkdtemp())
        words = asyncio.run(FakeTTS().synthesize("Hello there friend.", "voice", folder / "a.mp3"))
        shifted = shift_timings(words, 0.4)
        self.assertAlmostEqual(shifted[0].start_sec, words[0].start_sec + 0.4)
        self.assertTrue(all(word.estimated for word in shifted))
        settings = Settings(resolution=(1280, 720))
        duration = scene_duration(settings, 2.0, 0)
        self.assertAlmostEqual(duration, 0.4 + 2.0 + 0.6)
        longer = scene_duration(settings, 2.0, 9.0)
        self.assertEqual(longer, 9.0)

    def test_estimated_timings_cover_the_audio(self):
        words = estimate_timings("one two three", 3.0)
        self.assertEqual(len(words), 3)
        self.assertAlmostEqual(words[0].start_sec, 0)
        self.assertAlmostEqual(words[-1].end_sec, 3.0)


if __name__ == "__main__":
    unittest.main()
