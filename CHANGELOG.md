# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
