"""
Built-in music beds for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

"builtin:ambient" is a soft pad (Dmaj7 - Bm7 - Gmaj7 - Asus2, 4.8 s per chord,
sin^2 crossfades, slow per-note swell, +-7 cent stereo detune) synthesised by
ffmpeg's aevalsrc, so no music file or extra Python package is needed. The pad
never goes above 600 Hz, so it is generated at 8 kHz and resampled.
"""

from __future__ import annotations

import math
from pathlib import Path

from demo_studio_mcp.ffmpeg_composer import require_ffmpeg, run_ffmpeg

BUILTIN_PREFIX = "builtin:"
BUILTIN_BEDS = ("ambient",)
CHORDS = ((38, 50, 54, 57, 61), (35, 47, 50, 54, 57), (31, 43, 47, 50, 54), (33, 45, 47, 52, 57))
CHORD_LEN = 4.8
CHORD_XF = 1.6
SYNTH_RATE = 8000
# Puts the pad near -20 dBFS RMS with peaks around -8 dBFS (measured on the generated bed).
BED_GAIN = 0.226


def builtin_name(path: str | None) -> str | None:
    """The bed name for "builtin:<name>", or None for a file path."""
    if not path or not path.lower().startswith(BUILTIN_PREFIX):
        return None
    name = path[len(BUILTIN_PREFIX):].strip().lower()
    if name not in BUILTIN_BEDS:
        raise ValueError(f"unknown built-in music {path!r}; available: " + ", ".join(BUILTIN_PREFIX + bed for bed in BUILTIN_BEDS))
    return name


def _note_hz(note: int) -> float:
    return 440.0 * 2 ** ((note - 69) / 12)


def ambient_expression(cents: float) -> str:
    """aevalsrc expression of one channel of the ambient pad."""
    period = CHORD_LEN * len(CHORDS)
    terms = []
    for index, chord in enumerate(CHORDS):
        centre = index * CHORD_LEN + CHORD_LEN / 2
        distance = f"abs(mod(t-{centre:.3f}+{period / 2:.3f},{period:.3f})-{period / 2:.3f})"
        envelope = f"pow(sin(clip(({CHORD_LEN / 2 + CHORD_XF:.3f}-{distance})/{2 * CHORD_XF:.3f},0,1)*PI/2),2)"
        notes = []
        for j, note in enumerate(chord):
            freq = _note_hz(note) * 2 ** (cents / 1200)
            amp = 0.55 if j == 0 else 0.32
            lfo = f"(0.75+0.25*sin({2 * math.pi * (0.07 + 0.02 * j):.5f}*t+{j}))"
            tone = f"(sin({2 * math.pi * freq:.4f}*t+{j})+0.18*sin({4 * math.pi * freq:.4f}*t))"
            notes.append(f"{amp}*{lfo}*{tone}")
        terms.append(f"{envelope}*(" + "+".join(notes) + ")")
    return f"{BED_GAIN}*(" + "+".join(terms) + ")"


def builtin_bed(name: str, seconds: float, cache_dir: Path) -> Path:
    """A cached 48 kHz stereo WAV of the built-in bed, at least `seconds` long."""
    length = max(10, math.ceil(seconds / 10) * 10)
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / f"{name}-{length}s.wav"
    if target.is_file() and target.stat().st_size > 0:
        return target
    expr = ambient_expression(-7) + "|" + ambient_expression(7)
    script = cache_dir / f"{name}.txt"
    script.write_text(f"aevalsrc=exprs='{expr}':s={SYNTH_RATE}:d={length},aresample=48000[out]", encoding="utf-8")
    cmd = [require_ffmpeg(), "-y", "-filter_complex_script", str(script), "-map", "[out]", "-c:a", "pcm_s16le", str(target)]
    run_ffmpeg(cmd, cache_dir / f"{name}.log", max(60, length))
    return target
