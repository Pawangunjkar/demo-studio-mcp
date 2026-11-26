"""
Subtitles for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Builds cues from word timings, and reads and writes SRT, VTT, and ASS karaoke.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from demo_studio_mcp.models import WordTiming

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


def align_words_to_script(script: str, words: list[WordTiming]) -> list[WordTiming]:
    """Give each script token, including its punctuation, a TTS word time.

    Matching ignores case and punctuation. Extra TTS words are skipped.
    A script token with no match gets a time between its neighbors.
    """
    tokens = re.findall(r"\S+", (script or "").strip())
    if not tokens:
        return []
    if not words:
        return [
            WordTiming(text=token, start_sec=index * 0.3, end_sec=(index + 1) * 0.3, estimated=True)
            for index, token in enumerate(tokens)
        ]
    assigned: list[tuple[float, float] | None] = [None] * len(tokens)
    cursor = 0
    for index, token in enumerate(tokens):
        bare = _bare(token)
        if not bare:
            continue
        while cursor < len(words):
            heard = _bare(words[cursor].text)
            if heard == bare:
                assigned[index] = (words[cursor].start_sec, words[cursor].end_sec)
                cursor += 1
                break
            upcoming = False
            for later in tokens[index : index + 6]:
                if _bare(later) == heard and _bare(later):
                    upcoming = True
                    break
            if upcoming:
                break
            cursor += 1
    _fill_gaps(assigned, words)
    return [
        WordTiming(text=token, start_sec=assigned[index][0], end_sec=assigned[index][1], estimated=words[0].estimated)
        for index, token in enumerate(tokens)
        if assigned[index] is not None
    ]


def sentence_start_times(text: str, words: list[WordTiming], duration: float) -> list[float]:
    """When the first word of each narration sentence starts."""
    sentences = split_sentences(text)
    if not sentences:
        return []
    if words:
        aligned = words
        if any(token.endswith((".", "!", "?")) for token in re.findall(r"\S+", text or "")):
            aligned = align_words_to_script(text, words)
        cursor = 0
        times: list[float] = []
        for sentence in sentences:
            times.append(aligned[min(cursor, len(aligned) - 1)].start_sec)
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


def cues_from_words(words: list[WordTiming], max_seconds: float = 6.0) -> list[Cue]:
    """At most 42 characters per line, 2 lines, and max_seconds.

    A cue always ends at sentence punctuation, so it never holds the end of
    one sentence and the start of the next. When a sentence needs several
    cues, words move back from the previous cue so the last one is never a
    one- or two-word flash.
    """
    cues: list[Cue] = []
    for sentence in _sentence_groups(words):
        for chunk in _balanced_chunks(sentence, max_seconds):
            start = chunk[0].start_sec
            end = min(chunk[-1].end_sec, start + max_seconds)
            cues.append(Cue(start, max(end, start + 0.3), _wrap_words(chunk)))
    return cues


_ORPHAN_MAX_WORDS = 2
_ORPHAN_MAX_SECONDS = 1.2


def _sentence_groups(words: list[WordTiming]) -> list[list[WordTiming]]:
    groups: list[list[WordTiming]] = []
    current: list[WordTiming] = []
    for word in words:
        current.append(word)
        if word.text.rstrip().endswith((".", "!", "?")):
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    return groups


def _greedy_chunks(words: list[WordTiming], max_seconds: float) -> list[list[WordTiming]]:
    chunks: list[list[WordTiming]] = []
    bucket: list[WordTiming] = []
    for word in words:
        if bucket and (word.end_sec - bucket[0].start_sec > max_seconds or not _fits(bucket + [word])):
            chunks.append(bucket)
            bucket = []
        bucket.append(word)
    if bucket:
        chunks.append(bucket)
    return chunks


def _is_orphan(chunk: list[WordTiming]) -> bool:
    return len(chunk) <= _ORPHAN_MAX_WORDS or chunk[-1].end_sec - chunk[0].start_sec < _ORPHAN_MAX_SECONDS


def _balanced_chunks(words: list[WordTiming], max_seconds: float) -> list[list[WordTiming]]:
    chunks = _greedy_chunks(words, max_seconds)
    while len(chunks) > 1 and _is_orphan(chunks[-1]):
        previous, last = chunks[-2], chunks[-1]
        if len(previous) <= 1:
            break
        kept, moved = previous[:-1], [previous[-1], *last]
        if _is_orphan(kept) or not _fits(moved) or moved[-1].end_sec - moved[0].start_sec > max_seconds:
            break
        chunks[-2], chunks[-1] = kept, moved
    return chunks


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
    """ASS karaoke. \\k durations are centiseconds. PlayRes matches the video."""
    cues = cues_from_words(words, max_seconds=3.5)
    events = []
    for cue in cues:
        cue_words = [word for word in words if word.start_sec >= cue.start_sec - 0.001 and word.end_sec <= cue.end_sec + 0.05]
        if not cue_words:
            continue
        pieces = []
        for word in cue_words:
            centi = max(1, int(round((word.end_sec - word.start_sec) * 100)))
            pieces.append(f"{{\\k{centi}}}{word.text}")
        events.append(f"Dialogue: 0,{_ass_ts(cue.start_sec)},{_ass_ts(cue.end_sec)},Default,,0,0,0,,{' '.join(pieces)}")
    return _ass_document(width, height, "word_highlight", events)


def write_lower_third_ass(cues: list[Cue], width: int, height: int) -> str:
    """Small lower-third captions. Font size and margins are real output pixels."""
    events = [
        f"Dialogue: 0,{_ass_ts(cue.start_sec)},{_ass_ts(cue.end_sec)},Default,,0,0,0,,{cue.text.replace(chr(10), chr(92) + 'N')}"
        for cue in cues
    ]
    return _ass_document(width, height, "lower_third", events)


def shift_cues(cues: list[Cue], offset: float) -> list[Cue]:
    return [Cue(cue.start_sec + offset, cue.end_sec + offset, cue.text) for cue in cues]


def _bare(text: str) -> str:
    return re.sub(r"[^\w']+", "", text or "").casefold()


def _fill_gaps(assigned: list[tuple[float, float] | None], words: list[WordTiming]) -> None:
    known = [index for index, item in enumerate(assigned) if item is not None]
    if not known:
        start = words[0].start_sec
        span = max(0.2, words[-1].end_sec - start)
        step = span / max(1, len(assigned))
        for index in range(len(assigned)):
            assigned[index] = (start + index * step, start + (index + 1) * step)
        return
    for index, item in enumerate(assigned):
        if item is not None:
            continue
        previous = max((slot for slot in known if slot < index), default=None)
        following = min((slot for slot in known if slot > index), default=None)
        if previous is not None and following is not None:
            left = assigned[previous][1]
            right = assigned[following][0]
            slots = following - previous
            begin = left + (right - left) * (index - previous - 1) / slots
            end = left + (right - left) * (index - previous) / slots
            assigned[index] = (begin, max(end, begin + 0.05))
        elif previous is not None:
            duration = max(0.05, assigned[previous][1] - assigned[previous][0])
            begin = assigned[previous][1] + duration * (index - previous - 1)
            assigned[index] = (begin, begin + duration)
        else:
            assert following is not None
            duration = max(0.05, assigned[following][1] - assigned[following][0])
            end = assigned[following][0] - duration * (following - index - 1)
            assigned[index] = (end - duration, end)


def _ass_document(width: int, height: int, style: str, events: list[str]) -> str:
    font_size = max(16, round(height * 0.032))
    margin_v = max(12, round(height * 0.04))
    if style == "word_highlight":
        look = f"Style: Default,Inter,{font_size},&H00FFFFFF,&H0000FFFF,&H00000000,&H73000000,0,0,0,0,100,100,0,0,1,1,0,2,40,40,{margin_v},1"
    else:
        look = f"Style: Default,Inter,{font_size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H73000000,0,0,0,0,100,100,0,0,3,1,0,2,40,40,{margin_v},1"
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
            look,
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )
    body = "\n".join(events)
    return header + ("\n" + body + "\n" if body else "\n")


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
