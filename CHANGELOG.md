# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- Starting a second server process on the same `DEMO_STUDIO_HOME` no longer marks the other process's live renders as `failed` (`interrupted_by_restart`). Jobs now record `owner_pid` / `owner_host`; recovery only fails jobs whose owner process is gone (legacy jobs without an owner keep the old behavior). Stale `queued` jobs from a dead process are now failed too, instead of staying queued forever.
- `async_mode=false` renders now honor `DEMO_STUDIO_RENDER_WORKERS` instead of bypassing the limit. They wait up to 5 seconds for a slot, then return a clear "render slot(s) are busy" error naming the running render.
- Subtitle cues no longer end a long sentence with a one- or two-word flash (for example a lone "Jenkins."); words move back from the previous cue while both cues still fit the 2 × 42-character and duration limits.
- `test_caption_burn_uses_bare_name_for_windows_path` no longer hardcodes a user-specific `C:\Users\...` path, so the suite passes on any machine.
- **Video clip zoom regions work.** They used `crop`/`scale` with `enable=`, which those filters do not support, and would also have changed the frame size mid-stream and stretched non-16:9 rectangles. Each region is now its own segment (split → trim → crop → scale → concat), grown to the output aspect ratio around its centre and clamped inside the source picture. Overlapping regions and `end_sec <= start_sec` are rejected up front.
- **`camera_mode: "static"` no longer overflows the frame.** The static pose was the identity transform; it now uses the fitted overview pose, so the whole diagram stays framed.
- **Video clip scenes last as long as the clip.** A clip without narration was cut to `min_scene_duration_sec` (2 s); the length is now clip length ÷ speed, or the narration length if longer, with the last frame held. Web recordings get the same rule.
- **`mute_original_audio=false` keeps narration.** The narrated audio used to be dropped and the clip length could disagree with the crossfade offsets; the original sound now runs for the whole scene with narration mixed over it (ducked with a sidechain compressor), and every clip is cut to its exact planned length.
- **Render progress never goes backwards.** Frame progress is nested inside each scene's share of the bar instead of jumping to a fixed 30–70% range.
- Title badges are no longer always uppercased (`aOS` became `AOS`), in video and in `.pptx` export.
- The render cache key now includes scene padding and minimum scene length, so changing them re-renders affected scenes.

### Added

- Render jobs waiting behind another render report `stage: waiting_for_slot`, a live `queue_position`, and `waiting_behind` in `demo_get_render_status`; `demo_render_project(async_mode=true)` says up front when the job will wait.
- `demo_update_project_settings`: brand colours (hex), font, default voice, fps, transition, and padding after a project is created. A theme change resets the palette unless colours are passed too.
- `demo_update_scene(patch=...)`: deep-merge any scene field (for example `{"flow_spec": {"camera_mode": "static"}}` or new `zoom_regions`), validated before saving; managed fields are protected and unknown fields are named in the error.
- `demo_preview_frame` previews video clip and web recording scenes through the same trim/zoom/speed filter as the render, and by default synthesizes the narration once so preview timing matches the render (the audio is reused). It also reports `scene_duration_sec`.
- `speed_mode="fit"` on video clips retimes the clip (0.25×–4×) to the narration length.
- `insert_at` and `transcript_path` on `demo_add_video_clip_scene` for prepending or appending scenes around a finished video that keeps its own voice-over, with matching subtitles.
- `background_path` / `background_dim` on title, summary, and flow scenes: an image (CSS cover) or a looping video (composited under a transparent capture), dimmed toward the theme background.
- `badge_case` (`auto`, `upper`, `as_typed`) on title and summary scenes.
- Node subtitles in flow diagrams are larger and scaled with the labels so they stay at least 2% of the frame height on screen.

### Performance

- Title and summary cards stop seeking and screenshotting once their intro animation ends and reuse the last frame.
- Uncached scenes render in parallel within one job (`DEMO_STUDIO_SCENE_WORKERS`, default CPU cores ÷ 4, between 1 and 3).

## [1.1.0] - 2026-11-26

### Added

- `demo_export_presentation` (`pptx_exporter.py`) to export themed 16:9 PowerPoint (`.pptx`) decks directly from storyboards in pure Python (no native XML extensions), supporting `overview` and `step_by_step` flow slides, auto-generated agenda slides, screenshot/video poster embeds, vector fallback shapes, and Speaker Notes from `narration_script`.
- `demo_add_summary_slide` (`SummaryScene` + `templates/summary_slide.html.j2`) for animated `list` or `cards` bullet slides across both video renders and PowerPoint decks.
- `demo_update_scene` to edit existing scene titles, subtitles, narration scripts, and durations without rebuilding the storyboard.
- `plan_presentation_from_demo` MCP prompt.

### Fixed

- Web recordings and trimmed video clips shorter than narration now hold their final frame cleanly with FFmpeg `tpad=stop_mode=clone` instead of ending video early.
- `demo_render_project(..., overwrite=True)` uses a deterministic `render_id` for the project and render options, replacing existing deliverables in `out/` instead of creating duplicate files.
- Empty `scenes/_compose/` parent folders are removed after successful composition cleanup.

## [1.0.3] - 2026-11-25

### Fixed

- Flow ranks are spaced from the frame, so the gaps are wide enough to see the moving packets and the edge labels.
- The opening and closing overview zooms to fill the frame, and close-ups stay closer than that overview.
- Render intermediates go in a work folder and are removed after success. `out/` keeps the mp4, srt, and optional vtt.

## [1.0.2] - 2026-11-25

### Fixed

- Node cards are sized from the measured label, so long names stay inside the rounded box and neighboring cards keep a gap.
- Edge labels sit on a chip beside the line. Packet dots travel under that chip.
- A guided flow opens on the whole diagram, zooms gently to each step, and ends on the overview again. `camera_mode: "static"` does not zoom.
- Built-in icons are 24x24 line drawings. The gateway icon is a door with an arrow through it.
- Screenshot spotlights dim the surround to 70% and draw an accent outline around each highlight.

## [1.0.1] - 2026-11-25

### Changed

- Subtitles are no longer burned into the video by default. The narration is heard, the diagram keeps its own labels, and an `.srt` sidecar is still written. Set `burn_subtitles` to true only when the video must be watched muted.

### Fixed

- Burned captions stay a small lower-third. The ASS script uses the real frame size, so the type is no longer scaled up several times.
- Caption cues keep the script's punctuation and never join the end of one sentence to the start of the next.
- The flow camera centers the focused node. It no longer leaves that node in the corner or off screen.
- A flow scene shows either its short step-caption pill or burned subtitles, not both.
- An active node keeps a pulsing glow until the next step activates other nodes.

## [1.0.0] - 2026-11-25

### Added

- MCP server `demo-studio` on the official Python SDK 2.x (`MCPServer`), with stdio, SSE, and streamable HTTP transports and a `/health` route.
- Twenty `demo_*` tools: environment and credentials, projects, title and screenshot scenes, flow diagrams, web recordings, video clips, audio import, storyboard editing, preview, and background renders.
- Flow layout in pure Python (ranks, barycenter ordering, cubic Bezier edges) and deterministic Chromium frame capture with vendored GSAP.
- edge-tts narration by default, with optional OpenAI and ElevenLabs providers when a key is stored. Keys are never echoed.
- SRT, VTT, and ASS karaoke captions, xfade transitions, loudness normalization, and optional music ducking.
- Scene cache keyed by a content hash so an unchanged scene is not rendered again.
- MCP prompts `plan_demo_from_codebase` and `design_animated_flow`, and resources for the project list, storyboard, and themes.

[1.0.0]: https://github.com/Pawangunjkar/demo-studio-mcp/releases/tag/v1.0.0
