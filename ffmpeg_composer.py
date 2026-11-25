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

from binaries import ffmpeg_timeout, resolve_ffmpeg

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


def build_video_clip_filter(
    width: int,
    height: int,
    fps: int,
    speed: float,
    start_sec: float,
    end_sec: float | None,
    mute: bool,
    zoom_regions: list[dict],
) -> str:
    filters = [f"trim=start={start_sec}:end={end_sec if end_sec is not None else 86400}", "setpts=PTS-STARTPTS"]
    for region in zoom_regions:
        filters.append(
            "crop={w}:{h}:{x}:{y}:enable='between(t,{start},{end})',scale={width}:{height}:enable='between(t,{start},{end})'".format(
                w=int(region["w"]),
                h=int(region["h"]),
                x=int(region["x"]),
                y=int(region["y"]),
                start=region["start_sec"],
                end=region["end_sec"],
                width=width,
                height=height,
            )
        )
    filters.append(f"setpts=PTS/{speed}")
    filters.append(
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps={fps},format=yuv420p"
    )
    video = "[0:v]" + ",".join(filters) + "[vout]"
    if mute:
        return video
    audio = f"[0:a]aresample=48000,aformat=channel_layouts=stereo,{atempo_chain(speed)}[aout]"
    return video + ";\n" + audio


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


def build_xfade_script(durations: list[float], transition: str, transition_sec: float) -> tuple[str, list[float]]:
    if len(durations) < 2:
        raise ValueError("xfade needs at least two scenes")
    offsets: list[float] = []
    cursor = 0.0
    for duration in durations[:-1]:
        cursor += duration
        offsets.append(cursor - transition_sec)
        cursor -= transition_sec
    parts = []
    prev_v = "[0:v]"
    prev_a = "[0:a]"
    for index, offset in enumerate(offsets, start=1):
        out_v = "[vout]" if index == len(offsets) else f"[v{index}]"
        out_a = "[aout]" if index == len(offsets) else f"[a{index}]"
        parts.append(
            f"{prev_v}[{index}:v]xfade=transition={transition}:duration={transition_sec}:offset={offset:.3f}{out_v}"
        )
        parts.append(f"{prev_a}[{index}:a]acrossfade=d={transition_sec}:c1=tri:c2=tri{out_a}")
        prev_v = out_v
        prev_a = out_a
    return ";\n".join(parts), offsets


def build_duck_script(video_duration: float) -> str:
    return (
        f"[0:a]{_LOUDNORM}[narr];\n"
        f"[1:a]aloop=loop=-1:size=2147483647,atrim=0:{video_duration:.3f},volume=0.15,"
        f"aformat=sample_rates=48000:channel_layouts=stereo[bg];\n"
        f"[bg][narr]sidechaincompress=threshold=0.02:ratio=8:attack=20:release=400[ducked];\n"
        f"[narr][ducked]amix=inputs=2:duration=first:dropout_transition=0[aout]"
    )


# ffmpeg 9 loudnorm emits NaN on digital silence and the AAC encoder then aborts.
_LOUDNORM = (
    "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
    "dcshift=shift=0.00001,loudnorm=I=-16:TP=-1.5:LRA=11"
)


def build_loudnorm_script() -> str:
    return f"[0:a]{_LOUDNORM}[aout]"


def caption_style(style: str, height: int) -> str:
    font = max(18, round(42 * height / 1080))
    if style == "word_highlight":
        return "ass=captions.ass"
    return (
        f"subtitles=captions.srt:force_style='FontName=Arial,FontSize={font},"
        "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BackColour=&H80000000,"
        "BorderStyle=3,Outline=2,Shadow=0,Alignment=2,MarginV=60'"
    )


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
    name = "captions.ass" if style == "word_highlight" else "captions.srt"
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


def output_duration(durations: list[float], transition: str, transition_sec: float) -> float:
    if not durations:
        return 0
    if transition == "none" or len(durations) == 1:
        return sum(durations)
    return sum(durations) - transition_sec * (len(durations) - 1)


def scene_start_times(durations: list[float], transition: str, transition_sec: float) -> list[float]:
    starts = [0.0]
    if transition == "none":
        for duration in durations[:-1]:
            starts.append(starts[-1] + duration)
        return starts
    for duration in durations[:-1]:
        starts.append(starts[-1] + duration - transition_sec)
    return starts


def encode_timeout(duration: float) -> float:
    return ffmpeg_timeout(duration)
