"""
Preview and render tools for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Synchronous renders report progress through the MCP context. Async renders
return a job id immediately. Unchanged scenes are reused from the render cache.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Annotated

from mcp.server.mcpserver import Context
from mcp_types import ToolAnnotations
from pydantic import BaseModel, Field

from demo_studio_mcp.binaries import probe_duration, probe_media
from demo_studio_mcp.ffmpeg_composer import (
    boundary_gaps,
    build_caption_command,
    build_clip_audio_mix,
    build_duck_script,
    build_logo_script,
    build_loudnorm_script,
    build_video_clip_filter,
    build_xfade_script,
    output_duration,
    require_ffmpeg,
    run_ffmpeg,
    scene_start_times,
    write_concat_list,
)
from demo_studio_mcp.flow_renderer import (
    CaptureCancelled,
    background_video,
    capture_html_png,
    capture_html_to_mp4,
    render_flow_html,
    render_slide_html,
    render_summary_html,
    render_title_html,
)
from demo_studio_mcp.models import (
    PAGE_TYPES,
    FlowScene,
    Project,
    RenderJob,
    ScreenshotScene,
    StepAt,
    SummaryScene,
    TitleScene,
    VideoClipScene,
    WebRecordingScene,
    WordTiming,
    transition_name,
)
from demo_studio_mcp.pptx_exporter import export_presentation
from demo_studio_mcp.project_store import ProjectStore, cache_clip_path, content_hash, data_root, fmt_err, fmt_ok, inside
from demo_studio_mcp.screenshot_animator import render_screenshot_html
from demo_studio_mcp.slides import scene_underlay
from demo_studio_mcp.subtitles import (
    Cue,
    align_words_to_script,
    cues_from_transcript,
    cues_from_words,
    shift_cues,
    write_ass,
    write_lower_third_ass,
    write_srt,
    write_vtt,
)
from demo_studio_mcp.music import BUILTIN_BEDS, BUILTIN_PREFIX, builtin_bed, builtin_name
from demo_studio_mcp.render_jobs import project_render_lock
from demo_studio_mcp.narration import (
    anchor_time,
    apply_pronunciations,
    line_clock,
    lines_end,
    narration_units,
    prepare_lines,
    prosody,
    scene_voice,
    spacing,
    uses_lines,
)
from demo_studio_mcp.tts_engine import DEFAULT_PROSODY, get_provider, scene_duration, shift_timings, synthesize_to_file

_PROJECT = "Project id returned by demo_create_project or demo_list_projects."
_TRANSITION = (
    "Transition between scenes for this render (scenes with transition_in keep theirs): fade, fadeblack, fadewhite, "
    "dissolve, zoomin, hblur, pixelize, radial, distance, wipeleft/right/up/down, slideleft/right/up/down, "
    "smoothleft/right/up/down, circleopen/close, vertopen/close, horzopen/close, diagtl/tr/bl/br, squeezeh/v, none; "
    "aliases cut, zoom, blur, push, iris."
)
_READ = ToolAnnotations(read_only_hint=True)
_PREVIEW = ToolAnnotations(idempotent_hint=True)


class RenderCancelled(CaptureCancelled):
    """The caller asked the job to stop."""


def register_render_tools(mcp, store: ProjectStore, jobs) -> None:
    """Register preview, render, status, and cancel."""

    # ============================================================
    # CATEGORY 7: Preview & Render (4 tools)
    # ============================================================

    @mcp.tool(annotations=_PREVIEW, structured_output=False)
    def demo_preview_frame(
        project_id: Annotated[str, Field(description=_PROJECT)],
        scene_id: Annotated[str, Field(description="Scene to preview.")],
        timestamp_sec: Annotated[float, Field(description="Time inside the scene, in seconds.")] = 0,
        burn_subtitles: Annotated[bool, Field(description="Hide the diagram step caption, matching a burned-subtitle render.")] = False,
        synthesize_narration: Annotated[
            bool,
            Field(description="Synthesize the narration with the project voice first so timing matches the render. False uses a 130 wpm estimate."),
        ] = True,
    ) -> str:
        """
        Render one PNG frame of any scene, exactly as the render will draw it.

        Title, summary, flow, and screenshot scenes are drawn in Chromium.
        Video clip and web recording scenes run the same ffmpeg filter as the
        render (trim, zoom regions, speed) and grab one frame.

        synthesize_narration=true (default) synthesizes the narration once with
        the project voice, so diagram step timing and the scene length match the
        final video. The audio is cached and reused by demo_render_project.
        burn_subtitles hides the step-caption pill, matching a burned-subtitle render.

        Example:
            demo_preview_frame(project_id="acme-api-3f9a1c", scene_id="scn_abcd1234", timestamp_sec=0.5)
        """
        notes: list[str] = []
        try:
            project = store.load(project_id)
            scene = _find(project, scene_id)
            if synthesize_narration:
                note, changed = _preview_narration(project, scene)
                if note:
                    notes.append(note)
                if changed:
                    store.save(project)
            duration = plan_duration(project, scene)
            folder = store.folder_of(project) / "scenes" / scene.scene_id
            png = folder / f"preview-{int(timestamp_sec * 1000):06d}.png"
            width, height = project.settings.resolution
            if isinstance(scene, (VideoClipScene, WebRecordingScene)):
                _preview_footage(project, scene, duration, timestamp_sec, png)
            elif scene.type == "multi_clip":
                _preview_still(scene_underlay(project, scene, duration, folder), timestamp_sec, duration, png)
            elif scene.type in PAGE_TYPES:
                underlay = scene_underlay(project, scene, duration, folder)
                html = render_slide_html(project, scene, duration, folder, transparent=underlay is not None, has_video=underlay is not None)
                issues = capture_html_png(html, png, width, height, timestamp_sec, background_video=underlay) or []
                notes += [f"layout: {issue}" for issue in issues]
            else:
                video_bg = background_video(project, scene)
                html = _html_for(project, scene, duration, folder, show_step_captions=not burn_subtitles, transparent=video_bg is not None)
                capture_html_png(html, png, width, height, timestamp_sec, background_video=video_bg)
        except Exception as exc:
            return fmt_err(str(exc), "check the scene id, the source media, and that Chromium and ffmpeg are installed")
        lines = [f"png: {png}", f"width: {width}", f"height: {height}", f"scene_duration_sec: {duration:.2f}"]
        lines += [f"note: {note}" for note in notes]
        return fmt_ok(
            "Preview frame written",
            lines,
            {"png": str(png), "width": width, "height": height, "scene_duration_sec": round(duration, 3), "notes": notes},
        )

    @mcp.tool(structured_output=False)
    async def demo_render_project(
        project_id: Annotated[str, Field(description=_PROJECT)],
        voice: Annotated[str | None, Field(description="Voice name. Defaults to the project voice.")] = None,
        tts_provider: Annotated[str | None, Field(description="edge, openai, or elevenlabs.")] = None,
        bg_music_path: Annotated[str | None, Field(description=(
            'Optional music file (copied into the project), or "builtin:ambient" for a generated soft pad. '
            "Music is ducked under the narration and loudness-normalised with it."
        ))] = None,
        music_volume: Annotated[float, Field(description="Music level before ducking, 0.02 to 0.6.", ge=0.02, le=0.6)] = 0.15,
        music_start_sec: Annotated[float | None, Field(description=(
            "When the music enters. Omit for auto: just before the end of an opening video clip that plays its own sound, else at 0."
        ), ge=0)] = None,
        burn_subtitles: Annotated[bool, Field(description="Burn captions into the picture. Default false. The SRT file is always written.")] = False,
        caption_style: Annotated[str | None, Field(description="lower_third or word_highlight.")] = None,
        transition_type: Annotated[str | None, Field(description=_TRANSITION)] = None,
        async_mode: Annotated[bool, Field(description="Return a job id immediately when true.")] = True,
        overwrite: Annotated[bool, Field(description="Allow replacing an output that already exists.")] = False,
        write_vtt: Annotated[bool, Field(description="Also write a WebVTT sidecar.")] = False,
        draft: Annotated[bool, Field(description="Fast check render: half resolution at 15 fps, saved as ...-draft.mp4. The project settings and full-quality cache are untouched.")] = False,
        ctx: Context | None = None,
    ) -> str:
        """
        Render the storyboard to an MP4 and an SRT sidecar.

        Subtitles are not burned in by default; the narration is heard and the
        diagram text is shown. Set burn_subtitles=true only when the video must
        be watched muted. async_mode=true returns a job id. Poll
        demo_get_render_status. async_mode=false renders in this call and
        reports progress to the client.

        Example:
            demo_render_project(project_id="acme-api-3f9a1c", async_mode=true)
        """
        try:
            project = store.load(project_id)
        except Exception as exc:
            return fmt_err(str(exc), "call demo_list_projects to see valid ids")
        if caption_style and caption_style not in ("lower_third", "word_highlight"):
            return fmt_err("caption_style must be lower_third or word_highlight", "pick one of those styles")
        if transition_type:
            try:
                transition_type = transition_name(transition_type)
            except ValueError as exc:
                return fmt_err(str(exc), "pick a listed transition")
        music = None
        if bg_music_path:
            try:
                if builtin_name(bg_music_path):
                    music = bg_music_path.strip().lower()
                else:
                    music = store.copy_asset(bg_music_path, project)
                    store.save(project)
            except Exception as exc:
                avail = ", ".join(BUILTIN_PREFIX + b for b in BUILTIN_BEDS)
                return fmt_err(str(exc), f"check bg_music_path (a music file or {avail})")
        options = dict(
            voice=voice,
            tts_provider=(tts_provider or "edge"),
            burn_subtitles=burn_subtitles,
            caption_style=caption_style or "lower_third",
            transition_type=transition_type,
            bg_music_path=music,
            music_volume=music_volume,
            music_start_sec=music_start_sec,
            write_vtt=write_vtt,
            overwrite=overwrite,
            draft=draft,
        )
        if async_mode:
            busy = jobs.active_renders()
            waiting_behind = busy if len(busy) >= jobs.workers else []
            job = jobs.create(project, **options)
            lines = [f"job_id: {job.job_id}", "poll demo_get_render_status until state is succeeded or failed"]
            if waiting_behind:
                lines.append(f"waiting for a render slot behind: {'; '.join(waiting_behind)}")
            return fmt_ok("Render queued", lines, {"job_id": job.job_id, "state": job.state, "waiting_behind": waiting_behind})
        if not await asyncio.to_thread(jobs.acquire_sync_slot, project.project_id):
            busy = jobs.active_renders()
            detail = f" (running: {'; '.join(busy)})" if busy else ""
            return fmt_err(
                f"all {jobs.workers} render slot(s) are busy{detail}",
                "use async_mode=true to queue this render, or raise DEMO_STUDIO_RENDER_WORKERS",
            )
        loop = asyncio.get_running_loop()

        def progress(stage: str, percent: float, scene_id: str | None) -> None:
            if ctx is None:
                return
            future = asyncio.run_coroutine_threadsafe(ctx.report_progress(percent, 100, stage), loop)
            try:
                future.result(timeout=5)
            except Exception:
                pass

        try:
            result = await asyncio.to_thread(
                render_storyboard,
                project,
                store,
                _job_from_options(project.project_id, options),
                progress,
                lambda: False,
            )
        except Exception as exc:
            hint = "read the scene ffmpeg log under the project scenes folder"
            work = getattr(exc, "work", None)
            if work is not None:
                hint = f"the work folder was kept at {work}"
            return fmt_err(str(exc), hint)
        finally:
            jobs.release_sync_slot(project.project_id)
        return fmt_ok(
            "Render finished",
            [f"mp4: {result['mp4']}", f"srt: {result['srt']}", f"timeline: {result.get('timeline')}", f"cached: {result['cached']}", f"rendered: {result['rendered']}"],
            result,
        )

    @mcp.tool(annotations=_READ, structured_output=False)
    def demo_get_render_status(
        job_id: Annotated[str, Field(description="Job id returned by demo_render_project.")],
    ) -> str:
        """
        Read a render job. States are queued, running, succeeded, failed, and cancelled.
        A queued job in stage waiting_for_slot is waiting for another render to finish;
        queue_position is its place in line (1 = next).

        Example:
            demo_get_render_status(job_id="...")
        """
        job = jobs.get(job_id)
        if job is None:
            return fmt_err(f"job not found: {job_id}", "use the job_id returned by demo_render_project")
        payload = job.model_dump(mode="json")
        mark = "✅" if job.state == "succeeded" else ("❌" if job.state == "failed" else "⚠️")
        lines = [f"state: {job.state}", f"stage: {job.stage}"]
        if job.state == "queued" and job.stage == "waiting_for_slot":
            busy = jobs.active_renders()
            payload["waiting_behind"] = busy
            lines.append(f"queue_position: {job.queue_position or '-'}")
            lines.append(f"waiting_behind: {'; '.join(busy) if busy else '-'}")
        lines += [
            f"percent: {job.percent}",
            f"cached: {job.scenes_cached}",
            f"rendered: {job.scenes_rendered}",
            f"mp4: {job.output_mp4 or '-'}",
            f"srt: {job.output_srt or '-'}",
            f"timeline: {job.output_timeline or '-'}",
            f"error: {job.error or '-'}",
            f"log: {job.log_path or '-'}",
        ]
        text = fmt_ok(f"Job {job_id}", lines, payload)
        return text if mark == "✅" else mark + text[1:]

    @mcp.tool(structured_output=False)
    def demo_cancel_render(
        job_id: Annotated[str, Field(description="Job id to cancel.")],
    ) -> str:
        """
        Ask a running render to stop. The worker checks between scenes and every 10 frames.

        Example:
            demo_cancel_render(job_id="...")
        """
        job = jobs.request_cancel(job_id)
        if job is None:
            return fmt_err(f"job not found: {job_id}", "check the job id")
        return fmt_ok("Cancel requested", [f"job_id: {job_id}", f"state: {job.state}"])

    @mcp.tool(structured_output=False)
    def demo_export_presentation(
        project_id: Annotated[str, Field(description=_PROJECT)],
        flow_mode: Annotated[str, Field(description="overview (1 full diagram slide) or step_by_step (overview + per-step slides).")] = "overview",
        include_agenda: Annotated[bool, Field(description="Insert an agenda summary slide after the intro card.")] = True,
        include_notes: Annotated[bool, Field(description="Write each scene's narration_script into PowerPoint speaker notes.")] = True,
        render_visuals: Annotated[bool, Field(description="Render high-res flow and screenshot PNGs via Chromium when available.")] = True,
        output_path: Annotated[str | None, Field(description="Optional .pptx path inside the project folder or DEMO_STUDIO_HOME.")] = None,
    ) -> str:
        """
        Export the project storyboard as a themed 16:9 PowerPoint (.pptx) presentation.

        Turns title, summary, flow diagram, screenshot, and recording/video scenes
        into slides with optional speaker notes and an auto-generated agenda slide.
        """
        if flow_mode not in ("overview", "step_by_step"):
            return fmt_err("flow_mode must be overview or step_by_step", "pick one of those two modes")
        try:
            project = store.load(project_id)
            slug = project.project_id.split("-")[0] or "demo"
            if output_path:
                dest = Path(output_path).expanduser().resolve()
                if not (inside(dest, store.folder_of(project)) or inside(dest, data_root())):
                    return fmt_err("output_path must stay inside the project folder or DEMO_STUDIO_HOME", "omit output_path to write into out/")
            else:
                dest = Path(project.folder) / "out" / f"{slug}-presentation.pptx"
            result = export_presentation(
                project,
                dest,
                flow_mode=flow_mode,  # type: ignore[arg-type]
                include_agenda=include_agenda,
                include_notes=include_notes,
                render_visuals=render_visuals,
            )
        except Exception as exc:
            return fmt_err(str(exc), "check project_id and ensure the project has at least one scene")
        return fmt_ok(
            "Presentation exported",
            [f"pptx: {result['pptx']}", f"slides: {result['slide_count']}", f"media: {result['media_count']}"],
            result,
        )

    from demo_studio_mcp import render_tools as _self
    _self.demo_preview_frame = demo_preview_frame
    _self.demo_render_project = demo_render_project
    _self.demo_get_render_status = demo_get_render_status
    _self.demo_cancel_render = demo_cancel_render
    _self.demo_export_presentation = demo_export_presentation


def _job_from_options(project_id: str, options: dict) -> RenderJob:
    return RenderJob(job_id="sync", project_id=project_id, **options)


def scene_workers() -> int:
    """Scenes rendered at once inside one job. DEMO_STUDIO_SCENE_WORKERS overrides the CPU-based default."""
    raw = os.environ.get("DEMO_STUDIO_SCENE_WORKERS", "").strip()
    if raw:
        try:
            return max(1, min(8, int(raw)))
        except ValueError:
            pass
    return max(1, min(3, (os.cpu_count() or 2) // 4))


DRAFT_FPS = 15
DRAFT_LONG_SIDE = 960
NARRATION_FIELDS = ("narration_source", "audio_path", "word_timings", "line_starts", "line_durations")


def draft_project(project: Project) -> Project:
    """A copy at half resolution (long side 960) and 15 fps, for a quick check render."""
    width, height = project.settings.resolution
    scale = DRAFT_LONG_SIDE / max(width, height)
    size = (max(2, round(width * scale / 2) * 2), max(2, round(height * scale / 2) * 2))
    settings = project.settings.model_copy(update={"resolution": size, "fps": DRAFT_FPS})
    return project.model_copy(update={"settings": settings, "scenes": [scene.model_copy(deep=True) for scene in project.scenes]}, deep=False)


class DraftStore:
    """Saves of a draft render keep the synthesized narration but never the draft resolution, clips, or durations."""

    def __init__(self, store: ProjectStore, real: Project):
        self.store = store
        self.real = real

    def save(self, draft: Project) -> None:
        by_id = {scene.scene_id: scene for scene in draft.scenes}
        for scene in self.real.scenes:
            source = by_id.get(scene.scene_id)
            if source is not None:
                for name in NARRATION_FIELDS:
                    setattr(scene, name, getattr(source, name))
        self.store.save(self.real)

    def __getattr__(self, name):
        return getattr(self.store, name)


def render_storyboard(project: Project, store: ProjectStore, job: RenderJob, progress, cancel) -> dict:
    if not project.scenes:
        raise RuntimeError("the project has no scenes")
    with project_render_lock(Path(project.folder), lambda: _check(cancel), lambda: progress("waiting_for_slot", 0, None)):
        return _render_storyboard(project, store, job, progress, cancel)


def _render_storyboard(project: Project, store: ProjectStore, job: RenderJob, progress, cancel) -> dict:
    if job.draft:
        store = DraftStore(store, project)
        project = draft_project(project)
    lock = threading.Lock()
    high = [0.0]

    def report(stage: str, percent: float, scene_id: str | None) -> None:
        with lock:
            high[0] = max(high[0], percent)
            progress(stage, round(high[0], 1), scene_id)

    report("validating", 2, None)
    _check(cancel)
    voice = job.voice or project.settings.default_voice
    provider_name = job.tts_provider or "edge"
    from demo_studio_mcp.server import _credentials

    provider = get_provider(provider_name, _credentials)
    total = len(project.scenes)
    for index, scene in enumerate(project.scenes):
        _check(cancel)
        report("tts", 5 + 20 * index / total, scene.scene_id)
        _prepare_audio(project, scene, provider, voice, provider_name)
        scene.duration_sec = plan_duration(project, scene)
    report("rendering_scenes", 25, None)
    cached = 0
    pending = []
    for scene in project.scenes:
        _check(cancel)
        digest = content_hash(project, scene, voice, provider_name, show_step_captions=not job.burn_subtitles)
        scene.content_hash = digest
        dest = cache_clip_path(project, scene.scene_id, digest)
        if dest.is_file() and dest.stat().st_size > 0:
            scene.clip_path = dest.relative_to(project.folder).as_posix()
            scene.status = "rendered"
            cached += 1
            continue
        pending.append((scene, dest))
    done = {scene.scene_id: 0.0 for scene, _ in pending}

    def scene_progress(scene_id: str, fraction: float) -> None:
        with lock:
            done[scene_id] = max(done[scene_id], min(1.0, fraction))
            finished = cached + sum(done.values())
        report("rendering_scenes", 25 + 55 * finished / total, scene_id)

    abort = threading.Event()

    def stop() -> bool:
        return abort.is_set() or bool(cancel and cancel())

    rendered = 0
    errors: list[BaseException] = []
    if pending:
        report("rendering_scenes", 25 + 55 * cached / total, None)
        with ThreadPoolExecutor(max_workers=min(scene_workers(), len(pending))) as pool:
            futures = {
                pool.submit(
                    _render_scene,
                    project,
                    scene,
                    dest,
                    voice,
                    stop,
                    (lambda index, count, sid=scene.scene_id: scene_progress(sid, index / max(1, count))),
                    not job.burn_subtitles,
                ): (scene, dest)
                for scene, dest in pending
            }
            for future in as_completed(futures):
                scene, dest = futures[future]
                try:
                    future.result()
                except BaseException as exc:
                    abort.set()
                    errors.append(exc)
                    scene.status = "error"
                    scene.error = str(exc)[:500]
                    continue
                scene_progress(scene.scene_id, 1.0)
                scene.clip_path = dest.relative_to(project.folder).as_posix()
                scene.status = "rendered"
                scene.error = None
                rendered += 1
                store.save(project)
    store.save(project)
    if errors:
        _check(cancel)
        real = [exc for exc in errors if not isinstance(exc, CaptureCancelled)]
        raise (real or errors)[0]
    clips = [Path(project.folder) / scene.clip_path for scene in project.scenes]
    report("composing", 82, None)
    _check(cancel)
    result = _compose(project, job, clips, voice)
    report("captions", 95, None)
    store.save(project)
    report("done", 100, None)
    result["cached"] = cached
    result["rendered"] = rendered
    return result


def _audio_seconds(project: Project, scene) -> float:
    path = Path(project.folder) / scene.audio_path if scene.audio_path else None
    if path and path.is_file():
        try:
            return probe_duration(path)
        except Exception:
            return 0.0
    if scene.narration_script and scene.narration_source != "imported":
        return max(1, len(scene.narration_script.split())) / 130 * 60
    return 0.0


def _clip_info(project: Project, scene: VideoClipScene) -> dict:
    try:
        return probe_media(Path(project.folder) / scene.video_path)
    except Exception:
        return {}


def clip_source_seconds(project: Project, scene: VideoClipScene) -> float | None:
    """Length of the trimmed clip before the speed change, or None when it cannot be read."""
    total = _clip_info(project, scene).get("duration")
    end = scene.end_sec if scene.end_sec is not None else total
    if end is None:
        return None
    if total is not None:
        end = min(end, total)
    return max(0.0, end - scene.start_sec)


def clip_speed(project: Project, scene: VideoClipScene, audio: float | None = None) -> float:
    """speed_mode=fit stretches or squeezes the clip (0.25x to 4x) so it lasts as long as its narration."""
    if scene.speed_mode != "fit":
        return scene.speed
    audio = _audio_seconds(project, scene) if audio is None else audio
    raw = clip_source_seconds(project, scene)
    if not raw or audio <= 0:
        return scene.speed
    target = _narration_target(project, scene, audio)
    return round(min(4.0, max(0.25, raw / target)), 4)


def plan_duration(project: Project, scene) -> float:
    base = _planned_without_footage(project, scene)
    if not getattr(scene, "requested_duration_sec", None):
        from demo_studio_mcp.slides_generic import reveal_minimum

        base = max(base, reveal_minimum(scene))
    if isinstance(scene, VideoClipScene):
        raw = clip_source_seconds(project, scene)
        if raw:
            return max(base, raw / clip_speed(project, scene))
    if isinstance(scene, WebRecordingScene) and scene.recording_path:
        try:
            footage = probe_media(Path(project.folder) / scene.recording_path).get("duration") or 0
        except Exception:
            footage = 0
        return max(base, footage)
    return base


def _narration_target(project: Project, scene, audio: float) -> float:
    """How long the narration needs: lines mode ends tail_sec after the last line; otherwise padding + audio + padding."""
    if uses_lines(project, scene):
        _lead, _gap, tail = spacing(project, scene)
        end = lines_end(scene)
        if not end:
            starts, durations = line_clock(project, scene)
            end = starts[-1] + durations[-1] if starts else 0.0
        return max(project.settings.min_scene_duration_sec, round(end + tail, 3))
    return scene_duration(project.settings, audio, 0)


def _planned_without_footage(project: Project, scene) -> float:
    settings = project.settings
    audio = _audio_seconds(project, scene)
    last = _last_step(project, scene, audio)
    requested = getattr(scene, "requested_duration_sec", None) or 0
    if not requested and not scene.narration_script and getattr(scene, "segments", None):
        requested = sum(segment.end_sec - segment.start_sec for segment in scene.segments)
    if uses_lines(project, scene):
        return max(_narration_target(project, scene, audio), last, requested)
    if scene.narration_source == "imported" and scene.transcript_path and not scene.audio_path:
        cues = _read_cues(project, scene)
        if cues:
            return max(settings.min_scene_duration_sec, cues[-1].end_sec + settings.scene_padding_after_sec)
    if scene.narration_script or scene.audio_path:
        return max(scene_duration(settings, audio, last), requested or 0)
    if scene.type == "screenshot":
        return max(settings.min_scene_duration_sec, requested or 5, last)
    return max(settings.min_scene_duration_sec, requested or 0, last or 0)


def _prepare_audio(project, scene, provider, voice: str, provider_name: str) -> None:
    settings = project.settings
    if scene.narration_source == "imported":
        scene.line_starts, scene.line_durations = [], []
        if scene.transcript_path and not scene.word_timings:
            cues = _read_cues(project, scene)
            scene.word_timings = [
                WordTiming(text=part, start_sec=cue.start_sec, end_sec=cue.end_sec, estimated=True)
                for cue in cues
                for part in cue.text.split()
            ]
        if scene.narration_script and scene.word_timings:
            scene.word_timings = align_words_to_script(scene.narration_script, scene.word_timings)
        return
    if not scene.narration_script:
        scene.narration_source = "none"
        scene.line_starts, scene.line_durations = [], []
        return
    if uses_lines(project, scene):
        prepare_lines(project, scene, provider, voice, provider_name)
        return
    scene.line_starts, scene.line_durations = [], []
    voice = scene_voice(project, scene, voice)
    style = prosody(project, scene)
    spoken = apply_pronunciations(scene.narration_script, settings.pronunciations)
    style_key = "" if style == DEFAULT_PROSODY else f"|{style['rate']}|{style['pitch']}|{style['volume']}"
    script_hash = hashlib.sha256(f"{voice}|{provider_name}|{spoken}{style_key}".encode("utf-8")).hexdigest()[:12]
    relative = f"audio/{scene.scene_id}-{script_hash}.mp3"
    path = Path(project.folder) / relative
    if not path.is_file():
        words = synthesize_to_file(provider, spoken, voice, path, style)
        scene.word_timings = shift_timings(align_words_to_script(scene.narration_script, words), settings.scene_padding_before_sec)
    elif not scene.word_timings:
        duration = probe_duration(path)
        from demo_studio_mcp.tts_engine import estimate_timings

        estimated = align_words_to_script(scene.narration_script, estimate_timings(scene.narration_script, duration))
        scene.word_timings = shift_timings(estimated, settings.scene_padding_before_sec)
    else:
        scene.word_timings = align_words_to_script(scene.narration_script, scene.word_timings)
    scene.audio_path = relative
    scene.narration_source = "tts"


def _render_scene(project, scene, dest: Path, voice: str, cancel, frame_progress=None, show_step_captions: bool = True) -> None:
    """Render one scene clip. frame_progress(index, total) reports capture progress inside this scene."""
    duration = scene.duration_sec or plan_duration(project, scene)
    folder = Path(project.folder) / "scenes" / scene.scene_id
    folder.mkdir(parents=True, exist_ok=True)
    log = folder / "ffmpeg.log"
    width, height = project.settings.resolution
    fps = project.settings.fps
    if isinstance(scene, (TitleScene, SummaryScene, FlowScene, ScreenshotScene)):
        video_bg = background_video(project, scene)
        html = _html_for(project, scene, duration, folder, show_step_captions=show_step_captions, transparent=video_bg is not None)
        silent = folder / "silent.mp4"
        capture_html_to_mp4(
            html,
            silent,
            width,
            height,
            fps,
            duration,
            log,
            cancel=cancel,
            progress=frame_progress,
            background_video=video_bg,
        )
        _mux(silent, _audio_file(project, scene), dest, duration, audio_delay(project, scene), log)
    elif scene.type in PAGE_TYPES:
        underlay = scene_underlay(project, scene, duration, folder)
        html = render_slide_html(project, scene, duration, folder, transparent=underlay is not None, has_video=underlay is not None)
        silent = folder / "silent.mp4"
        capture_html_to_mp4(html, silent, width, height, fps, duration, log, cancel=cancel, progress=frame_progress, background_video=underlay)
        _mux(silent, _audio_file(project, scene), dest, duration, audio_delay(project, scene), log)
    elif scene.type == "multi_clip":
        underlay = scene_underlay(project, scene, duration, folder)
        _mux(underlay, _audio_file(project, scene), dest, duration, audio_delay(project, scene), log)
    elif isinstance(scene, VideoClipScene):
        _render_video(project, scene, dest, duration, log)
    elif isinstance(scene, WebRecordingScene):
        _render_web(project, scene, dest, duration, log)
    else:
        raise RuntimeError(f"cannot render scene type {scene.type}")
    if cancel and cancel():
        raise RenderCancelled()


def _html_for(project, scene, duration: float, folder: Path, show_step_captions: bool = True, transparent: bool = False) -> Path:
    if isinstance(scene, TitleScene):
        return render_title_html(project, scene, duration, folder, transparent=transparent)
    if isinstance(scene, SummaryScene):
        return render_summary_html(project, scene, duration, folder, transparent=transparent)
    if isinstance(scene, FlowScene):
        return render_flow_html(project, scene, duration, folder, show_step_captions=show_step_captions, transparent=transparent)
    if isinstance(scene, ScreenshotScene):
        return render_screenshot_html(project, scene, duration, folder)
    if scene.type in PAGE_TYPES:
        return render_slide_html(project, scene, duration, folder, transparent=transparent, has_video=transparent)
    raise RuntimeError(f"no HTML preview for {scene.type}")


def _preview_still(video: Path, timestamp: float, duration: float, png: Path) -> None:
    png.parent.mkdir(parents=True, exist_ok=True)
    stamp = min(max(0.0, timestamp), max(0.0, duration - 0.05))
    cmd = [require_ffmpeg(), "-y", "-ss", f"{stamp:.3f}", "-i", str(video), "-frames:v", "1", str(png)]
    run_ffmpeg(cmd, png.with_name("preview.log"), 60)


def _clip_graph(project, scene: VideoClipScene, duration: float, keep_audio: bool) -> str:
    info = _clip_info(project, scene)
    size = (info["width"], info["height"]) if info.get("width") and info.get("height") else None
    width, height = project.settings.resolution
    return build_video_clip_filter(
        width,
        height,
        project.settings.fps,
        clip_speed(project, scene),
        scene.start_sec,
        scene.end_sec,
        not keep_audio,
        [region.model_dump() for region in scene.zoom_regions],
        min_duration=duration,
        source_size=size,
    )


def _render_video(project, scene: VideoClipScene, dest: Path, duration: float, log: Path) -> None:
    source = Path(project.folder) / scene.video_path
    keep_audio = not scene.mute_original_audio and _clip_info(project, scene).get("has_audio", True)
    graph = Path(project.folder) / "scenes" / scene.scene_id / "clip_filter.txt"
    graph.parent.mkdir(parents=True, exist_ok=True)
    graph.write_text(_clip_graph(project, scene, duration, keep_audio), encoding="utf-8")
    raw = dest.with_name(dest.stem + "-raw.mp4")
    cmd = [require_ffmpeg(), "-y", "-i", str(source), "-filter_complex_script", str(graph), "-map", "[vout]"]
    if keep_audio:
        cmd += ["-map", "[aout]", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k"]
    else:
        cmd += ["-an"]
    cmd += ["-t", f"{duration:.3f}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "medium", str(raw)]
    run_ffmpeg(cmd, log, max(60, duration * 4 + 60))
    narration = _audio_file(project, scene)
    padding = audio_delay(project, scene)
    if keep_audio:
        _mix_original(raw, narration, dest, duration, padding, log, scene.original_audio_volume, scene.audio_fade_out_sec)
    else:
        _mux(raw, narration, dest, duration, padding, log)
    raw.unlink(missing_ok=True)


def _mix_original(
    video: Path, narration: Path | None, dest: Path, duration: float, padding: float, log: Path, volume: float = 1.0, fade_out: float = 0.0
) -> None:
    """Keep the clip's own sound for the whole scene; narration, when present, plays over it ducked."""
    script = dest.with_suffix(".filter.txt")
    script.write_text(build_clip_audio_mix(duration, int(padding * 1000), narration is not None, volume, fade_out), encoding="utf-8")
    cmd = [require_ffmpeg(), "-y", "-i", str(video)]
    if narration is not None:
        cmd += ["-i", str(narration)]
    cmd += [
        "-filter_complex_script", str(script),
        "-map", "0:v", "-map", "[aout]",
        "-c:v", "copy", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k",
        "-t", f"{duration:.3f}", "-movflags", "+faststart", str(dest),
    ]
    run_ffmpeg(cmd, log, max(60, duration * 4 + 60))


def _preview_footage(project, scene, duration: float, timestamp: float, png: Path) -> None:
    """Grab one frame of a clip or web recording through the same filter graph the render uses."""
    width, height = project.settings.resolution
    fps = project.settings.fps
    if isinstance(scene, VideoClipScene):
        source = Path(project.folder) / scene.video_path
        graph = _clip_graph(project, scene, duration, keep_audio=False)
    else:
        if not scene.recording_path:
            raise RuntimeError("web recording has no video file")
        source = Path(project.folder) / scene.recording_path
        graph = f"[0:v]{_web_filter(width, height, fps, duration)}[vout]"
    if not source.is_file():
        raise RuntimeError(f"source video is missing: {source}")
    png.parent.mkdir(parents=True, exist_ok=True)
    script = png.with_name("preview_filter.txt")
    script.write_text(graph, encoding="utf-8")
    stamp = min(max(0.0, timestamp), max(0.0, duration - 1 / fps))
    cmd = [
        require_ffmpeg(), "-y", "-i", str(source),
        "-filter_complex_script", str(script),
        "-map", "[vout]", "-ss", f"{stamp:.3f}", "-frames:v", "1", str(png),
    ]
    run_ffmpeg(cmd, png.with_name("preview.log"), 120)


def _preview_narration(project, scene) -> tuple[str | None, bool]:
    """Synthesize narration once so previews use real timing. Returns (note, project_changed)."""
    if not scene.narration_script or scene.narration_source == "imported":
        return None, False
    if _audio_file(project, scene) is not None and scene.word_timings:
        return None, False
    voice = project.settings.default_voice
    try:
        from demo_studio_mcp.server import _credentials

        _prepare_audio(project, scene, get_provider("edge", _credentials), voice, "edge")
    except Exception as exc:
        return f"narration was not synthesized ({exc}); timing uses a 130 wpm estimate", False
    return f"narration synthesized with {voice} for exact timing", True


def _web_filter(width: int, height: int, fps: int, duration: float) -> str:
    return (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
        f"setsar=1,fps={fps},format=yuv420p,tpad=stop_mode=clone:stop_duration={duration:.3f}"
    )


def _render_web(project, scene: WebRecordingScene, dest: Path, duration: float, log: Path) -> None:
    if not scene.recording_path:
        raise RuntimeError("web recording has no video file")
    source = Path(project.folder) / scene.recording_path
    width, height = project.settings.resolution
    fps = project.settings.fps
    raw = dest.with_name(dest.stem + "-raw.mp4")
    cmd = [
        require_ffmpeg(),
        "-y",
        "-i",
        str(source),
        "-vf",
        _web_filter(width, height, fps, duration),
        "-t",
        f"{duration:.3f}",
        "-an",
        "-c:v",
        "libx264",
        "-crf",
        "18",
        "-preset",
        "medium",
        str(raw),
    ]
    run_ffmpeg(cmd, log, max(60, duration * 4 + 60))
    _mux(raw, _audio_file(project, scene), dest, duration, audio_delay(project, scene), log)
    raw.unlink(missing_ok=True)


def _mux(video: Path, audio: Path | None, dest: Path, duration: float, padding: float, log: Path) -> None:
    ffmpeg = require_ffmpeg()
    delay = int(padding * 1000)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if audio and audio.is_file():
        graph = f"[1:a]adelay={delay}|{delay},apad=whole_dur={duration},aformat=sample_rates=48000:channel_layouts=stereo[aout]"
        script = dest.with_suffix(".filter.txt")
        script.write_text(graph, encoding="utf-8")
        cmd = [
            ffmpeg, "-y", "-i", str(video), "-i", str(audio),
            "-filter_complex_script", str(script),
            "-map", "0:v", "-map", "[aout]",
            "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k", "-t", f"{duration:.3f}", "-movflags", "+faststart", str(dest),
        ]
    else:
        cmd = [
            ffmpeg, "-y", "-i", str(video),
            "-f", "lavfi", "-t", f"{duration:.3f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
            "-map", "0:v", "-map", "1:a",
            "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(dest),
        ]
    run_ffmpeg(cmd, log, max(60, duration * 4 + 60))


class ComposeFailed(RuntimeError):
    """Raised when composition fails. The work folder is kept for inspection."""

    def __init__(self, message: str, work: Path):
        super().__init__(f"{message} Work folder kept at {work}")
        self.work = work


def _remove_tree(folder: Path) -> None:
    for _ in range(5):
        try:
            if folder.exists():
                shutil.rmtree(folder)
            return
        except OSError:
            time.sleep(0.2)
    shutil.rmtree(folder, ignore_errors=True)


def _music_auto_start(project: Project, gap: float) -> float:
    """Music waits for an opening clip that plays its own sound, entering just before the transition out of it."""
    first = project.scenes[0] if project.scenes else None
    if first is not None and first.type == "video_clip" and not first.mute_original_audio:
        return max(0.0, (first.duration_sec or 0) - gap - 0.3)
    return 0.0


def transition_plan(project: Project, default: str | None = None) -> tuple[list[str], list[float]]:
    """Transition type and overlap for each scene boundary.

    A scene's transition_in / transition_sec override the default (the render's transition_type, else the
    project setting). Overlaps are capped at 45% of the shorter neighbour. When only some boundaries are
    "none", those become a one-frame fade so the whole video can go through one xfade chain.
    """
    settings = project.settings
    default = default or settings.transition.type
    frame = 1.0 / settings.fps
    kinds: list[str] = []
    gaps: list[float] = []
    for before, scene in zip(project.scenes, project.scenes[1:]):
        kind = scene.transition_in or default
        sec = 0.0 if kind == "none" else (scene.transition_sec or settings.transition.duration_sec)
        shortest = min(before.duration_sec or 0, scene.duration_sec or 0)
        if shortest > 0:
            sec = min(sec, max(frame, 0.45 * shortest))
        kinds.append(kind)
        gaps.append(round(sec, 4))
    if any(kind != "none" for kind in kinds):
        gaps = [frame if kind == "none" else gap for kind, gap in zip(kinds, gaps)]
        kinds = ["fade" if kind == "none" else kind for kind in kinds]
    return kinds, gaps


def logo_hidden_spans(project: Project, durations: list[float], kinds: list[str], gaps: list[float]) -> list[tuple[float, float]]:
    """When the corner logo is off: hero cards (they show the logo large) and scenes with corner_logo=false.

    A span switches at the middle of the transition on each side, and touching spans are merged.
    """
    starts = scene_start_times(durations, kinds, gaps)
    last = len(durations) - 1
    spans: list[tuple[float, float]] = []
    for index, (scene, start, length) in enumerate(zip(project.scenes, starts, durations)):
        hidden = scene.corner_logo is False or (scene.corner_logo is None and scene.type == "hero")
        if not hidden:
            continue
        begin = 0.0 if index == 0 else start + gaps[index - 1] / 2
        end = start + length + 1.0 if index == last else start + length - gaps[index] / 2
        if spans and begin <= spans[-1][1] + 0.001:
            spans[-1] = (spans[-1][0], end)
        else:
            spans.append((round(begin, 3), round(end, 3)))
    return spans


def _compose(project: Project, job: RenderJob, clips: list[Path], voice: str) -> dict:
    settings = project.settings
    transition = job.transition_type or settings.transition.type
    kinds, gaps = transition_plan(project, transition)
    durations = [scene.duration_sec or 0 for scene in project.scenes]
    total = output_duration(durations, kinds, gaps)
    out = Path(project.folder) / "out"
    out.mkdir(parents=True, exist_ok=True)
    if any(scene.transition_in or scene.transition_sec for scene in project.scenes[1:]):
        transition = ",".join(f"{kind}:{gap:g}" for kind, gap in zip(kinds, gaps))
    if settings.logo and settings.logo.corner:
        transition += "|" + settings.logo.model_dump_json()
    render_id = hashlib.sha256(
        f"{project.project_id}|{voice}|{transition}|{job.burn_subtitles}|{job.caption_style}".encode()
    ).hexdigest()[:8]
    if job.draft:
        render_id += "-draft"
    slug = project.project_id.split("-")[0] or "demo"
    final_mp4 = out / f"{slug}-{render_id}.mp4"
    if final_mp4.exists() and not job.overwrite:
        suffix = 2
        while (out / f"{slug}-{render_id}-{suffix}.mp4").exists():
            suffix += 1
        render_id = f"{render_id}-{suffix}"
        final_mp4 = out / f"{slug}-{render_id}.mp4"
    work = Path(project.folder) / "scenes" / "_compose" / render_id
    work.mkdir(parents=True, exist_ok=True)
    log = work / "compose.log"
    job.log_path = str(log)
    try:
        joined = work / f"{slug}-{render_id}-joined.mp4"
        ffmpeg = require_ffmpeg()
        if len(clips) == 1:
            shutil.copy2(clips[0], joined)
        elif all(kind == "none" for kind in kinds):
            listing = write_concat_list(clips, work / "concat.txt")
            from demo_studio_mcp.ffmpeg_composer import build_concat_command

            run_ffmpeg(build_concat_command(ffmpeg, listing, joined), log, max(90, total * 4 + 60))
        else:
            graph, _offsets = build_xfade_script(durations, kinds, gaps)
            script = work / "xfade.txt"
            script.write_text(graph, encoding="utf-8")
            cmd = [ffmpeg, "-y"]
            for clip in clips:
                cmd += ["-i", str(clip)]
            cmd += [
                "-filter_complex_script", str(script),
                "-map", "[vout]", "-map", "[aout]",
                "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k", "-movflags", "+faststart", str(joined),
            ]
            run_ffmpeg(cmd, log, max(90, total * 4 + 60))
        logo = settings.logo
        logo_file = Path(project.folder) / logo.path if logo and logo.corner else None
        if logo_file and logo_file.is_file():
            width, height = settings.resolution
            script = work / "logo.txt"
            script.write_text(
                build_logo_script(width, height, logo.position, logo.size, logo.opacity, logo.margin, logo_hidden_spans(project, durations, kinds, gaps)),
                encoding="utf-8",
            )
            branded = work / f"{slug}-{render_id}-logo.mp4"
            cmd = [
                ffmpeg, "-y", "-i", str(joined), "-i", str(logo_file),
                "-filter_complex_script", str(script),
                "-map", "[vout]", "-map", "0:a",
                "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
                "-c:a", "copy", "-movflags", "+faststart", str(branded),
            ]
            run_ffmpeg(cmd, log, max(90, total * 4 + 60))
            joined = branded
        mastered = work / f"{slug}-{render_id}-audio.mp4"
        if job.bg_music_path:
            bed = builtin_name(job.bg_music_path)
            if bed:
                music = builtin_bed(bed, total, Path(project.folder) / "scenes" / "_music")
            else:
                music = Path(project.folder) / job.bg_music_path
            start = job.music_start_sec if job.music_start_sec is not None else _music_auto_start(project, gaps[0] if gaps else 0.0)
            script = work / "duck.txt"
            script.write_text(
                build_duck_script(total, start, job.music_volume, job.music_fade_in_sec, job.music_fade_out_sec),
                encoding="utf-8",
            )
            cmd = [
                ffmpeg, "-y", "-i", str(joined), "-i", str(music),
                "-filter_complex_script", str(script),
                "-map", "0:v", "-map", "[aout]",
                "-c:v", "copy", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k", "-t", f"{total:.3f}", str(mastered),
            ]
            run_ffmpeg(cmd, log, max(90, total * 4 + 60))
        else:
            script = work / "loudnorm.txt"
            script.write_text(build_loudnorm_script(), encoding="utf-8")
            cmd = [
                ffmpeg, "-y", "-i", str(joined),
                "-filter_complex_script", str(script),
                "-map", "0:v", "-map", "[aout]",
                "-c:v", "copy", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "192k", str(mastered),
            ]
            run_ffmpeg(cmd, log, max(90, total * 4 + 60))
        cues = _timeline_cues(project, durations, kinds, gaps, max_seconds=6.0)
        srt_path = out / f"{slug}-{render_id}.srt"
        srt_path.write_text(write_srt(cues), encoding="utf-8")
        vtt_path = None
        if job.write_vtt:
            vtt_path = out / f"{slug}-{render_id}.vtt"
            vtt_path.write_text(write_vtt(cues), encoding="utf-8")
        if job.burn_subtitles and cues:
            style = job.caption_style or "lower_third"
            caption_src = work / f"{slug}-{render_id}.ass"
            if style == "word_highlight":
                words = _timeline_words(project, durations, kinds, gaps)
                caption_src.write_text(write_ass(words, settings.resolution[0], settings.resolution[1]), encoding="utf-8")
            else:
                burn_cues = _timeline_cues(project, durations, kinds, gaps, max_seconds=3.5)
                caption_src.write_text(
                    write_lower_third_ass(burn_cues, settings.resolution[0], settings.resolution[1]),
                    encoding="utf-8",
                )
            cmd, _graph = build_caption_command(
                ffmpeg, mastered, caption_src, work, style, settings.resolution[1], final_mp4
            )
            run_ffmpeg(cmd, log, max(90, total * 4 + 60), cwd=work)
        else:
            shutil.copy2(mastered, final_mp4)
    except Exception as exc:
        raise ComposeFailed(str(exc), work) from exc
    _remove_tree(work)
    try:
        work.parent.rmdir()
    except OSError:
        pass
    job.log_path = str(Path(project.folder) / "scenes" / "render.log")
    timeline_path = final_mp4.with_suffix(".timeline.json")
    timeline_path.write_text(json.dumps(render_timeline(project, durations, kinds, gaps, final_mp4), indent=2), encoding="utf-8")
    return {
        "mp4": str(final_mp4), "srt": str(srt_path), "vtt": str(vtt_path) if vtt_path else None,
        "timeline": str(timeline_path), "cached": 0, "rendered": 0,
    }


def render_timeline(project: Project, durations: list[float], transition: str | list[str], gap: float | list[float], mp4: Path) -> dict:
    """Where every scene and narration line sits in the final video, for review tools and editors."""
    starts = scene_start_times(durations, transition, gap)
    kinds = transition if isinstance(transition, list) else [transition] * max(0, len(durations) - 1)
    gaps = boundary_gaps(durations, transition, gap)
    scenes = []
    for scene, start, length in zip(project.scenes, starts, durations):
        if scene.line_starts:
            texts = narration_units(scene)
            line_times = list(zip(scene.line_starts, scene.line_durations))
        else:
            cues = cues_from_words(scene.word_timings, max_seconds=60)
            texts = [cue.text for cue in cues]
            line_times = [(cue.start_sec, cue.end_sec - cue.start_sec) for cue in cues]
        lines = [
            {"index": index, "text": texts[index] if index < len(texts) else "", "start_sec": round(start + at, 3), "end_sec": round(start + at + span, 3)}
            for index, (at, span) in enumerate(line_times)
        ]
        entry = {
            "scene_id": scene.scene_id, "type": scene.type, "title": scene.title,
            "start_sec": round(start, 3), "duration_sec": round(length, 3), "end_sec": round(start + length, 3), "lines": lines,
        }
        if scenes:
            entry["transition_in"] = {"type": kinds[len(scenes) - 1], "duration_sec": round(gaps[len(scenes) - 1], 3)}
        scenes.append(entry)
    width, height = project.settings.resolution
    uniform = len(set(kinds)) <= 1 and len(set(gaps)) <= 1
    return {
        "mp4": mp4.name, "duration_sec": round(output_duration(durations, transition, gap), 3),
        "resolution": [width, height], "fps": project.settings.fps,
        "transition": {"type": kinds[0] if kinds else "none", "duration_sec": gaps[0] if gaps else 0.0} if uniform else {"type": "per_scene"},
        "scenes": scenes,
    }


def _timeline_cues(project, durations, transition, gap, max_seconds: float = 6.0) -> list[Cue]:
    starts = scene_start_times(durations, transition, gap)
    cues: list[Cue] = []
    for scene, start in zip(project.scenes, starts):
        if scene.narration_source == "imported" and scene.transcript_path and not scene.narration_script:
            local = _read_cues(project, scene)
        else:
            local = cues_from_words(scene.word_timings, max_seconds=max_seconds)
        cues.extend(shift_cues(local, start))
    return cues


def _timeline_words(project, durations, transition, gap) -> list[WordTiming]:
    starts = scene_start_times(durations, transition, gap)
    words: list[WordTiming] = []
    for scene, start in zip(project.scenes, starts):
        for word in scene.word_timings:
            words.append(WordTiming(text=word.text, start_sec=word.start_sec + start, end_sec=word.end_sec + start, estimated=word.estimated))
    return words


def _read_cues(project, scene) -> list[Cue]:
    path = Path(project.folder) / scene.transcript_path
    return cues_from_transcript(path.read_text(encoding="utf-8"))


def audio_delay(project, scene) -> float:
    """Seconds of silence before the narration track: lines-mode tracks already start at scene time 0."""
    return 0.0 if scene.line_starts else project.settings.scene_padding_before_sec


def _audio_file(project, scene) -> Path | None:
    if not scene.audio_path:
        return None
    path = Path(project.folder) / scene.audio_path
    return path if path.is_file() else None


def _last_step(project: Project, scene, audio: float) -> float:
    """The scene must outlast its last anchored event by a second."""
    anchors = scene_anchors(scene)
    if not anchors:
        return 0
    guess = max(audio, 2.0) + project.settings.scene_padding_before_sec
    starts, durations = line_clock(project, scene, guess)
    times = [anchor_time(at, starts, durations, 10_000.0) or 0.0 for at in anchors]
    return max(times) + 1.0 if times else 0


def scene_anchors(scene) -> list:
    """Every anchor in a scene, for the scene length check."""
    if isinstance(scene, FlowScene):
        return [step.at for step in scene.flow_spec.steps]
    found: list = []

    def walk(value) -> None:
        if isinstance(value, StepAt):
            found.append(value)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, BaseModel):
            for name in type(value).model_fields:
                if name not in ("word_timings",):
                    walk(getattr(value, name))

    if scene.type in (*PAGE_TYPES, "multi_clip"):
        walk(scene)
    return found


def _find(project: Project, scene_id: str):
    for scene in project.scenes:
        if scene.scene_id == scene_id:
            return scene
    raise RuntimeError(f"scene not found: {scene_id}")


def _check(cancel) -> None:
    if cancel and cancel():
        raise RenderCancelled()
