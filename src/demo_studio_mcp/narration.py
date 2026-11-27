"""
Per-line narration and the scene clock.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

In "lines" mode every narration line (an explicit narration_lines entry, or a
sentence of narration_script) is synthesized on its own, trimmed of leading
and trailing silence, and cached under audio/lines/ by provider, voice,
prosody and spoken text, so editing one line re-synthesizes only that line.
Lines are placed at lead + sum(previous durations) + k * gap, which gives
every scene element an exact clock: anchors {"sentence": k, "frac": f} map to
line_starts[k] + f * line_durations[k].
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import wave
from array import array
from dataclasses import dataclass
from pathlib import Path

from demo_studio_mcp.ffmpeg_composer import require_ffmpeg
from demo_studio_mcp.models import Project, StepAt, WordTiming
from demo_studio_mcp.subtitles import align_words_to_script, sentence_start_times, split_sentences
from demo_studio_mcp.tts_engine import synthesize_to_file

SAMPLE_RATE = 48000
SILENCE_THRESHOLD = 300
TRIM_PAD_SEC = 0.05
WORDS_PER_MINUTE = 130


@dataclass
class LineAudio:
    text: str
    path: Path
    duration: float
    words: list[WordTiming]


def narration_units(scene) -> list[str]:
    """The timing units of a scene: its narration_lines, or the sentences of its script."""
    lines = getattr(scene, "narration_lines", None)
    if lines:
        return [line.strip() for line in lines if line.strip()]
    return split_sentences(scene.narration_script or "")


def uses_lines(project: Project, scene) -> bool:
    if scene.narration_source == "imported" or not scene.narration_script:
        return False
    return (
        project.settings.narration_mode == "lines"
        or bool(scene.narration_lines)
        or any(value is not None for value in (scene.lead_sec, scene.gap_sec, scene.tail_sec))
    )


def spacing(project: Project, scene) -> tuple[float, float, float]:
    """lead, gap and tail of a lines-mode scene. Defaults: scene padding before, line_gap_sec, padding after."""
    settings = project.settings
    lead = scene.lead_sec if scene.lead_sec is not None else settings.scene_padding_before_sec
    gap = scene.gap_sec if scene.gap_sec is not None else settings.line_gap_sec
    tail = scene.tail_sec if scene.tail_sec is not None else settings.scene_padding_after_sec
    return lead, gap, tail


def apply_pronunciations(text: str, mapping: dict[str, str]) -> str:
    """Replace whole words (case-sensitive) with how they should be spoken, e.g. {"CES": "C E S"}."""
    if not mapping:
        return text
    words = sorted(mapping, key=len, reverse=True)
    pattern = re.compile(r"(?<!\w)(" + "|".join(re.escape(word) for word in words) + r")(?!\w)")
    return pattern.sub(lambda match: mapping[match.group(0)], text)


def prosody(project: Project, scene) -> dict[str, str]:
    settings = project.settings
    return {
        "rate": scene.voice_rate or settings.voice_rate,
        "pitch": scene.voice_pitch or settings.voice_pitch,
        "volume": scene.voice_volume or settings.voice_volume,
    }


def scene_voice(project: Project, scene, voice: str | None) -> str:
    return scene.voice or voice or project.settings.default_voice


def line_key(provider_name: str, voice: str, style: dict[str, str], spoken: str) -> str:
    raw = f"{provider_name}|{voice}|{style['rate']}|{style['pitch']}|{style['volume']}|{spoken}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def _read_pcm(path: Path) -> array:
    with wave.open(str(path), "rb") as handle:
        frames = handle.readframes(handle.getnframes())
    samples = array("h")
    samples.frombytes(frames)
    return samples


def _write_pcm(path: Path, samples: array) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(samples.tobytes())


def trim_silence(samples: array, threshold: int = SILENCE_THRESHOLD, pad: float = TRIM_PAD_SEC) -> tuple[array, float]:
    """Cut leading and trailing quiet frames (stereo int16). Returns the trimmed samples and the seconds cut at the start."""
    frames = len(samples) // 2
    first = next((index // 2 for index in range(len(samples)) if abs(samples[index]) > threshold), None)
    if first is None:
        return samples, 0.0
    last = next(index // 2 for index in range(len(samples) - 1, -1, -1) if abs(samples[index]) > threshold)
    margin = int(pad * SAMPLE_RATE)
    start = max(0, first - margin)
    end = min(frames, last + 1 + margin)
    return samples[start * 2 : end * 2], start / SAMPLE_RATE


def synthesize_line(project: Project, provider, provider_name: str, text: str, voice: str, style: dict[str, str]) -> LineAudio:
    """Synthesize one line (or reuse the cache): 48 kHz stereo WAV, silence trimmed, word times relative to the trimmed audio."""
    spoken = apply_pronunciations(text, project.settings.pronunciations)
    key = line_key(provider_name, voice, style, spoken)
    folder = Path(project.folder) / "audio" / "lines"
    wav = folder / f"{key}.wav"
    meta = folder / f"{key}.json"
    if wav.is_file() and meta.is_file():
        data = json.loads(meta.read_text(encoding="utf-8"))
        words = [WordTiming(**item) for item in data["words"]]
        return LineAudio(text, wav, float(data["duration"]), align_words_to_script(text, words))
    folder.mkdir(parents=True, exist_ok=True)
    raw = folder / f"{key}.tts.mp3"
    full = folder / f"{key}.full.wav"
    words = synthesize_to_file(provider, spoken, voice, raw, style)
    subprocess.run(
        [require_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(raw),
         "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le", str(full)],
        check=True, capture_output=True, timeout=120,
    )
    trimmed, cut = trim_silence(_read_pcm(full))
    _write_pcm(wav, trimmed)
    duration = len(trimmed) / 2 / SAMPLE_RATE
    shifted = [
        WordTiming(
            text=word.text,
            start_sec=round(min(duration, max(0.0, word.start_sec - cut)), 3),
            end_sec=round(min(duration, max(0.0, word.end_sec - cut)), 3),
            estimated=word.estimated,
        )
        for word in words
    ]
    meta.write_text(
        json.dumps({"text": text, "spoken": spoken, "voice": voice, "duration": duration, "words": [w.model_dump() for w in shifted]}),
        encoding="utf-8",
    )
    raw.unlink(missing_ok=True)
    full.unlink(missing_ok=True)
    return LineAudio(text, wav, duration, align_words_to_script(text, shifted))


def layout_lines(durations: list[float], lead: float, gap: float) -> list[float]:
    starts: list[float] = []
    cursor = lead
    for duration in durations:
        starts.append(round(cursor, 4))
        cursor += duration + gap
    return starts


def prepare_lines(project: Project, scene, provider, voice: str | None, provider_name: str) -> None:
    """Synthesize every line, then write one scene track with each line at its start (starting at scene time 0)."""
    units = narration_units(scene)
    who = scene_voice(project, scene, voice)
    style = prosody(project, scene)
    lines = [synthesize_line(project, provider, provider_name, text, who, style) for text in units]
    lead, gap, _tail = spacing(project, scene)
    starts = layout_lines([line.duration for line in lines], lead, gap)
    digest = hashlib.sha256(
        json.dumps([[line.path.name for line in lines], lead, gap]).encode("utf-8")
    ).hexdigest()[:12]
    relative = f"audio/{scene.scene_id}-lines-{digest}.wav"
    target = Path(project.folder) / relative
    if not target.is_file():
        end = starts[-1] + lines[-1].duration if lines else 0.0
        track = array("h", bytes(int(round(end * SAMPLE_RATE)) * 4 + 8))
        for line, start in zip(lines, starts):
            samples = _read_pcm(line.path)
            offset = int(round(start * SAMPLE_RATE)) * 2
            track[offset : offset + len(samples)] = samples
        _write_pcm(target, track)
    words: list[WordTiming] = []
    for line, start in zip(lines, starts):
        words += [
            WordTiming(text=w.text, start_sec=round(w.start_sec + start, 3), end_sec=round(w.end_sec + start, 3), estimated=w.estimated)
            for w in line.words
        ]
    scene.audio_path = relative
    scene.narration_source = "tts"
    scene.word_timings = words
    scene.line_starts = starts
    scene.line_durations = [round(line.duration, 4) for line in lines]


def estimated_lines(project: Project, scene) -> tuple[list[float], list[float]]:
    """Line clock before synthesis, at 130 words per minute."""
    durations = [max(0.6, len(text.split()) / WORDS_PER_MINUTE * 60) for text in narration_units(scene)]
    lead, gap, _tail = spacing(project, scene)
    return layout_lines(durations, lead, gap), durations


def line_clock(project: Project, scene, duration: float | None = None) -> tuple[list[float], list[float]]:
    """(starts, durations) of each narration line in scene time, from the synthesized lines, word timings, or an estimate."""
    if scene.line_starts and len(scene.line_starts) == len(scene.line_durations):
        return list(scene.line_starts), list(scene.line_durations)
    units = narration_units(scene)
    if not units:
        return [], []
    if uses_lines(project, scene):
        return estimated_lines(project, scene)
    words = scene.word_timings
    if words:
        aligned = align_words_to_script(" ".join(units), words)
        starts, durations, cursor = [], [], 0
        for text in units:
            count = max(1, len(text.split()))
            chunk = aligned[min(cursor, len(aligned) - 1) : max(cursor + count, cursor + 1)]
            cursor += count
            starts.append(chunk[0].start_sec)
            durations.append(max(0.2, chunk[-1].end_sec - chunk[0].start_sec))
        return starts, durations
    total = duration or max(2.0, len((scene.narration_script or "").split()) / WORDS_PER_MINUTE * 60)
    padding = project.settings.scene_padding_before_sec
    starts = [padding + value for value in sentence_start_times(" ".join(units), [], total - padding)]
    ends = starts[1:] + [total]
    return starts, [max(0.2, end - start) for start, end in zip(starts, ends)]


def anchor_time(at: StepAt | None, starts: list[float], durations: list[float], duration: float, default: float | None = None) -> float | None:
    """Seconds into the scene for an anchor; None (or default) when at is missing."""
    if at is None:
        return default
    if at.time_sec is not None:
        value = at.time_sec
    else:
        index = at.sentence or 0
        if 0 <= index < len(starts):
            value = starts[index] + at.frac * durations[index]
        elif starts:
            value = starts[-1] + durations[-1] + 0.5
        else:
            value = index * 2.0
    return round(max(0.0, min(duration, value + at.offset_sec)), 3)


def lines_end(scene) -> float:
    if scene.line_starts and scene.line_durations:
        return scene.line_starts[-1] + scene.line_durations[-1]
    return 0.0
