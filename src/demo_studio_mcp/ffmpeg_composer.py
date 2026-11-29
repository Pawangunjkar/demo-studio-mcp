"""
FFmpeg command builders for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Commands are lists. Long filter graphs are written to a file and passed
with -filter_complex_script. Caption filters use a bare filename so a
Windows drive letter is never escaped inside the graph.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from demo_studio_mcp.binaries import ffmpeg_timeout, resolve_ffmpeg

VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv"}


def require_ffmpeg() -> str:
    ffmpeg = resolve_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("ffmpeg was not found. Install it or set DEMO_STUDIO_FFMPEG.")
    return ffmpeg


_SCRIPT_SUPPORT: dict[str, bool] = {}


def supports_filter_script(ffmpeg: str) -> bool:
    if ffmpeg not in _SCRIPT_SUPPORT:
        try:
            completed = subprocess.run(
                [ffmpeg, "-hide_banner", "-h", "long"],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            _SCRIPT_SUPPORT[ffmpeg] = False
        else:
            text = (completed.stdout or "") + (completed.stderr or "")
            _SCRIPT_SUPPORT[ffmpeg] = "filter_complex_script" in text
    return _SCRIPT_SUPPORT[ffmpeg]


def adapt_filter_script(cmd: list[str], cwd: Path | None = None) -> list[str]:
    """imageio-ffmpeg's Windows build has no -filter_complex_script. Pass the graph as one argument."""
    if "-filter_complex_script" not in cmd or supports_filter_script(cmd[0]):
        return cmd
    index = cmd.index("-filter_complex_script")
    script = Path(cmd[index + 1])
    if cwd and not script.is_absolute():
        script = Path(cwd) / script
    graph = script.read_text(encoding="utf-8")
    return cmd[:index] + ["-filter_complex", graph] + cmd[index + 2 :]


def run_ffmpeg(cmd: list[str], log_path: Path, timeout: float, cwd: Path | None = None) -> None:
    cmd = adapt_filter_script(cmd, cwd)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("ab") as log:
        shown = " ".join(part if len(part) < 180 else part[:80] + "..." for part in cmd)
        log.write(("\n$ " + shown + "\n").encode("utf-8", errors="replace"))
        completed = subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=log,
            timeout=timeout,
            cwd=str(cwd) if cwd else None,
            check=False,
        )
    if completed.returncode != 0:
        tail = log_path.read_text(encoding="utf-8", errors="replace")[-1500:]
        raise RuntimeError(f"ffmpeg exited {completed.returncode}: {tail}")


def atempo_chain(speed: float) -> str:
    if speed <= 0:
        raise ValueError("speed must be positive")
    parts: list[str] = []
    remaining = speed
    while remaining > 2.0 + 1e-6:
        parts.append("atempo=2.0")
        remaining /= 2.0
    while remaining < 0.5 - 1e-6:
        parts.append("atempo=0.5")
        remaining /= 0.5
    parts.append(f"atempo={remaining:.5f}")
    return ",".join(parts)


def _even(value: float) -> int:
    return max(2, int(value) // 2 * 2)


def zoom_crop_box(
    region: dict, width: int, height: int, source_size: tuple[int, int] | None
) -> tuple[str, str, str, str]:
    """Grow the region to the output aspect ratio around its centre and keep it inside the frame.

    Returns crop w, h, x, y. Without a known source size the clamp is left to ffmpeg expressions.
    """
    ratio = width / height
    w, h = float(region["w"]), float(region["h"])
    if w / h < ratio:
        w = h * ratio
    else:
        h = w / ratio
    cx = float(region["x"]) + float(region["w"]) / 2
    cy = float(region["y"]) + float(region["h"]) / 2
    if source_size:
        src_w, src_h = source_size
        if w > src_w:
            w, h = src_w, src_w / ratio
        if h > src_h:
            w, h = src_h * ratio, src_h
        w, h = _even(w), _even(h)
        x = min(max(0, cx - w / 2), src_w - w)
        y = min(max(0, cy - h / 2), src_h - h)
        return str(w), str(h), str(int(x)), str(int(y))
    w, h = _even(w), _even(h)
    x, y = int(max(0, cx - w / 2)), int(max(0, cy - h / 2))
    return f"'min({w},iw)'", f"'min({h},ih)'", f"'min({x},iw-ow)'", f"'min({y},ih-oh)'"


def build_video_clip_filter(
    width: int,
    height: int,
    fps: int,
    speed: float,
    start_sec: float,
    end_sec: float | None,
    mute: bool,
    zoom_regions: list[dict],
    min_duration: float | None = None,
    source_size: tuple[int, int] | None = None,
) -> str:
    """Trim, zoom, retime, and fit a clip to the output frame.

    Zoom regions are timed in seconds of the trimmed clip before the speed change. Each region becomes its
    own segment (split, trim, crop, scale) and the segments are concatenated, because crop and scale cannot
    be switched on and off with enable= and the frame size must stay constant.
    """
    fit = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    )
    tail = f"setpts=PTS/{speed},fps={fps},format=yuv420p"
    if min_duration and min_duration > 0:
        tail += f",tpad=stop_mode=clone:stop_duration={min_duration:.3f}"
    head = f"[0:v]trim=start={start_sec}:end={end_sec if end_sec is not None else 86400},setpts=PTS-STARTPTS"
    regions = sorted(zoom_regions, key=lambda region: float(region["start_sec"]))
    if not regions:
        video = f"{head},{fit},{tail}[vout]"
    else:
        clip_len = (end_sec - start_sec) if end_sec is not None else None
        segments: list[tuple[float, float | None, dict | None]] = []
        cursor = 0.0
        for region in regions:
            start, end = float(region["start_sec"]), float(region["end_sec"])
            if clip_len is not None:
                start, end = min(start, clip_len), min(end, clip_len)
            if end - start < 1e-3 or start < cursor - 1e-6:
                continue
            if start - cursor > 1e-3:
                segments.append((cursor, start, None))
            segments.append((start, end, region))
            cursor = end
        if clip_len is None or clip_len - cursor > 1e-3:
            segments.append((cursor, None, None))
        if len(segments) == 1 and segments[0][2] is None:
            video = f"{head},{fit},{tail}[vout]"
        else:
            labels = "".join(f"[z{index}]" for index in range(len(segments)))
            lines = [f"{head},split={len(segments)}{labels}"]
            for index, (start, end, region) in enumerate(segments):
                chain = f"[z{index}]trim=start={start:.3f}"
                if end is not None:
                    chain += f":end={end:.3f}"
                chain += ",setpts=PTS-STARTPTS"
                if region is not None:
                    w, h, x, y = zoom_crop_box(region, width, height, source_size)
                    chain += f",crop={w}:{h}:{x}:{y}"
                lines.append(f"{chain},{fit}[p{index}]")
            inputs = "".join(f"[p{index}]" for index in range(len(segments)))
            lines.append(f"{inputs}concat=n={len(segments)}:v=1:a=0,{tail}[vout]")
            video = ";\n".join(lines)
    if mute:
        return video
    audio = f"[0:a]aresample=48000,aformat=channel_layouts=stereo,{atempo_chain(speed)}[aout]"
    return video + ";\n" + audio


def build_clip_audio_mix(duration: float, delay_ms: int, with_narration: bool, volume: float = 1.0, fade_out_sec: float = 0.0) -> str:
    """Keep a clip's own audio for the whole scene and, when narrated, duck it under the voice."""
    fmt = "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo"
    orig = f"[0:a]{fmt}"
    if abs(volume - 1.0) > 1e-6:
        orig += f",volume={volume:.3f}"
    if fade_out_sec > 0:
        orig += f",afade=t=out:st={max(0.0, duration - fade_out_sec):.3f}:d={fade_out_sec:.3f}"
    orig += f",apad=whole_dur={duration:.3f}"
    if not with_narration:
        return f"{orig}[aout]"
    return (
        f"{orig}[orig];\n"
        f"[1:a]{fmt},adelay={delay_ms}|{delay_ms},apad=whole_dur={duration:.3f},asplit=2[voice][key];\n"
        f"[orig][key]sidechaincompress=threshold=0.02:ratio=8:attack=20:release=400[ducked];\n"
        f"[ducked][voice]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]"
    )


def build_normalize_script(width: int, height: int, fps: int, has_audio: bool) -> str:
    video = (
        f"[0:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps={fps},format=yuv420p[vout]"
    )
    if has_audio:
        audio = "[0:a]aformat=sample_rates=48000:channel_layouts=stereo,aresample=48000[aout]"
    else:
        audio = "[1:a]aformat=sample_rates=48000:channel_layouts=stereo[aout]"
    return video + ";\n" + audio


def boundary_gaps(durations: list[float], transition: str | list[str], transition_sec: float | list[float]) -> list[float]:
    """Overlap at each scene boundary: one value per boundary, or the same value everywhere ("none" overlaps 0)."""
    if isinstance(transition_sec, list):
        return list(transition_sec)
    if transition == "none":
        return [0.0] * max(0, len(durations) - 1)
    return [transition_sec] * max(0, len(durations) - 1)


def build_xfade_script(durations: list[float], transition: str | list[str], transition_sec: float | list[float]) -> tuple[str, list[float]]:
    """xfade/acrossfade chain; transition and transition_sec are one value for every boundary or one per boundary."""
    if len(durations) < 2:
        raise ValueError("xfade needs at least two scenes")
    kinds = list(transition) if isinstance(transition, list) else [transition] * (len(durations) - 1)
    gaps = boundary_gaps(durations, transition, transition_sec)
    offsets: list[float] = []
    cursor = 0.0
    for duration, gap in zip(durations[:-1], gaps):
        cursor += duration
        offsets.append(cursor - gap)
        cursor -= gap
    parts = []
    prev_v = "[0:v]"
    prev_a = "[0:a]"
    for index, (offset, kind, gap) in enumerate(zip(offsets, kinds, gaps), start=1):
        out_v = "[vout]" if index == len(offsets) else f"[v{index}]"
        out_a = "[aout]" if index == len(offsets) else f"[a{index}]"
        parts.append(f"{prev_v}[{index}:v]xfade=transition={kind}:duration={gap:g}:offset={offset:.3f}{out_v}")
        parts.append(f"{prev_a}[{index}:a]acrossfade=d={gap:g}:c1=tri:c2=tri{out_a}")
        prev_v = out_v
        prev_a = out_a
    return ";\n".join(parts), offsets


def build_duck_script(
    video_duration: float,
    start_sec: float = 0.0,
    volume: float = 0.15,
    fade_in_sec: float = 0.0,
    fade_out_sec: float = 0.0,
) -> str:
    """Music under the narration, pushed down while someone speaks; loudness is normalised once, on the final mix.

    The music can start late (after an opening clip with its own sound) and fade in and out.
    """
    start = max(0.0, min(start_sec, video_duration - 1.0))
    length = video_duration - start
    shape = ""
    if fade_in_sec > 0:
        shape += f",afade=t=in:st=0:d={min(fade_in_sec, length / 2):.3f}"
    if fade_out_sec > 0:
        fade = min(fade_out_sec, length / 2)
        shape += f",afade=t=out:st={max(0.0, length - fade - 0.5):.3f}:d={fade:.3f}"
    if start > 0:
        shape += f",adelay=delays={round(start * 1000)}:all=1"
    return (
        f"[0:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,asplit=2[narr][key];\n"
        f"[1:a]aloop=loop=-1:size=2147483647,atrim=0:{length:.3f},volume={volume:g}{shape},"
        f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[bg];\n"
        f"[bg][key]sidechaincompress=threshold=0.02:ratio=8:attack=20:release=400[ducked];\n"
        f"[narr][ducked]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,{_LOUDNORM}[aout]"
    )


# ffmpeg 9 loudnorm emits NaN on digital silence and the AAC encoder then aborts.
_LOUDNORM = (
    "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
    "dcshift=shift=0.00001,loudnorm=I=-16:TP=-1.5:LRA=11"
)


def build_loudnorm_script() -> str:
    return f"[0:a]{_LOUDNORM}[aout]"


def build_logo_script(
    width: int, height: int, position: str, size: float, opacity: float, margin: float, hidden: list[tuple[float, float]]
) -> str:
    """Overlay input 1 (a still logo) on input 0 in a corner, except during the hidden (start, end) spans."""
    logo_h = max(8, _even(height * size))
    gap = round(min(width, height) * margin)
    x = str(gap) if position.endswith("left") else f"W-w-{gap}"
    y = str(gap) if position.startswith("top") else f"H-h-{gap}"
    enable = ""
    if hidden:
        spans = "+".join(f"between(t,{start:.3f},{end:.3f})" for start, end in hidden)
        enable = f":enable='not({spans})'"
    return (
        f"[1:v]format=rgba,scale=-2:{logo_h},colorchannelmixer=aa={opacity:.2f}[logo];"
        f"[0:v][logo]overlay=x={x}:y={y}{enable},format=yuv420p[vout]"
    )


def caption_style(style: str, height: int) -> str:
    del style, height
    return "ass=captions.ass"


def build_caption_command(
    ffmpeg: str,
    video: Path,
    caption_source: Path,
    workdir: Path,
    style: str,
    height: int,
    output: Path,
) -> tuple[list[str], str]:
    """Copy the caption beside the output and refer to it by bare name."""
    workdir.mkdir(parents=True, exist_ok=True)
    name = "captions.ass"
    target = workdir / name
    if caption_source.resolve() != target.resolve():
        shutil.copyfile(caption_source, target)
    graph = f"[0:v]{caption_style(style, height)}[vout]"
    script = workdir / "caption_filter.txt"
    script.write_text(graph, encoding="utf-8")
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        video.name if video.parent.resolve() == workdir.resolve() else str(video),
        "-filter_complex_script",
        script.name,
        "-map",
        "[vout]",
        "-map",
        "0:a?",
        "-c:v",
        "libx264",
        "-crf",
        "18",
        "-preset",
        "medium",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        output.name if output.parent.resolve() == workdir.resolve() else str(output),
    ]
    return cmd, graph


def build_concat_command(ffmpeg: str, list_file: Path, output: Path) -> list[str]:
    return [
        ffmpeg,
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(list_file),
        "-c:v",
        "libx264",
        "-crf",
        "18",
        "-preset",
        "medium",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(output),
    ]


def write_concat_list(paths: list[Path], destination: Path) -> Path:
    lines = []
    for path in paths:
        text = path.resolve().as_posix().replace("'", "'\\''")
        lines.append(f"file '{text}'")
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return destination


def output_duration(durations: list[float], transition: str | list[str], transition_sec: float | list[float]) -> float:
    if not durations:
        return 0
    return sum(durations) - sum(boundary_gaps(durations, transition, transition_sec))


def scene_start_times(durations: list[float], transition: str | list[str], transition_sec: float | list[float]) -> list[float]:
    starts = [0.0]
    for duration, gap in zip(durations[:-1], boundary_gaps(durations, transition, transition_sec)):
        starts.append(starts[-1] + duration - gap)
    return starts


def encode_timeout(duration: float) -> float:
    return ffmpeg_timeout(duration)
