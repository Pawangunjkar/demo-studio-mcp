"""
Subtitle round-trip tests for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from demo_studio_mcp.models import WordTiming  # noqa: E402
from demo_studio_mcp.subtitles import (  # noqa: E402
    align_words_to_script,
    cues_from_words,
    parse_srt,
    parse_vtt,
    write_ass,
    write_srt,
    write_vtt,
)


def _words(text: str, step: float = 0.4) -> list[WordTiming]:
    parts = text.split()
    return [
        WordTiming(text=part, start_sec=index * step, end_sec=(index + 1) * step)
        for index, part in enumerate(parts)
    ]


class SubtitleTests(unittest.TestCase):
    def test_srt_round_trip(self):
        cues = cues_from_words(_words("Hello world. This is a short caption."))
        parsed = parse_srt(write_srt(cues))
        self.assertEqual(len(parsed), len(cues))
        self.assertEqual(parsed[0].text.split()[0], "Hello")
        self.assertAlmostEqual(parsed[0].start_sec, cues[0].start_sec, places=2)

    def test_vtt_round_trip_ignores_cue_settings(self):
        cues = cues_from_words(_words("One two three."))
        text = write_vtt(cues).replace("--> ", "--> ", 1)
        text = text.replace("\nOne", " align:start\nOne", 1)
        parsed = parse_vtt(text)
        self.assertEqual(parsed[0].text.split()[0], "One")
        self.assertIn(".", write_vtt(cues).split("-->")[0] or write_vtt(cues))

    def test_cues_respect_limits(self):
        words = _words(" ".join(["word"] * 40), step=0.2)
        cues = cues_from_words(words)
        for cue in cues:
            self.assertLessEqual(cue.end_sec - cue.start_sec, 6.05)
            for line in cue.text.splitlines():
                self.assertLessEqual(len(line), 42)
            self.assertLessEqual(len(cue.text.splitlines()), 2)

    def test_long_sentence_has_no_orphan_tail(self):
        sentence = "Next up are code search with Solr and integrations with Jira, Perforce, and Jenkins."
        cues = cues_from_words(_words(sentence, step=0.3))
        self.assertGreaterEqual(len(cues), 2)
        self.assertGreater(len(cues[-1].text.split()), 2)
        self.assertTrue(cues[-1].text.rstrip().endswith("Jenkins."))
        self.assertEqual(" ".join(cue.text.replace("\n", " ") for cue in cues), sentence)
        for cue in cues:
            self.assertLessEqual(len(cue.text.splitlines()), 2)
            for line in cue.text.splitlines():
                self.assertLessEqual(len(line), 42)

    def test_short_sentence_stays_one_cue(self):
        cues = cues_from_words(_words("Done."))
        self.assertEqual([cue.text for cue in cues], ["Done."])

    def test_alignment_keeps_sentence_punctuation(self):
        script = "Alpha one. Beta two. Gamma three."
        heard = _words("Alpha one Beta two Gamma three", step=0.3)
        aligned = align_words_to_script(script, heard)
        cues = cues_from_words(aligned)
        self.assertGreaterEqual(len(cues), 3)
        for cue in cues:
            self.assertTrue(cue.text.rstrip().endswith("."))
            self.assertLessEqual(len(cue.text.splitlines()), 2)
            for line in cue.text.splitlines():
                self.assertLessEqual(len(line), 42)
            self.assertLessEqual(cue.end_sec - cue.start_sec, 6.05)
        blob = " ".join(cue.text.replace("\n", " ") for cue in cues)
        self.assertIn("Alpha one.", blob)
        for cue in cues:
            parts = [part for part in cue.text.replace("\n", " ").split(".") if part.strip()]
            self.assertLessEqual(len(parts), 1)

    def test_alignment_tolerates_extra_and_missing_words(self):
        extra = align_words_to_script("One two.", _words("One extra two"))
        self.assertEqual([word.text for word in extra], ["One", "two."])
        missing = align_words_to_script("One two three.", _words("One three"))
        self.assertEqual([word.text for word in missing], ["One", "two", "three."])
        self.assertEqual(len({(round(word.start_sec, 3), round(word.end_sec, 3)) for word in missing}), 3)

    def test_ass_karaoke_has_k_tags(self):
        ass = write_ass(_words("Hello world"), 1920, 1080)
        self.assertIn("\\k", ass)
        self.assertIn("Hello", ass)
        self.assertIn("PlayResX: 1920", ass)


if __name__ == "__main__":
    unittest.main()
