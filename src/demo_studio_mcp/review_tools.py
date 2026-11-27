"""
Review tools for finished renders: contact sheet and automatic checks.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Both read the MP4 and the timeline.json written next to it by demo_render_project.
"""

from __future__ import annotations

import difflib
import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Annotated, Any

from mcp_types import ToolAnnotations
from pydantic import Field

from demo_studio_mcp.binaries import probe_media
from demo_studio_mcp.ffmpeg_composer import require_ffmpeg, run_ffmpeg
from demo_studio_mcp.project_store import ProjectStore, fmt_err, fmt_ok, fmt_warn

_PROJECT = "Project id returned by demo_create_project or demo_list_projects."
_MP4 = "Rendered MP4. Default: the newest MP4 in the project's out folder."
_READ = ToolAnnotations(read_only_hint=True)
BLACK = re.compile(r"black_start:([\d.]+)\s+black_end:([\d.]+)")
SILENCE_START = re.compile(r"silence_start:\s*([\d.]+)")
SILENCE_END = re.compile(r"silence_end:\s*([\d.]+)")
FRAMES = re.compile(r"^frame=(\d+)", re.MULTILINE)
STREAM_FPS = re.compile(r"Video:.*?, (\d+(?:\.\d+)?) fps")


def latest_render(project_folder: Path, mp4_path: str | None) -> Path:
    if mp4_path:
        path = Path(mp4_path).expanduser()
        if not path.is_file():
            raise RuntimeError(f"file not found: {path}")
        return path
    renders = sorted((project_folder / "out").glob("*.mp4"), key=lambda item: item.stat().st_mtime)
    if not renders:
        raise RuntimeError("the project has no render yet")
    return renders[-1]


def read_timeline(mp4: Path) -> dict[str, Any] | None:
    path = mp4.with_suffix(".timeline.json")
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def sheet_times(timeline: dict[str, Any] | None, duration: float, count: int) -> list[tuple[float, str]]:
    """Frame times and labels: the middle of each scene (and of long scenes' halves), or evenly spaced."""
    if timeline and timeline.get("scenes"):
        picks: list[tuple[float, str]] = []
        for index, scene in enumerate(timeline["scenes"], start=1):
            start, length = float(scene["start_sec"]), float(scene["duration_sec"])
            parts = 2 if length > 14 and len(timeline["scenes"]) * 2 <= count else 1
            for part in range(parts):
                stamp = start + length * (part + 0.5) / parts
                picks.append((stamp, f"{index}. {scene['title']}"))
        return picks[:count]
    step = duration / max(1, count)
    return [(step * (index + 0.5), "") for index in range(count)]


def build_contact_sheet(mp4: Path, picks: list[tuple[float, str]], columns: int, thumb_width: int, target: Path) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    thumbs = []
    with tempfile.TemporaryDirectory(prefix="ds-sheet-") as scratch:
        frames_dir = Path(scratch)
        for index, (stamp, label) in enumerate(picks):
            png = frames_dir / f"f{index:03d}.png"
            cmd = [require_ffmpeg(), "-y", "-ss", f"{stamp:.3f}", "-i", str(mp4), "-frames:v", "1", "-vf", f"scale={thumb_width}:-2", str(png)]
            run_ffmpeg(cmd, frames_dir / "sheet.log", 60)
            if not png.is_file():
                size = thumbs[0][0].size if thumbs else (thumb_width, thumb_width * 9 // 16)
                thumbs.append((Image.new("RGB", size, (60, 0, 0)), stamp, label + " (no picture)"))
                continue
            with Image.open(png) as frame:
                thumbs.append((frame.convert("RGB"), stamp, label))
    if not thumbs:
        raise RuntimeError("no frames to place on the sheet")
    width, height = thumbs[0][0].size
    caption = 30
    rows = (len(thumbs) + columns - 1) // columns
    pad = 8
    sheet = Image.new("RGB", (columns * (width + pad) + pad, rows * (height + caption + pad) + pad), (16, 16, 22))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("arial.ttf", 15)
    except OSError:
        font = ImageFont.load_default()
    for index, (image, stamp, label) in enumerate(thumbs):
        x = pad + (index % columns) * (width + pad)
        y = pad + (index // columns) * (height + caption + pad)
        sheet.paste(image, (x, y))
        minutes, seconds = divmod(stamp, 60)
        text = f"{int(minutes)}:{seconds:04.1f}  {label}"
        draw.text((x + 4, y + height + 6), text[: max(10, width // 8)], fill=(220, 222, 232), font=font)
        image.close()
    sheet.save(target)
    return target


def _spans(text: str, start: re.Pattern, end: re.Pattern, total: float) -> list[tuple[float, float]]:
    spans, open_at = [], None
    for line in text.splitlines():
        found = start.search(line)
        if found:
            open_at = float(found.group(1))
        found = end.search(line)
        if found and open_at is not None:
            spans.append((open_at, float(found.group(1))))
            open_at = None
    if open_at is not None:
        spans.append((open_at, total))
    return spans


def analyse_media(mp4: Path, duration: float) -> tuple[list[tuple[float, float]], list[tuple[float, float]], float | None]:
    """Black picture spans, silent audio spans, and seconds of decodable video, from one ffmpeg pass."""
    cmd = [
        require_ffmpeg(), "-hide_banner", "-nostats", "-progress", "pipe:1", "-i", str(mp4),
        "-vf", "blackdetect=d=0.5:pix_th=0.08", "-af", "silencedetect=noise=-45dB:d=0.5", "-f", "null", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=max(120, duration * 3), check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg analysis failed: {proc.stderr[-600:]}")
    black = [(float(a), float(b)) for a, b in BLACK.findall(proc.stderr)]
    silence = _spans(proc.stderr, SILENCE_START, SILENCE_END, duration)
    frames, fps = FRAMES.findall(proc.stdout or ""), STREAM_FPS.search(proc.stderr)
    video_sec = int(frames[-1]) / float(fps.group(1)) if frames and fps and float(fps.group(1)) > 0 else None
    return black, silence, video_sec


def overlap(a: tuple[float, float], spans: list[tuple[float, float]]) -> float:
    return sum(max(0.0, min(a[1], b[1]) - max(a[0], b[0])) for b in spans)


def check_render(
    mp4: Path, timeline: dict[str, Any] | None, black, silence, duration: float, video_sec: float | None = None
) -> tuple[list[str], list[str]]:
    """Problems (should be fixed) and notes (expected, for information)."""
    problems: list[str] = []
    notes: list[str] = []
    if video_sec is not None and video_sec < duration - 0.5:
        problems.append(f"the picture stops at {video_sec:.1f}s but the file runs {duration:.1f}s (missing or undecodable video frames)")
    if timeline:
        expected = float(timeline.get("duration_sec") or 0)
        if expected and abs(expected - duration) > 0.3:
            problems.append(f"duration is {duration:.2f}s but the timeline expects {expected:.2f}s")
    for start, end in black:
        if end >= duration - 1.6 or start <= 0.3:
            notes.append(f"dark picture {start:.1f}-{end:.1f}s at the start or end (fade)")
        else:
            problems.append(f"black picture {start:.1f}-{end:.1f}s ({end - start:.1f}s)")
    if timeline:
        for scene in timeline.get("scenes", []):
            for line in scene.get("lines", []):
                window = (float(line["start_sec"]), float(line["end_sec"]))
                length = window[1] - window[0]
                if length <= 0.2:
                    continue
                quiet = overlap(window, silence)
                if quiet > 0.6 * length:
                    problems.append(f"{scene['scene_id']} line {line['index']} is silent {window[0]:.1f}-{window[1]:.1f}s: {line['text'][:60]!r}")
        for scene in timeline.get("scenes", []):
            if not scene.get("lines") and scene["type"] not in ("video_clip", "web_recording", "multi_clip"):
                notes.append(f"{scene['scene_id']} ({scene['type']}) has no narration")
    long_quiet = [span for span in silence if span[1] - span[0] > 4.0]
    for start, end in long_quiet:
        notes.append(f"{end - start:.1f}s without sound at {start:.1f}-{end:.1f}s")
    return problems, notes


def plain_words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9 ]+", "", text.lower()).split()


def transcript_check(mp4: Path, timeline: dict[str, Any], model_size: str) -> tuple[list[str], list[str]]:
    """Transcribe with faster-whisper and compare each narration line with what was heard."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return [], ["transcript check skipped: pip install 'demo-studio-mcp[verify]' (faster-whisper) to enable it"]
    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    segments, _info = model.transcribe(str(mp4), word_timestamps=True, vad_filter=False)
    words = [(word.start, word.end, word.word) for segment in segments for word in (segment.words or [])]
    problems, notes = [], []
    for scene in timeline.get("scenes", []):
        for line in scene.get("lines", []):
            heard = " ".join(word for start, end, word in words if start >= line["start_sec"] - 0.3 and end <= line["end_sec"] + 0.3)
            expected = plain_words(line["text"])
            if not expected:
                continue
            ratio = difflib.SequenceMatcher(None, expected, plain_words(heard)).ratio()
            if ratio < 0.6:
                problems.append(f"{scene['scene_id']} line {line['index']}: heard {heard.strip()[:70]!r} for {line['text'][:70]!r} ({ratio:.0%} match)")
    notes.append(f"transcript compared with faster-whisper {model_size}: {len(words)} words heard")
    return problems, notes


def register_review_tools(mcp, store: ProjectStore) -> None:
    """Register the contact sheet and render verification tools."""

    # ============================================================
    # CATEGORY 11: Review (2 tools)
    # ============================================================

    @mcp.tool(annotations=_READ, structured_output=False)
    def demo_contact_sheet(
        project_id: Annotated[str, Field(description=_PROJECT)],
        mp4_path: Annotated[str | None, Field(description=_MP4)] = None,
        frames: Annotated[int, Field(description="Thumbnails on the sheet, 1 to 60. With a timeline: one per scene (two for long scenes).")] = 24,
        columns: Annotated[int, Field(description="Thumbnails per row, 1 to 10.")] = 4,
        thumb_width: Annotated[int, Field(description="Thumbnail width in pixels, 160 to 960.")] = 480,
    ) -> str:
        """
        Make one PNG with thumbnails of a rendered video, labelled with time and scene title, to review the whole video at a glance.

        Example:
            demo_contact_sheet(project_id="acme-3f9a1c")
        """
        if not 1 <= frames <= 60 or not 1 <= columns <= 10 or not 160 <= thumb_width <= 960:
            return fmt_err("frames must be 1-60, columns 1-10, thumb_width 160-960", "pick values in those ranges")
        try:
            project = store.load(project_id)
            mp4 = latest_render(Path(project.folder), mp4_path)
            duration = probe_media(mp4).get("duration") or 0
            picks = sheet_times(read_timeline(mp4), duration, frames)
            target = mp4.with_name(mp4.stem + "-sheet.png")
            build_contact_sheet(mp4, picks, columns, thumb_width, target)
        except Exception as exc:
            return fmt_err(str(exc), "render the project first, or pass mp4_path")
        return fmt_ok("Contact sheet written", [f"png: {target}", f"frames: {len(picks)}", f"video: {mp4.name}"], {"png": str(target), "frames": len(picks)})

    @mcp.tool(annotations=_READ, structured_output=False)
    def demo_verify_render(
        project_id: Annotated[str, Field(description=_PROJECT)],
        mp4_path: Annotated[str | None, Field(description=_MP4)] = None,
        transcribe: Annotated[bool, Field(description="Also transcribe with faster-whisper (if installed) and compare every narration line with what is heard.")] = False,
        whisper_model: Annotated[str, Field(description="faster-whisper model size: tiny, base, small, medium.")] = "base",
    ) -> str:
        """
        Check a finished render automatically: total length against the timeline, black frames, and narration lines that came out silent.

        With transcribe=true (needs faster-whisper) each line is also compared with the transcript,
        catching mispronounced or cut-off sentences.

        Example:
            demo_verify_render(project_id="acme-3f9a1c", transcribe=true)
        """
        try:
            project = store.load(project_id)
            mp4 = latest_render(Path(project.folder), mp4_path)
            info = probe_media(mp4)
            duration = float(info.get("duration") or 0)
            timeline = read_timeline(mp4)
            black, silence, video_sec = analyse_media(mp4, duration)
            problems, notes = check_render(mp4, timeline, black, silence, duration, video_sec)
            if transcribe and timeline:
                more, extra = transcript_check(mp4, timeline, whisper_model)
                problems += more
                notes += extra
        except Exception as exc:
            return fmt_err(str(exc), "render the project first, or pass mp4_path")
        if timeline is None:
            notes.append("no timeline.json next to the video: only picture and sound were checked")
        lines = [f"video: {mp4.name}", f"duration: {duration:.2f}s", f"size: {info.get('width')}x{info.get('height')}"]
        lines += [f"problem: {item}" for item in problems] or ["problem: none"]
        lines += [f"note: {item}" for item in notes]
        payload = {"mp4": str(mp4), "duration_sec": duration, "problems": problems, "notes": notes}
        if problems:
            return fmt_warn(f"{len(problems)} problem(s) found", lines, payload)
        return fmt_ok("Render looks right", lines, payload)

    from demo_studio_mcp import review_tools as _self

    _self.demo_contact_sheet = demo_contact_sheet
    _self.demo_verify_render = demo_verify_render
