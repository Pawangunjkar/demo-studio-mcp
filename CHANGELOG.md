# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.2.0] - 2026-12-12

### Added

- **Plugin system (`plugins.py`):** Loads `demo_studio_mcp.plugins` entry points after tool registration and passes a restricted `PluginContext` (`mcp`, `store`, `jobs`, `add_theme_dir`, `add_recipes`, `add_music_bed`). Refuses built-in name clashes and isolates plugin load failures with a single stderr diagnostic line.

### Changed

- Replaced the bundled GSAP library with a small built-in timeline (`tween_timeline.js`), so the package contains only MIT code. Frames match the old ones to within two pixels; the renderer version is bumped, so cached clips re-render.
- Portrait and square videos use larger text for hero cards, slide headers, and one-column tiles, so they stay readable on a phone.
- Renamed a legacy slide preset to `telecom-ai` with a neutral label/description (keeping its previous identifier working as a hidden alias in `resolve_theme()`).
- Updated README tool/test counts and `uvx --from git+https://github.com/Pawangunjkar/demo-studio-mcp` install instructions.

## [Unreleased]

### Removed

- The hidden alias for the old name of the `telecom-ai` theme. Projects that still use the old name should set `telecom-ai`.

### Fixed

- `demo_render_project` no longer forces `fade` when `transition_type` is not passed; the project's transition setting is used.
- Donut chart legends no longer repeat the share when the values are already percentages.
- **Slides over video lost frames when the window opened.** Chrome writes RGB PNGs while a page is fully opaque and RGBA once a hole appears; the switch made ffmpeg rebuild its filter graph and drop 0.3-0.4 s of frames at every demo_split reveal. Transparent captures are now piped as raw RGBA. The renderer version is bumped so affected clips re-render.
- **Two renders of one project no longer corrupt each other.** Renders from different server or script processes wrote the same scene files at once (seen as a final video whose picture stopped after 35 s). A per-project `render.lock` makes a second render wait; a lock left by a dead process is taken over.
- `demo_verify_render` reports a picture that stops before the end of the file (it only checked the container length before), and the contact sheet draws a placeholder instead of failing when a frame cannot be decoded.
- Background music ducking used the narration stream twice in one filter graph; it is now split once for the sidechain key, and loudness is normalised after the music and voice are mixed instead of before.
- The stdio test waits for the `tools/list` reply before closing stdin, so it no longer fails on a busy machine.
- Starting a second server process on the same `DEMO_STUDIO_HOME` no longer marks the other process's live renders as `failed` (`interrupted_by_restart`). Jobs now record `owner_pid` / `owner_host`; recovery only fails jobs whose owner process is gone (legacy jobs without an owner keep the old behavior). Stale `queued` jobs from a dead process are now failed too, instead of staying queued forever.
- `async_mode=false` renders now honor `DEMO_STUDIO_RENDER_WORKERS` instead of bypassing the limit. They wait up to 5 seconds for a slot, then return a clear "render slot(s) are busy" error naming the running render.
- Subtitle cues no longer end a long sentence with a one- or two-word flash (for example a lone "Jenkins."); words move back from the previous cue while both cues still fit the 2 × 42-character and duration limits.
- `test_caption_burn_uses_bare_name_for_windows_path` no longer hardcodes a user-specific `C:\Users\...` path, so the suite passes on any machine.
- **Video clip zoom regions work.** They used `crop`/`scale` with `enable=`, which those filters do not support, and would also have changed the frame size mid-stream and stretched non-16:9 rectangles. Each region is now its own segment (split → trim → crop → scale → concat), grown to the output aspect ratio around its centre and clamped inside the source picture. Overlapping regions and `end_sec <= start_sec` are rejected up front.
- **`camera_mode: "static"` no longer overflows the frame.** The static pose was the identity transform; it now uses the fitted overview pose, so the whole diagram stays framed.
- **Video clip scenes last as long as the clip.** A clip without narration was cut to `min_scene_duration_sec` (2 s); the length is now clip length ÷ speed, or the narration length if longer, with the last frame held. Web recordings get the same rule.
- **`mute_original_audio=false` keeps narration.** The narrated audio used to be dropped and the clip length could disagree with the crossfade offsets; the original sound now runs for the whole scene with narration mixed over it (ducked with a sidechain compressor), and every clip is cut to its exact planned length.
- **Render progress never goes backwards.** Frame progress is nested inside each scene's share of the bar instead of jumping to a fixed 30–70% range.
- Title badges are no longer always uppercased (`cloudOS` became `CLOUDOS`), in video and in `.pptx` export.
- The render cache key now includes scene padding and minimum scene length, so changing them re-renders affected scenes.
- Custom fonts were rendered as Times: HTML autoescaping turned quotes in `font-family` into `&#39;` inside `<style>`. Fonts are now validated and passed unescaped.
- Background images and animated backdrops are no longer hidden behind an opaque `body` background.
- Edge and group labels in flow diagrams scale with the node text, so they stay readable at 1080p.
- The render cache key uses the fully resolved theme, so editing a custom theme re-renders the scenes that use it.

### Added

- **Slide templates** for executive videos, on a shared kit (glass cards with glow, pills, icon tiles, gradient text, glow dots, speech bubbles, app window) and a header with chapter chip and kicker: `demo_add_hero_scene` (opening/closing card over a stretched video range), `demo_add_demo_split_scene` (cropped screen-recording segments in an app window beside key-message cards; the window shows the live video through the page), `demo_add_story_scene` (cards, request/response lanes, packets and counted bursts, thinking dots, bubbles, banner), `demo_add_timeline_scene` (TODAY marker, status pills, pulsing milestones), `demo_add_process_kpi_scene` (process arrows and count-up KPI tiles), `demo_add_multi_clip_scene` (several cropped pieces as one scene), and `demo_add_scene` (any type from JSON). Slides export to `.pptx` as full-bleed images.
- **Per-sentence narration clock.** `narration_mode="lines"` (or `narration_lines` on a scene) synthesizes each sentence separately, trims its silence, caches it by voice/prosody/text under `audio/lines/`, and places it at lead + previous lines + gap. Anchors `{"sentence", "frac", "offset_sec"}` / `{"time_sec"}` time every slide animation. Scenes take `lead_sec`, `gap_sec`, `tail_sec`, `voice_rate`, `voice_pitch`, `voice_volume`; the project has a `pronunciations` map applied before TTS.
- `demo_update_project_settings`: `narration_mode`, `line_gap_sec`, `pronunciations`, `voice_rate`, `voice_pitch`, `voice_volume`, `kicker`.
- **Six slide theme presets**: `telecom-ai`, `executive-light`, `telco-blue`, `neon-dark`, `minimal-mono`, `corporate-gradient`, with secondary/success/warning/danger colours, gradients, card style, and status colours. `demo_set_project_theme` loads a brand theme JSON file, saves it, and applies it in one call.
- **Storyboard tools:** `demo_duplicate_scene`, `insert_at` on every add tool, `demo_export_storyboard` / `demo_import_storyboard` (JSON, or YAML with the `yaml` extra; validated before saving; replace needs `confirm=true`).
- **Review tools:** every render writes `<name>.timeline.json` (scene and narration line times); `demo_contact_sheet` tiles labelled frames into one PNG; `demo_verify_render` checks length, black frames, and silent narration lines, and with the `verify` extra compares each line with a faster-whisper transcript.
- `demo_render_project(draft=true)`: half-resolution, 15 fps check render (`...-draft.mp4`); synthesized narration is kept for the full render.
- Layout checks: `demo_preview_frame` reports overflowing text, overlapping cards, text under 15 px on the 1920 stage, and text leaving the frame on slide scenes.
- Video clips: `original_audio_volume` and `audio_fade_out_sec` for a kept original soundtrack (e.g. a music intro).
- **Focus zoom in demo_split segments.** `focus: {"box", "at_frac", "zoom_max", "zoom_sec", "color"}` plays the segment in the first `at_frac` of its slot, freezes on the last frame (cut from the underlay, so the page zooms identical pixels), zooms into the box with a 10% margin, and fades in a glowing outline in the card's colour.
- **`demo_add_tiles_scene`**: a value slide of 2-6 icon tiles that light up one at a time with the narration, the others dimmed.
- **General-purpose slide templates**, so any kind of video (product demo, tutorial, data report, launch, exec update) can be built from slides:
  - `demo_add_bullets_scene`: key points as an icon list, a numbered list, or a card grid, optionally beside a picture, revealed one by one (`dim_previous` keeps the current point in focus).
  - `demo_add_compare_scene`: 2-3 columns with rows revealed per sentence, check/cross/half marks for `yes`/`no`/`partial`, and a winning column that glows.
  - `demo_add_chart_scene`: animated column, bar, line, and donut charts with count-up values, units (prefix or suffix), decimals, a highlighted point, and a takeaway caption.
  - `demo_add_quote_scene`: a testimonial whose words light up in reading order, with emphasised phrases and an author avatar or logo.
  - `demo_add_code_scene`: an editor window with syntax highlighting (Python, JavaScript/TypeScript, Java, Go, SQL, shell, …), typed-in code, and line-highlight steps with notes.
- These five lay out for portrait (`9:16`, ×1.5) and square (`1:1`, ×1.25) output on a scaled virtual stage, stacking side-by-side parts vertically, and get a minimum length so every item has time to land when the narration is short.
- 19 more slide icons (`cross`, `half`, `play`, `eye`, `heart`, `home`, `truck`, `idea`, `puzzle`, `wrench`, `trophy`, `pin`, `upload`, `download`, `refresh`, `filter`, `terminal`, `brain`, `quote`) and aliases such as `ai`, `integration`, `security`, `growth`, `delivery`.
- `.pptx` export writes the text of the new slides (points, comparison rows, chart values, quote, code) when slides are exported without Chromium.
- **44 scene transitions** instead of 4: `fade`, `fadeblack`, `fadewhite`, `fadegrays`, `dissolve`, `distance`, `hblur`, `pixelize`, `zoomin`, `radial`, wipes (8 directions), slides and smooth pushes (4 each), circle/rect irises, vertical/horizontal open-close, diagonals, slices, squeezes, and `none`, with aliases (`cut`, `crossfade`, `black`, `white`, `blur`, `zoom`, `push`, `slide`, `wipe`, `iris`).
- **Scene catalog and recipes.** `demo_list_scene_types` lists all 18 scene types by purpose, with fields read from the models and a ready example scene each. Eight recipes (`product_demo`, `exec_update`, `tutorial`, `launch`, `explainer`, `data_report`, `release_notes`, `case_study`) are complete starter storyboards that `demo_import_storyboard(storyboard="recipe:<name>")` imports in one call; they need no media files and note where recordings fit.
- **Brand logo.** `demo_update_project_settings` takes `logo_path` (PNG, JPG, WebP), `logo_position`, `logo_size`, `logo_opacity`, and `logo_corner`. The logo is overlaid in a corner of the composed video, so it shows on every scene type, and drawn large above the kicker on hero cards, where the corner copy is hidden (switching mid-transition). Slide headers move the kicker or the chapter chip aside for a top-corner logo. Scenes take `corner_logo`, hero cards take `logo_path` and `show_logo`, and storyboards export and import the logo.
- **Story zoom.** Story scenes take `zoom` (`card`, `tag`, `heading`, up to 4 `items`, `at`, `out_at`, `scale`, `side`): the camera moves into one card while the rest dims, and a detail panel beside it lights one item per narration line. The panel opens on the side away from the card, the scale is capped so the card fits beside it, the slide header stays above the dimmed diagram, and speech bubbles, counters, and the banner fade out while zoomed. The story example in the catalog and the `explainer` recipe use it.
- **Per-scene transitions.** Any scene can set `transition_in` and `transition_sec` (through `extra` or a `demo_update_scene` patch) for the transition from the previous scene; a `none` among other transitions is a one-frame cut. Overlaps are capped at 45% of the shorter scene. Changing a transition only recomposes the video, without re-rendering scenes, and `timeline.json` records each scene's transition.
- **Built-in music bed**: `bg_music_path="builtin:ambient"` synthesises a soft chord pad with ffmpeg (cached per length, no file or extra package). `demo_render_project` takes `music_volume` and `music_start_sec`; music now fades in (2.5 s) and out (3 s), and by default waits for an opening video clip that plays its own sound.
- Slide pages wait for their images to decode before the first frame is captured.
- **Theme engine.** 25 built-in themes (the original four keep their exact colours), plus generated themes from any colour (`gen-<rrggbb>[-dark|-light][-harmony][-backdrop]`) or mood (`mood-calm`, `mood-technical`, …) with WCAG contrast nudging, and custom JSON themes saved under `DEMO_STUDIO_HOME/themes` or shared through `DEMO_STUDIO_THEMES_DIR`. Unknown names suggest the closest match.
- Theme tools: `demo_list_themes`, `demo_create_theme` (start from a theme, colour, or mood and override palette, backdrop, node/edge/packet style, fonts, title layout, corner radius), `demo_preview_theme` (1280×720 PNG on a title, summary, or flow sample), and `demo_delete_theme` (dry run unless confirmed). New `design_theme` prompt.
- **Animated backdrops.** 13 deterministic canvas styles (`solid`, `gradient`, `radial`, `mesh`, `aurora`, `grid`, `dots`, `blueprint`, `waves`, `particles`, `bokeh`, `noise`, `stripes`) with vignette and grain, set per theme, per project (`backdrop`), or per scene.
- **Flow diagram styles and directions.** `flow_spec.layout` adds `right_to_left`, `bottom_to_top`, and `radial` (hub in the centre); `flow_spec.style` sets node shape/fill/border/glow, edges (`bezier`, `elbow`, `straight`, dashed, marching, arrowheads, width), and packet shape/size/trail. A project-wide `flow_style` applies to every diagram.
- Title card `layout`: `center`, `left`, or `split` (gradient side panel). Title, summary, and flow scenes accept `theme_override` and `backdrop`.
- `demo_update_project_settings` takes `backdrop` and `flow_style`, accepts `rgb()`/`rgba()` colours, and `'theme'` resets a single override.
- Render jobs waiting behind another render report `stage: waiting_for_slot`, a live `queue_position`, and `waiting_behind` in `demo_get_render_status`; `demo_render_project(async_mode=true)` says up front when the job will wait.
- `demo_update_project_settings`: brand colours (hex), font, default voice, fps, transition, and padding after a project is created. A theme change resets the palette unless colours are passed too.
- `demo_update_scene(patch=...)`: deep-merge any scene field (for example `{"flow_spec": {"camera_mode": "static"}}` or new `zoom_regions`), validated before saving; managed fields are protected and unknown fields are named in the error.
- `demo_preview_frame` previews video clip and web recording scenes through the same trim/zoom/speed filter as the render, and by default synthesizes the narration once so preview timing matches the render (the audio is reused). It also reports `scene_duration_sec`.
- `speed_mode="fit"` on video clips retimes the clip (0.25×–4×) to the narration length.
- `insert_at` and `transcript_path` on `demo_add_video_clip_scene` for prepending or appending scenes around a finished video that keeps its own voice-over, with matching subtitles.
- `background_path` / `background_dim` on title, summary, and flow scenes: an image (CSS cover) or a looping video (composited under a transparent capture), dimmed toward the theme background.
- `badge_case` (`auto`, `upper`, `as_typed`) on title and summary scenes.
- Node subtitles in flow diagrams are larger and scaled with the labels so they stay at least 2% of the frame height on screen.

### Changed

- `RENDERER_VERSION` is `10`: scene clips cached by earlier versions re-render once, so the template fixes and header changes in this release reach existing projects.
- `demo_contact_sheet` grabs its frames in a temporary folder instead of leaving a `<name>-sheet-frames` folder in `out/`.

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
