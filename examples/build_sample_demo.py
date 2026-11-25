#!/usr/bin/env python3
"""Build the Order Service Walkthrough sample and check the MP4."""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from demo_studio_mcp import server  # noqa: E402
from demo_studio_mcp.binaries import resolve_ffmpeg  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "dashboard.png"

FLOW = {
    "layout": "left_to_right",
    "nodes": [
        {"id": "client", "label": "Web Client", "icon": "browser", "group": "frontend", "subtitle": "React"},
        {"id": "api", "label": "API Gateway", "icon": "gateway", "group": "edge"},
        {"id": "svc", "label": "Order Service", "icon": "server", "group": "backend"},
        {"id": "db", "label": "PostgreSQL", "icon": "database", "group": "data"},
    ],
    "groups": [
        {"id": "frontend", "label": "Frontend", "color": "#22D3EE"},
        {"id": "backend", "label": "Backend", "color": "#6366F1"},
    ],
    "edges": [
        {"id": "e1", "from": "client", "to": "api", "label": "HTTPS", "packets": 2},
        {"id": "e2", "from": "api", "to": "svc", "label": "gRPC", "packets": 2},
        {"id": "e3", "from": "svc", "to": "db", "label": "SQL", "packets": 1},
    ],
    "steps": [
        {"at": {"sentence": 0}, "activate": ["client"], "camera": "client", "caption": "Place order"},
        {"at": {"sentence": 1}, "activate": ["api"], "reveal_edges": ["e1"], "send_packets": ["e1"], "camera": "api", "caption": "Gateway"},
        {
            "at": {"sentence": 2},
            "activate": ["svc", "db"],
            "reveal_edges": ["e2", "e3"],
            "send_packets": ["e2", "e3"],
            "camera": "svc",
            "caption": "Stored",
        },
    ],
}


def _json_block(text: str) -> dict:
    start = text.find("```json")
    if start < 0:
        raise SystemExit(text)
    body = text[start + len("```json") : text.find("```", start + 3)]
    return json.loads(body)


def _must(text: str) -> str:
    if text.startswith("❌"):
        raise SystemExit(text)
    return text


def _ensure_fixture() -> None:
    if FIXTURE.is_file():
        return
    from PIL import Image, ImageDraw

    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (1440, 900), "#0B1020")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((40, 160, 460, 360), radius=16, fill="#312E81")
    draw.text((64, 220), "New orders", fill="#F8FAFC")
    image.save(FIXTURE, "PNG")


def _probe(path: Path) -> str:
    ffmpeg = resolve_ffmpeg()
    if not ffmpeg:
        raise SystemExit("ffmpeg is not available")
    proc = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path)], capture_output=True, text=True)
    return proc.stderr


def _poll(job_id: str) -> dict:
    deadline = time.time() + 900
    last = ""
    while time.time() < deadline:
        last = server.demo_get_render_status(job_id=job_id)
        payload = _json_block(last)
        print(payload.get("state"), payload.get("stage"), payload.get("percent"), flush=True)
        if payload.get("state") in ("succeeded", "failed", "cancelled"):
            if payload.get("state") != "succeeded":
                raise SystemExit(last)
            return payload
        time.sleep(2)
    raise SystemExit(last or "render timed out")


def _export_frames(project_id: str, mp4: Path) -> None:
    from PIL import Image

    from demo_studio_mcp.ffmpeg_composer import scene_start_times
    from demo_studio_mcp.subtitles import sentence_start_times

    project = server._store.load(project_id)
    durations = [scene.duration_sec or 0 for scene in project.scenes]
    gap = project.settings.transition.duration_sec
    starts = scene_start_times(durations, "fade", gap)
    flow = project.scenes[1]
    sentence_times = sentence_start_times(flow.narration_script or "", flow.word_timings, flow.duration_sec or 0)
    flow_at = starts[1] + (sentence_times[1] if len(sentence_times) > 1 else 1.2) + 0.9
    flow_at = min(flow_at, starts[1] + max(0.4, durations[1] - 0.4))
    picks = {
        "title.png": starts[0] + 0.8,
        "flow_overview.png": starts[1] + gap + 0.15,
        "flow.png": flow_at,
        "screenshot.png": starts[2] + min(1.4, durations[2] * 0.45),
        "outro.png": starts[3] + 0.6,
    }
    folder = ROOT / "examples" / "qa_frames"
    folder.mkdir(parents=True, exist_ok=True)
    ffmpeg = resolve_ffmpeg()
    for name, timestamp in picks.items():
        raw = folder / f"_{name}"
        subprocess.run(
            [ffmpeg, "-y", "-ss", f"{timestamp:.3f}", "-i", str(mp4), "-frames:v", "1", str(raw)],
            check=True,
            capture_output=True,
        )
        image = Image.open(raw).convert("RGB")
        height = round(960 * image.height / image.width)
        image.resize((960, height), Image.Resampling.LANCZOS).save(folder / name, "PNG")
        raw.unlink()
        print(folder / name, flush=True)


def main() -> None:
    _ensure_fixture()
    created = _must(
        server.demo_create_project(
            name="Order Service Walkthrough",
            theme="saas-dark",
            aspect_ratio="16:9",
            resolution="1920x1080",
            fps=30,
        )
    )
    project_id = _json_block(created)["project_id"]
    print(created, flush=True)
    _must(
        server.demo_add_title_scene(
            project_id=project_id,
            title="Order Service Walkthrough",
            subtitle="How a checkout request flows",
            narration_script="Welcome to the order service. This is how a checkout request moves through the system.",
            style="intro",
        )
    )
    _must(
        server.demo_add_flow_diagram_scene(
            project_id=project_id,
            title="Checkout",
            flow_spec=json.dumps(FLOW),
            narration_script="A user clicks Place Order. The gateway forwards the request. The order service stores the row.",
        )
    )
    _must(
        server.demo_add_screenshot_scene(
            project_id=project_id,
            image_path=str(FIXTURE),
            narration_script="The dashboard shows new orders as they arrive. Operators watch this panel during checkout.",
            highlights=json.dumps([{"x": 40, "y": 160, "w": 420, "h": 200, "label": "Orders"}]),
            callouts=json.dumps([{"x": 250, "y": 260, "text": "New orders land here"}]),
            window_frame="browser",
        )
    )
    _must(
        server.demo_add_title_scene(
            project_id=project_id,
            title="Thanks for watching",
            narration_script="Thanks for watching.",
            style="outro",
        )
    )
    queued = _must(
        asyncio.run(
            server.demo_render_project(
                project_id=project_id,
                async_mode=True,
                burn_subtitles=False,
                transition_type="fade",
            )
        )
    )
    first = _poll(_json_block(queued)["job_id"])
    mp4 = Path(first["output_mp4"])
    srt = Path(first["output_srt"])
    info = _probe(mp4)
    print(info, flush=True)
    if "1920x1080" not in info or "30 fps" not in info:
        raise SystemExit(f"unexpected geometry\n{info}")
    if info.count("Video: h264") != 1 or info.count("Audio: aac") != 1:
        raise SystemExit(f"unexpected streams\n{info}")
    duration = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", info)
    if not duration:
        raise SystemExit(info)
    seconds = int(duration.group(1)) * 3600 + int(duration.group(2)) * 60 + float(duration.group(3))
    print(f"duration_sec={seconds:.1f}", flush=True)
    _export_frames(project_id, mp4)
    if not srt.is_file() or srt.stat().st_size < 16:
        raise SystemExit(f"missing srt {srt}")
    again = _must(
        asyncio.run(
            server.demo_render_project(
                project_id=project_id,
                async_mode=True,
                burn_subtitles=False,
                transition_type="fade",
                overwrite=True,
            )
        )
    )
    second = _poll(_json_block(again)["job_id"])
    print("second", second.get("scenes_cached"), second.get("scenes_rendered"), flush=True)
    if second.get("scenes_cached") != 4 or second.get("scenes_rendered") != 0:
        raise SystemExit(f"expected a full cache hit, got {second}")
    print(mp4)


if __name__ == "__main__":
    main()
