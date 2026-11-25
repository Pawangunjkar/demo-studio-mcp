"""
Web recording, video clips, and imported audio.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

User files are copied into the project. Web recordings run in Chromium
and keep a partial video when an action fails.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Annotated

from mcp_types import ToolAnnotations
from pydantic import Field, ValidationError

from demo_studio_mcp.ffmpeg_composer import VIDEO_EXTS
from demo_studio_mcp.models import VideoClipScene, WebAction, WebRecordingScene, ZoomRegion
from demo_studio_mcp.project_store import ProjectStore, fmt_err, fmt_ok
from demo_studio_mcp.subtitles import cues_from_transcript
from demo_studio_mcp.web_recorder import RecordingError, record_walkthrough, url_allowed

_PROJECT = "Project id returned by demo_create_project or demo_list_projects."
_OPEN = ToolAnnotations(open_world_hint=True)


def register_recording_tools(mcp, store: ProjectStore) -> None:
    """Register web, clip, and import tools."""

    # ============================================================
    # CATEGORY 5: Recording, Clips & Audio (3 tools)
    # ============================================================

    @mcp.tool(annotations=_OPEN, structured_output=False)
    def demo_record_web_clip(
        project_id: Annotated[str, Field(description=_PROJECT)],
        url: Annotated[str, Field(description="http(s) page to open. file:// only when DEMO_STUDIO_ALLOW_FILE_URLS=1.")],
        actions: Annotated[str, Field(description="JSON array of goto, click, fill, press, scroll, hover, wait, wait_for.")],
        viewport: Annotated[str | None, Field(description="JSON {width,height}. Default 1280x720.")] = None,
        narration_script: Annotated[str | None, Field(description="Optional spoken script.")] = None,
    ) -> str:
        """
        Record a scripted browser walkthrough and append it as a scene.

        A visible cursor glides to each target. If an action fails, the partial
        video is kept and this tool returns an error with the action index.
        Fill actions whose selector contains "password" are logged as ***.

        Example:
            demo_record_web_clip(project_id="acme-api-3f9a1c", url="https://example.com", actions='[{"type":"wait","ms":500}]')
        """
        if not url_allowed(url):
            return fmt_err("url is not allowed", "use http or https, or set DEMO_STUDIO_ALLOW_FILE_URLS=1 for file URLs")
        try:
            parsed = [WebAction.model_validate(item) for item in json.loads(actions)]
        except (json.JSONDecodeError, ValidationError) as exc:
            return fmt_err(f"actions JSON is invalid: {exc}", "pass a JSON array of action objects")
        width, height = 1280, 720
        if viewport:
            try:
                box = json.loads(viewport)
                width, height = int(box["width"]), int(box["height"])
            except (json.JSONDecodeError, KeyError, TypeError, ValueError):
                return fmt_err("viewport must be JSON {width,height}", "example: {\"width\":1280,\"height\":720}")
        try:
            project = store.load(project_id)
        except Exception as exc:
            return fmt_err(str(exc), "call demo_list_projects to see valid ids")
        work = store.folder_of(project) / "scenes" / "web-incoming"
        try:
            video = record_walkthrough(url, parsed, (width, height), work)
        except RecordingError as exc:
            scene = _save_web(store, project, url, parsed, (width, height), narration_script, exc.video, error=str(exc))
            return fmt_err(
                f"action {exc.index} failed ({exc.selector}): {exc}",
                "fix that action and record again. The partial video was kept."
                + (f" scene_id={scene.scene_id}" if scene else ""),
            )
        except Exception as exc:
            return fmt_err(str(exc), "check the url and that Chromium is installed")
        scene = _save_web(store, project, url, parsed, (width, height), narration_script, video, error=None)
        return fmt_ok("Web clip recorded", [f"scene_id: {scene.scene_id}", f"video: {scene.recording_path}"], {"scene_id": scene.scene_id})

    @mcp.tool(structured_output=False)
    def demo_add_video_clip_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        video_path: Annotated[str, Field(description="MP4, MOV, WebM, or MKV. The file is copied into the project.")],
        start_sec: Annotated[float, Field(description="Trim start in seconds.")] = 0,
        end_sec: Annotated[float | None, Field(description="Trim end in seconds. Omit to keep the rest.")] = None,
        speed: Annotated[float, Field(description="Playback speed from 0.25 to 4.")] = 1,
        narration_script: Annotated[str | None, Field(description="Optional spoken script.")] = None,
        mute_original_audio: Annotated[bool, Field(description="Drop the camera audio. Default true.")] = True,
        zoom_regions: Annotated[str | None, Field(description="JSON list of {start_sec,end_sec,x,y,w,h}.")] = None,
    ) -> str:
        """
        Append an existing screen recording.

        Example:
            demo_add_video_clip_scene(project_id="acme-api-3f9a1c", video_path="take.mp4", speed=1.5)
        """
        suffix = Path(video_path).suffix.lower()
        if suffix not in VIDEO_EXTS:
            return fmt_err(f"unsupported video type {suffix or '(none)'}", "use MP4, MOV, WebM, or MKV")
        if not 0.25 <= speed <= 4:
            return fmt_err("speed must be between 0.25 and 4", "pick a speed in that range")
        try:
            regions = [ZoomRegion.model_validate(item) for item in json.loads(zoom_regions)] if zoom_regions else []
            project = store.load(project_id)
            relative = store.copy_asset(video_path, project)
            scene = VideoClipScene(
                scene_id=store.new_scene_id(),
                title=Path(video_path).stem or "Clip",
                video_path=relative,
                start_sec=start_sec,
                end_sec=end_sec,
                speed=speed,
                mute_original_audio=mute_original_audio,
                zoom_regions=regions,
                narration_script=narration_script,
                narration_source="tts" if narration_script else "none",
            )
            project.scenes.append(scene)
            store.save(project)
        except Exception as exc:
            return fmt_err(str(exc), "check video_path and zoom_regions JSON")
        return fmt_ok("Video clip added", [f"scene_id: {scene.scene_id}", f"video: {relative}"], {"scene_id": scene.scene_id})

    @mcp.tool(structured_output=False)
    def demo_import_audio_or_transcript(
        project_id: Annotated[str, Field(description=_PROJECT)],
        scene_id: Annotated[str | None, Field(description="Scene to attach to. Empty stores files on the project.")] = None,
        audio_path: Annotated[str | None, Field(description="Existing audio file to copy.")] = None,
        transcript_path: Annotated[str | None, Field(description="SRT or VTT file to copy.")] = None,
    ) -> str:
        """
        Import narration audio and/or a transcript.

        A transcript without audio sets the scene length from the last cue.
        Audio plus a transcript keeps the transcript times as they are.

        Example:
            demo_import_audio_or_transcript(project_id="acme-api-3f9a1c", scene_id="scn_abcd1234", transcript_path="notes.srt")
        """
        if not audio_path and not transcript_path:
            return fmt_err("provide audio_path or transcript_path", "pass at least one existing file")
        try:
            project = store.load(project_id)
            audio_rel = store.copy_asset(audio_path, project) if audio_path else None
            text_rel = store.copy_asset(transcript_path, project) if transcript_path else None
            if text_rel:
                cues_from_transcript((store.folder_of(project) / text_rel).read_text(encoding="utf-8"))
            if not scene_id:
                project.project_audio_path = audio_rel or project.project_audio_path
                project.project_transcript_path = text_rel or project.project_transcript_path
                store.save(project)
                return fmt_ok("Project audio imported", [f"audio: {audio_rel or '-'}", f"transcript: {text_rel or '-'}"])
            scene = next((item for item in project.scenes if item.scene_id == scene_id), None)
            if scene is None:
                return fmt_err(f"scene not found: {scene_id}", "call demo_get_project")
            if audio_rel:
                scene.audio_path = audio_rel
            if text_rel:
                scene.transcript_path = text_rel
            scene.narration_source = "imported"
            store.save(project)
        except Exception as exc:
            return fmt_err(str(exc), "check the file paths and that the transcript is SRT or VTT")
        return fmt_ok("Audio imported", [f"scene_id: {scene_id}", f"audio: {audio_rel or '-'}", f"transcript: {text_rel or '-'}"])

    from demo_studio_mcp import recording_tools as _self
    _self.demo_record_web_clip = demo_record_web_clip
    _self.demo_add_video_clip_scene = demo_add_video_clip_scene
    _self.demo_import_audio_or_transcript = demo_import_audio_or_transcript


def _save_web(store, project, url, actions, viewport, narration, video: Path | None, error: str | None):
    if video is None or not video.is_file():
        return None
    assets = store.folder_of(project) / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    dest = assets / video.name
    if video.resolve() != dest.resolve():
        shutil.copy2(video, dest)
    relative = dest.relative_to(store.folder_of(project)).as_posix()
    scene = WebRecordingScene(
        scene_id=store.new_scene_id(),
        title="Web recording",
        url=url,
        actions=actions,
        viewport=viewport,
        recording_path=relative,
        narration_script=narration,
        narration_source="tts" if narration else "none",
        status="error" if error else "pending",
        error=error,
    )
    project.scenes.append(scene)
    store.save(project)
    return scene
