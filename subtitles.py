"""
Subtitles for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Builds cues from word timings, and reads and writes SRT, VTT, and ASS karaoke.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from models import WordTiming

_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_SRT_TIME = re.compile(
    r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)"
)


@dataclass
class Cue:
    start_sec: float
    end_sec: float
    text: str


def split_sentences(text: str) -> list[str]:
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    parts = [part.strip() for part in _SENTENCE.split(cleaned) if part.strip()]
    return parts or [cleaned]


def sentence_start_times(text: str, words: list[WordTiming], duration: float) -> list[float]:
    """When the first word of each narration sentence starts."""
    sentences = split_sentences(text)
    if not sentences:
        return []
    if words:
        cursor = 0
        times: list[float] = []
        for sentence in sentences:
            times.append(words[min(cursor, len(words) - 1)].start_sec)
            cursor += max(1, len(sentence.split()))
        return times
    total = sum(max(1, len(sentence)) for sentence in sentences)
    times = []
    cursor = 0.0
    for sentence in sentences:
        times.append(cursor)
        cursor += duration * max(1, len(sentence)) / total
    return times


def step_time(at_sentence: int | None, at_time: float | None, sentence_times: list[float], duration: float) -> float:
    if at_time is not None:
        return max(0.0, at_time)
    if at_sentence is None:
        return 0.0
    if 0 <= at_sentence < len(sentence_times):
        return sentence_times[at_sentence]
    if sentence_times:
        return min(duration, sentence_times[-1] + 1.5)
    return min(duration, at_sentence * 2.0)


def cues_from_words(words: list[WordTiming]) -> list[Cue]:
    """At most 42 characters per line, 2 lines, and 6 seconds."""
    cues: list[Cue] = []
    bucket: list[WordTiming] = []

    def flush() -> None:
        if not bucket:
            return
        start = bucket[0].start_sec
        end = min(bucket[-1].end_sec, start + 6.0)
        cues.append(Cue(start, max(end, start + 0.3), _wrap_words(bucket)))
        bucket.clear()

    for word in words:
        if bucket and word.end_sec - bucket[0].start_sec > 6.0:
            flush()
        trial = bucket + [word]
        if bucket and not _fits(trial):
            flush()
        bucket.append(word)
        if word.text.endswith((".", "!", "?")) and sum(len(item.text) for item in bucket) >= 18:
            flush()
    flush()
    return cues


def cues_from_transcript(text: str) -> list[Cue]:
    stripped = text.lstrip("\ufeff").strip()
    if stripped.startswith("WEBVTT"):
        return parse_vtt(stripped)
    return parse_srt(stripped)


def parse_srt(text: str) -> list[Cue]:
    return _parse_blocks(text)


def parse_vtt(text: str) -> list[Cue]:
    lines = []
    for line in text.splitlines():
        if line.strip().upper().startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            continue
        if "-->" in line:
            start, _, rest = line.partition("-->")
            tokens = [token for token in rest.strip().split() if ":" in token and token[0].isdigit()]
            end = tokens[0] if tokens else rest.strip().split(" ", 1)[0]
            lines.append(f"{start.strip()} --> {end.strip()}")
            continue
        lines.append(line)
    return _parse_blocks("\n".join(lines))


def write_srt(cues: list[Cue]) -> str:
    blocks = []
    for index, cue in enumerate(cues, start=1):
        blocks.append(f"{index}\n{_ts(cue.start_sec, True)} --> {_ts(cue.end_sec, True)}\n{cue.text}\n")
    return "\n".join(blocks).strip() + ("\n" if cues else "")


def write_vtt(cues: list[Cue]) -> str:
    blocks = ["WEBVTT\n"]
    for cue in cues:
        blocks.append(f"{_ts(cue.start_sec, False)} --> {_ts(cue.end_sec, False)}\n{cue.text}\n")
    return "\n".join(blocks).strip() + "\n"


def write_ass(words: list[WordTiming], width: int, height: int) -> str:
    """ASS karaoke. \\k durations are centiseconds."""
    font_size = max(18, round(42 * height / 1080))
    header = "\n".join(
        [
            "[Script Info]",
            "ScriptType: v4.00+",
            f"PlayResX: {width}",
            f"PlayResY: {height}",
            "WrapStyle: 0",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
            "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
            "MarginR, MarginV, Encoding",
            f"Style: Default,Arial,{font_size},&H00FFFFFF,&H0000FFFF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2,0,2,40,40,60,1",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )
    events = []
    for cue_words in _groups_for_ass(words):
        if not cue_words:
            continue
        pieces = []
        for word in cue_words:
            centi = max(1, int(round((word.end_sec - word.start_sec) * 100)))
            pieces.append(f"{{\\k{centi}}}{word.text}")
        text = " ".join(pieces)
        events.append(
            "Dialogue: 0,"
            f"{_ass_ts(cue_words[0].start_sec)},{_ass_ts(cue_words[-1].end_sec)},Default,,0,0,0,,{text}"
        )
    body = "\n".join(events)
    return header + ("\n" + body + "\n" if body else "\n")


def shift_cues(cues: list[Cue], offset: float) -> list[Cue]:
    return [Cue(cue.start_sec + offset, cue.end_sec + offset, cue.text) for cue in cues]


def _fits(words: list[WordTiming]) -> bool:
    lines = _lines(words)
    return len(lines) <= 2 and all(len(line) <= 42 for line in lines)


def _wrap_words(words: list[WordTiming]) -> str:
    lines = _lines(words)
    return "\n".join(lines[:2])


def _lines(words: list[WordTiming]) -> list[str]:
    tokens = [word.text.strip() for word in words if word.text.strip()]
    lines: list[str] = []
    current = ""
    for token in tokens:
        trial = token if not current else f"{current} {token}"
        if len(trial) <= 42:
            current = trial
            continue
        if current:
            lines.append(current)
        current = token[:42]
    if current:
        lines.append(current)
    return lines


def _groups_for_ass(words: list[WordTiming]) -> list[list[WordTiming]]:
    groups: list[list[WordTiming]] = []
    bucket: list[WordTiming] = []
    for word in words:
        if bucket and (word.end_sec - bucket[0].start_sec > 6 or not _fits(bucket + [word])):
            groups.append(bucket)
            bucket = []
        bucket.append(word)
    if bucket:
        groups.append(bucket)
    return groups


def _parse_blocks(text: str) -> list[Cue]:
    cues: list[Cue] = []
    blocks = re.split(r"\n\s*\n", text.strip())
    for block in blocks:
        lines = [line.strip("\ufeff") for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        time_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if time_index is None:
            continue
        match = _SRT_TIME.search(lines[time_index])
        if not match:
            continue
        start = _decode(match.group(1), match.group(2), match.group(3), match.group(4))
        end = _decode(match.group(5), match.group(6), match.group(7), match.group(8))
        body = "\n".join(lines[time_index + 1 :])
        if body:
            cues.append(Cue(start, end, body))
    return cues


def _decode(hours: str, minutes: str, seconds: str, millis: str) -> float:
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(millis[:3].ljust(3, "0")) / 1000


def _ts(seconds: float, comma: bool) -> str:
    millis = max(0, int(round(seconds * 1000)))
    hours, millis = divmod(millis, 3_600_000)
    minutes, millis = divmod(millis, 60_000)
    secs, millis = divmod(millis, 1000)
    sep = "," if comma else "."
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{sep}{millis:03d}"


def _ass_ts(seconds: float) -> str:
    millis = max(0, int(round(seconds * 100)))
    hours, millis = divmod(millis, 360_000)
    minutes, millis = divmod(millis, 6_000)
    secs, centi = divmod(millis, 100)
    return f"{hours:d}:{minutes:02d}:{secs:02d}.{centi:02d}"
