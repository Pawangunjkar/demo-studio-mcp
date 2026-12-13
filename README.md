# 🎬 Demo Studio MCP Server

> A Python **Model Context Protocol (MCP)** server (official `mcp` 2.x SDK) that turns a structured JSON storyboard into a narrated MP4 software demo video — combining animated architecture flow diagrams, annotated screenshots, scripted web recordings, text-to-speech voiceover, and SRT/VTT captions via FFmpeg.

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![MCP Protocol](https://img.shields.io/badge/protocol-MCP-green.svg)](https://modelcontextprotocol.io/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## 📋 Table of Contents

- [Overview](#-overview)
- [Key Features](#-key-features)
- [How It Works](#-how-it-works)
- [Project Layout](#-project-layout)
- [Prerequisites](#-prerequisites)
- [Installation & Setup](#-installation--setup)
- [Configuring Your AI Client](#-configuring-your-ai-client)
- [Environment Variables](#-environment-variables)
- [Complete Tool Reference (48 tools)](#-complete-tool-reference-48-tools)
- [Plugin API](#-plugin-api)
- [MCP Prompts & Resources](#-mcp-prompts--resources)
- [Example Workflow](#-example-workflow)
- [Security Best Practices](#-security-best-practices)
- [Troubleshooting](#-troubleshooting)
- [Development & Tests](#-development--tests)
- [Author & License](#-author--license)

---

## 🌐 Overview

Instead of recording raw desktop screens, **Demo Studio MCP Server** builds software walkthroughs programmatically from a storyboard (`project.json`). An AI assistant creates a project, adds scenes, previews individual frames, and runs a render job to produce a finished `.mp4` and `.srt` (plus optional `.vtt`).

- **Voice-led demos by default:** Narration timing drives scene durations. Subtitles are always written to an `.srt` sidecar file and are **not** burned into the video unless `burn_subtitles=true`.
- **Zero paid keys required:** `edge-tts` is the default narration engine; OpenAI and ElevenLabs TTS are optional when you provide an API key.
- **Incremental scene cache:** Every scene is hashed (`content_hash`) from its inputs, theme, settings, audio, and `RENDERER_VERSION` — re-rendering skips unchanged scenes.
- **Local stdio or HTTP:** Use `stdio` for local IDEs (files read directly from your disk), or `streamable-http` / `sse` for containerized deployments. *(Note: HTTP mode reads/writes paths on the server's filesystem; there is no file upload endpoint.)*

---

## ✨ Key Features

| Feature | Details |
|---|---|
| **Animated Flow Diagrams** | Pure-Python rank layout + barycenter crossing minimization + cubic Bezier edges, paired with Chromium frame capture: browser-measured node cards, frame-proportional gaps, edge-label chips, glowing packets, pulsing active halos, short step pills, and `guided` (overview → step focus → overview) or `static` camera modes. |
| **Annotated Screenshots** | Optional macOS or browser window chrome, smooth Ken Burns pan/zoom, spotlight dimming around highlighted regions with accent outlines, and callout badges. |
| **Scripted Web Walkthroughs** | Playwright browser automation (`goto`, `click`, `fill`, `press`, `scroll`, `hover`, `wait`, `wait_for`) with a visible animated cursor overlay. |
| **Video Clips & Slides** | Trim, speed-adjust (`0.25x`–`4x`), and zoom existing `.mp4`/`.mov`/`.webm`/`.mkv` clips (holding the final frame if narration runs longer), plus themed `title` and animated `summary` bullet/card slides. |
| **PowerPoint (.pptx) Export** | Pure-Python 16:9 OOXML presentation generator (`demo_export_presentation`) that turns any storyboard into a themed deck with an optional agenda slide, `overview` or `step_by_step` flow slides, screenshot/video visuals, and narration in Speaker Notes. |
| **TTS & Punctuation-Safe Captions** | Word-level alignment (`edge-tts` WordBoundary events or duration estimation) with `align_words_to_script` restoring script punctuation; writes SRT/VTT sidecars and optional lower-third or word-highlight ASS burned subtitles. |
| **FFmpeg Composition** | Normalizes clips to target resolution/fps, joins with `xfade`/`acrossfade` transitions or concat demuxer, applies loudness normalization (`loudnorm` with digital-silence guard) and optional background-music ducking, and cleans temporary work files from `scenes/_compose/` after writing deliverables to `out/`. |
| **Themes, Backdrops & Flow Styles** | 25 built-in themes, thousands more generated from any colour (`gen-2563eb-dark-triadic-aurora`) or mood (`mood-calm`), and custom JSON themes an LLM can create with `demo_create_theme`. 13 canvas backdrops (aurora, mesh, waves, particles, bokeh, blueprint, …), per-scene backdrop overrides, and flow-diagram styles (node shape/fill/border, straight/elbow/bezier edges, dashed or marching lines, packet shape) in six directions including `radial`. |
| **Background Jobs & Previews** | Asynchronous `JobManager` worker threads with progress percentages, cancellation support, and single-frame `demo_preview_frame` inspection before rendering. |

---

## ⚙️ How It Works

```text
AI Client (Cursor, Claude, Antigravity, VS Code, Windsurf)
        │
        │  MCP (stdio by default, or streamable-http / sse)
        ▼
demo_studio_mcp.server (MCPServer — 48 tools, 4 prompts, 3 resources, /health)
        ├── ProjectStore (project_store.py, models.py)
        │     ├── Stores storyboard in <project>/project.json (atomic writes)
        │     ├── Copies external media into <project>/assets/
        │     └── Computes per-scene SHA-256 content_hash for cache reuse
        ├── Narration & Captions (tts_engine.py, subtitles.py)
        │     ├── Synthesizes audio (edge-tts / OpenAI / ElevenLabs) + word timings
        │     └── Restores punctuation, builds SRT/VTT cues & ASS karaoke/lower-third
        ├── Scene Renderers & PPTX Exporter
        │     ├── flow_layout.py + flow_renderer.py -> Chromium + seekTo() -> MP4 / PNG
        │     ├── summary_slide.html.j2 + screenshot_animator.py -> Chromium + seekTo() -> MP4 / PNG
        │     ├── web_recorder.py -> Playwright actions + cursor_overlay.js -> WebM
        │     ├── ffmpeg_composer.py -> video clip trim / speed / zoom / tpad hold
        │     └── pptx_exporter.py -> themed 16:9 PowerPoint (.pptx) with Speaker Notes
        └── JobManager + FFmpeg Composition (render_jobs.py, render_tools.py)
              ├── Renders/reuses cached scene clips in <project>/scenes/<hash>.mp4
              ├── Composes transitions, loudnorm/ducking & optional captions in scenes/_compose/<id>/
              └── Writes final MP4 + SRT (+ optional VTT) to <project>/out/ and removes _compose/
```

1. **Create & Populate:** Call `demo_create_project`, then add title, flow diagram, screenshot, web recording, or video clip scenes. Input assets are copied inside the project folder so renders stay self-contained.
2. **Preview First:** Call `demo_preview_frame` at any timestamp to inspect a PNG of a scene (and adjust layout, highlights, or camera mode) before running a full video encode.
3. **Render & Cache:** `demo_render_project` runs in a background worker (`async_mode=true` by default). Each scene checks `scenes/<content_hash>.mp4`; unchanged scenes are skipped on subsequent renders.
4. **Clean Deliverables:** FFmpeg normalizes streams, applies `xfade` transitions and audio mastering inside `scenes/_compose/<render_id>/`, writes `<slug>-<render_id>.mp4` and `.srt` to `out/`, and removes the `_compose` work folder on success (or preserves it with `compose.log` if composition fails).

---

## 📁 Project Layout

```text
demo-studio-mcp/
├── src/demo_studio_mcp/
│   ├── __init__.py              # Package metadata
│   ├── __main__.py              # `python -m demo_studio_mcp` entry point
│   ├── server.py                # MCPServer setup, Category 1-2 tools, /health, CLI transport
│   ├── plugins.py               # Entry-point plugin loader (`demo_studio_mcp.plugins`)
│   ├── models.py                # Pydantic storyboard/scene/theme models & RENDERER_VERSION
│   ├── themes.py                # Theme presets, colour generator, custom theme library, CSS variables
│   ├── theme_tools.py           # List/create/preview/delete theme tools
│   ├── project_store.py         # Project CRUD, atomic JSON writes, asset copy, content hashing
│   ├── scene_tools.py           # Title, screenshot, reorder, and delete scene tools
│   ├── flow_tools.py            # FlowSpec validation and flow diagram scene tool
│   ├── flow_layout.py           # Graph ranking, cycle breaking, barycenter ordering, Bezier edges
│   ├── flow_renderer.py         # Deterministic Chromium frame capture & PNG preview
│   ├── screenshot_animator.py   # Annotated screenshot HTML rendering
│   ├── web_recorder.py          # Playwright scripted recording with cursor overlay
│   ├── recording_tools.py       # Web recording, video clip, and audio/transcript import tools
│   ├── tts_engine.py            # edge-tts, OpenAI, and ElevenLabs TTS providers
│   ├── subtitles.py             # Word alignment, SRT/VTT generation, ASS burned captions
│   ├── ffmpeg_composer.py       # FFmpeg filter graph builders (xfade, loudnorm, duck, captions)
│   ├── render_jobs.py           # Background render job queue, state persistence, cancellation
│   ├── render_tools.py          # Preview, render, status, cancel, and PPTX export tools
│   ├── pptx_exporter.py         # Pure-Python 16:9 OOXML PowerPoint presentation builder
│   ├── prompts_resources.py     # MCP resources (demo://*) and planning prompts
│   ├── credential_store.py      # Optional API key storage in cache dir
│   ├── binaries.py              # ffmpeg/ffprobe/Chromium discovery & stderr duration parsing
│   └── templates/               # Jinja2 HTML/SVG templates, cursor overlay JS, deterministic tween timeline
├── examples/
│   └── build_sample_demo.py     # End-to-end 1080p sample storyboard + cache-hit check
├── tests/                       # 168 unittest tests (unit, stdio, FFmpeg, Playwright, PPTX, plugins, enterprise TLS)
├── pyproject.toml               # Hatchling build config + `demo-studio-mcp` console script + ruff T20
├── Dockerfile                   # Streamable HTTP container with FFmpeg + Chromium
├── mcpize.yaml                  # Hosted HTTP runtime config
└── smithery.yaml                # Smithery stdio config
```

---

## 📦 Prerequisites

- **Python 3.10+**
- **[uv](https://docs.astral.sh/uv/)**
- **FFmpeg** on `PATH` (or automatically resolved from the bundled `imageio-ffmpeg` dependency)
- **Playwright Chromium:** `uv run playwright install chromium`

`ffprobe` is optional — if absent, media durations are parsed from `ffmpeg -i` stderr.

---

## 📥 Installation & Setup

### Run directly with `uvx`

```bash
uvx --from git+https://github.com/Pawangunjkar/demo-studio-mcp demo-studio-mcp
```

### Clone and install locally

```bash
git clone https://github.com/Pawangunjkar/demo-studio-mcp.git
cd demo-studio-mcp
uv sync
uv run playwright install chromium
uv run demo-studio-mcp
```

Optional extras: `uv sync --extra yaml` for YAML storyboards, `uv sync --extra verify` for transcript checks in `demo_verify_render` (faster-whisper).

> **Windows App Control note:** On Windows machines with Smart App Control, `uv.lock` pins `pydantic==2.13.5` and `pydantic-core==2.46.5` (and keeps `mcp>=2.3,<3`). Run `uv sync --locked` (or use the locked versions) rather than upgrading native wheels unnecessarily. See [DECISIONS.md](DECISIONS.md).

---

## ⚙️ Configuring Your AI Client

### Cursor (`.cursor/mcp.json`)

```json
{
  "mcpServers": {
    "demo-studio": {
      "command": "uv",
      "args": ["run", "--frozen", "--directory", "/absolute/path/to/demo-studio-mcp", "demo-studio-mcp"]
    }
  }
}
```

### Claude Code

```bash
claude mcp add demo-studio -- uv run --frozen --directory /absolute/path/to/demo-studio-mcp demo-studio-mcp
```

### Claude Desktop / Antigravity / VS Code (Continue/Cline) / Windsurf

```json
{
  "mcpServers": {
    "demo-studio": {
      "command": "uv",
      "args": ["run", "--frozen", "--directory", "/absolute/path/to/demo-studio-mcp", "demo-studio-mcp"]
    }
  }
}
```

**Offline / enterprise startup alternative (skip `uv` on every start):**

Point your MCP client directly at the virtual environment's Python interpreter so startup never contacts PyPI or checks `uv.lock`:

```json
{
  "mcpServers": {
    "demo-studio": {
      "command": "C:\\AI_Workspaces\\Anti_Workspace\\demo-studio-mcp\\.venv\\Scripts\\python.exe",
      "args": ["-m", "demo_studio_mcp"]
    }
  }
}
```

*(On macOS/Linux use `/absolute/path/to/demo-studio-mcp/.venv/bin/python`.)*

On Windows, use a path like `C:\\AI_Workspaces\\Anti_Workspace\\demo-studio-mcp`.

---

## 🔧 Environment Variables

All settings are optional — see [`.env.example`](.env.example).

| Variable | Default | Purpose |
|---|---|---|
| `DEMO_STUDIO_HOME` | `~/demo-studio` | Projects, scene caches, logs, and job files. |
| `DEMO_STUDIO_CACHE_DIR` | `~/.demo-studio-mcp-cache` | Optional TTS credential store and voice cache. |
| `DEMO_STUDIO_FFMPEG` | discovered, then `imageio-ffmpeg` | Custom `ffmpeg` binary path. |
| `DEMO_STUDIO_FFPROBE` | `ffprobe` on `PATH` | Custom `ffprobe` path (falls back to `ffmpeg -i`). |
| `DEMO_STUDIO_BROWSER_CHANNEL` | `auto` | `auto` (Playwright Chromium, then Chrome/Edge fallback), `chromium`, `chrome`, or `msedge`. Set `chrome`/`msedge` if Chromium downloads are blocked. |
| `DEMO_STUDIO_RENDER_WORKERS` | `1` | Maximum concurrent renders per server process, for both async jobs and `async_mode=false` renders. |
| `DEMO_STUDIO_SCENE_WORKERS` | CPU cores ÷ 4 (1–3) | Scenes rendered in parallel inside one render (1–8). Lower it on small machines. |
| `DEMO_STUDIO_THEMES_DIR` | unset | Extra folder of shared `*.json` themes (read-only); new themes are saved to `DEMO_STUDIO_HOME/themes`. |
| `DEMO_STUDIO_ALLOW_FILE_URLS` | unset | Set to `1` to allow `file://` URLs in `demo_record_web_clip`. |
| `OPENAI_API_KEY` | unset | Optional OpenAI TTS key. |
| `ELEVENLABS_API_KEY` | unset | Optional ElevenLabs TTS key. |
| `MCP_TRANSPORT` | `stdio` | `stdio`, `sse`, or `streamable-http` (`http` aliases `streamable-http`; `--http` flag also works). |
| `HOST` / `PORT` | `0.0.0.0` / `8080` | Bind address and port in HTTP mode. |

---

## 🧰 Complete Tool Reference (48 tools)

All tools return plain text prefixed with `✅`, `⚠️`, or `❌` (with a fenced JSON block when structured data is returned) and never raise unhandled exceptions to the MCP client.

### Category 1: Environment & TTS Setup (3)

| Tool | Parameters | Description |
|---|---|---|
| `demo_check_environment` | *(none)* | Checks Python, ffmpeg, ffprobe, Playwright Chromium, `edge-tts`, and writable data root. |
| `demo_set_tts_credentials` | `provider`, `api_key`, `save_to_cache` | Configures `openai` or `elevenlabs` key in memory (and optionally `credentials.json`). Never echoes keys. |
| `demo_list_voices` | `provider`, `language` | Lists available voices for `edge`, `openai`, or `elevenlabs`. |

### Category 2: Projects (5)

| Tool | Parameters | Description |
|---|---|---|
| `demo_create_project` | `name`, `output_dir?`, `theme`, `aspect_ratio`, `resolution?`, `fps` | Creates a project with any theme (built-in, `gen-…`, `mood-…`, or custom; see Category 8), `16:9`, `9:16`, or `1:1`, at `24`/`30`/`60` fps. |
| `demo_list_projects` | *(none)* | Lists project IDs, names, scene counts, and timestamps. |
| `demo_get_project` | `project_id` | Returns settings, scene cache status table, and full project JSON. |
| `demo_update_project_settings` | `project_id`, `theme?`, `primary_color?`, `accent_color?`, `text_color?`, `background_color?`, `font_family?`, `backdrop?`, `flow_style?`, `default_voice?`, `fps?`, `transition_type?`, `transition_sec?`, `scene_padding_before_sec?`, `scene_padding_after_sec?`, `min_scene_duration_sec?`, `narration_mode?`, `line_gap_sec?`, `pronunciations?`, `voice_rate?`, `voice_pitch?`, `voice_volume?`, `kicker?`, `logo_path?`, `logo_position?`, `logo_size?`, `logo_opacity?`, `logo_corner?` | Changes theme, brand colours (hex/rgb), font, project-wide backdrop and flow style, voice and prosody, fps, transition, padding, the narration clock (`scene` or per-sentence `lines`), the pronunciation dictionary, the slide header kicker, and the brand logo. A theme change clears colour overrides unless colours are passed too; `'theme'` resets a single override. Affected scenes re-render. |
| `demo_delete_project` | `project_id`, `confirm` | Dry-run preview unless `confirm=true`. |

### Category 3: Title, Summary & Screenshot Scenes (3)

| Tool | Parameters | Description |
|---|---|---|
| `demo_add_title_scene` | `project_id`, `title`, `subtitle?`, `narration_script?`, `badge_text?`, `style`, `duration_sec?`, `badge_case?`, `background_path?`, `background_dim?` | Appends an `intro`, `section`, or `outro` title card, optionally over a dimmed background image or looping video. |
| `demo_add_summary_slide` | `project_id`, `title`, `bullets`, `subtitle?`, `badge_text?`, `layout`, `narration_script?`, `duration_sec?`, `badge_case?`, `background_path?`, `background_dim?` | Appends an animated `list` or `cards` bullet slide (1–8 items) for both video renders and `.pptx` decks. |

`badge_case` is `auto` (default: uppercases plain words but keeps deliberate mixed case such as `cloudOS` or `iPhone`), `upper`, or `as_typed`.
| `demo_add_screenshot_scene` | `project_id`, `image_path`, `narration_script?`, `zoom_target?`, `highlights?`, `callouts?`, `window_frame`, `ken_burns` | Copies image into `assets/` and adds browser/macOS chrome, spotlights, callouts, and Ken Burns motion. |

### Category 4: Flow Diagrams (2)

| Tool | Parameters | Description |
|---|---|---|
| `demo_validate_flow_spec` | `flow_spec` | Validates FlowSpec JSON without saving; returns errors, warnings, and layout summary. |
| `demo_add_flow_diagram_scene` | `project_id`, `title`, `flow_spec`, `narration_script?`, `theme?`, `background_path?`, `background_dim?` | Adds an animated flow diagram scene (`steps` can align to `{"sentence": n}` or `{"time_sec": t}`). |

Built-in node icons: `browser`, `gateway`, `server`, `database`, `queue`, `cloud`, `user`, `lock`, `cache`, `function`, `generic`. Unknown icons fall back to `generic` with a warning; `> 8` nodes warns; `> 12` nodes errors. `camera_mode` supports `"guided"` (default: overview → step focus → overview) or `"static"` (the whole diagram stays framed for the full scene). Node labels and subtitles are scaled up when needed so they stay readable on screen (subtitles at least 2% of the frame height).

### Category 5: Web Recording, Video Clips & Audio (3)

| Tool | Parameters | Description |
|---|---|---|
| `demo_record_web_clip` | `project_id`, `url`, `actions`, `viewport?`, `narration_script?` | Records Playwright actions (`goto`, `click`, `fill`, `press`, `scroll`, `hover`, `wait`, `wait_for`) with a visible cursor; `password` selectors are redacted in logs. |
| `demo_add_video_clip_scene` | `project_id`, `video_path`, `start_sec?`, `end_sec?`, `speed`, `narration_script?`, `mute_original_audio`, `zoom_regions?`, `speed_mode?`, `insert_at?`, `transcript_path?`, `original_audio_volume?`, `audio_fade_out_sec?` | Imports `.mp4`/`.mov`/`.webm`/`.mkv`, trims, retimes, and zooms. The scene lasts as long as the clip at its speed (or the narration, if longer). |

Video clip details:

- **Length:** clip length ÷ speed, or the narration length if that is longer; a short clip holds its last frame. `speed_mode="fit"` retimes the clip (0.25×–4×) to last exactly as long as its narration, so no speed maths is needed.
- **Audio:** `mute_original_audio=false` keeps the clip's own sound for the whole scene; narration, when present, plays over it with the original ducked underneath. `original_audio_volume` (0–2) and `audio_fade_out_sec` set its level and end fade, e.g. a music intro at 0.55 fading over 0.6 s.
- **Zoom regions:** `[{start_sec, end_sec, x, y, w, h}]`, timed in seconds of the trimmed clip (before speed) in source pixels. Any rectangle works: it is grown to the output aspect ratio around its centre and kept inside the picture. Regions must not overlap.
- **Prepend/append around a finished video:** add it with `mute_original_audio=false`, no `narration_script`, and `transcript_path` set to its SRT so subtitles match; `insert_at=0` puts it first.
| `demo_import_audio_or_transcript` | `project_id`, `scene_id?`, `audio_path?`, `transcript_path?` | Imports custom audio and/or SRT/VTT timings (preserving exact imported cue times). |

### Category 6: Storyboard Editing (3)

| Tool | Parameters | Description |
|---|---|---|
| `demo_update_scene` | `project_id`, `scene_id`, `title?`, `subtitle?`, `narration_script?`, `duration_sec?`, `patch?` | Edits any scene field. `patch` is a JSON object deep-merged into the scene (lists replace, `null` clears), e.g. `{"flow_spec": {"camera_mode": "static"}}`. Validated before saving; narration changes reset cached audio. |
| `demo_reorder_scenes` | `project_id`, `ordered_scene_ids` | Reorders every scene ID in the storyboard. |
| `demo_delete_scene` | `project_id`, `scene_id`, `confirm` | Dry-run description unless `confirm=true`. |

### Category 7: Preview, Render & Presentation Export (5)

| Tool | Parameters | Description |
|---|---|---|
| `demo_preview_frame` | `project_id`, `scene_id`, `timestamp_sec`, `burn_subtitles?`, `synthesize_narration?` | Renders one PNG frame of any scene type at `timestamp_sec`; video clips and web recordings go through the same trim/zoom/speed filter as the render. By default narration is synthesized once (and reused by the render) so timing matches the final video. |
| `demo_render_project` | `project_id`, `voice?`, `tts_provider`, `bg_music_path?`, `music_volume`, `music_start_sec?`, `burn_subtitles`, `caption_style`, `transition_type`, `async_mode`, `write_vtt?`, `overwrite`, `draft?` | Renders storyboard (default: `burn_subtitles=false`, `async_mode=true`, transition from the project settings) plus an SRT and a `timeline.json`. `transition_type` overrides the project transition for this render; scenes with their own `transition_in` keep it. `draft=true` is a fast half-resolution check render. `bg_music_path="builtin:ambient"` adds a generated soft pad (no file needed); music fades in and out, is ducked under the voice, and by default enters just before the end of an opening clip that has its own sound. |
| `demo_get_render_status` | `job_id` | Returns state, stage, progress percent, output paths, and `log_path`. A job waiting behind another render shows `stage: waiting_for_slot`, its `queue_position`, and which render it is `waiting_behind`. |
| `demo_cancel_render` | `job_id` | Signals cancellation (checked between scenes and every 10 frames). |
| `demo_export_presentation` | `project_id`, `flow_mode`, `include_agenda`, `include_notes`, `render_visuals`, `output_path?` | Exports a themed 16:9 PowerPoint (`.pptx`) deck with `overview` or `step_by_step` flows, optional agenda slide, and Speaker Notes. |

### Category 8: Themes (5)

| Tool | Parameters | Description |
|---|---|---|
| `demo_list_themes` | `query?`, `mode?` | Lists built-in and custom themes (filter by text or `dark`/`light`) and explains the `gen-…` / `mood-…` generators. |
| `demo_create_theme` | `name`, `extends?`, `base_color?`, `mode?`, `mood?`, `harmony?`, `palette?`, `backdrop?`, `node_style?`, `edge_style?`, `packet_style?`, `font?`, `heading_font?`, `title_layout?`, `corner_radius?`, `label?`, `description?`, `overwrite?` | Saves a reusable JSON theme. Start from a theme, a colour, or a mood, then override any part. Low-contrast palettes return warnings. |
| `demo_preview_theme` | `theme`, `kind`, `at_sec?` | Renders a 1280×720 PNG of the theme on a `title`, `summary`, or `flow` sample scene. |
| `demo_delete_theme` | `name`, `confirm` | Deletes a custom theme (dry run unless `confirm=true`; lists projects that still use it). |
| `demo_set_project_theme` | `project_id`, `theme_path?` or `theme_json?`, `name?`, `overwrite?`, `keep_brand?` | Loads a brand theme file (full theme format or the simple brand format: colors, gradients, fonts, card, background, header kicker/chapter chip, status colours), saves it to the library, and makes it the project theme in one call. |

Theme names:

- **Built-in (31):** `saas-dark`, `saas-light`, `terminal`, `minimal`, `midnight-aurora`, `ocean`, `sunset`, `forest`, `neon-cyber`, `blueprint`, `paper`, `nord`, `dracula`, `solarized-dark`, `solarized-light`, `github-dark`, `github-light`, `corporate`, `glass`, `mono-light`, `high-contrast`, `pastel`, `royal`, `ember`, `matrix`, and the slide presets `telecom-ai`, `executive-light`, `telco-blue`, `neon-dark`, `minimal-mono`, `corporate-gradient` (glass cards, gradient titles, chapter chips).
- **Generated:** `gen-<rrggbb>[-dark|-light][-<harmony>][-<backdrop>]`, where harmony is `complementary`, `analogous`, `triadic`, `split`, or `mono`; and `mood-<mood>[-dark|-light]` (`calm`, `energetic`, `luxury`, `playful`, `technical`, …). Colours are nudged to meet WCAG text contrast.
- **Custom:** anything saved by `demo_create_theme`, plus JSON files in `DEMO_STUDIO_THEMES_DIR`.

Per-scene looks: `theme_override` and `backdrop` on title, summary, and flow scenes; `layout` (`center`, `left`, `split`) on title cards; `flow_spec.layout` (`left_to_right`, `right_to_left`, `top_to_bottom`, `bottom_to_top`, `radial`, `auto`) and `flow_spec.style` (`node`, `edge`, `packet`) on flow diagrams.

### Category 9: Slide Templates (14)

Executive-style slides on a 1920-wide stage (scaled to the output), sharing one kit: glass cards with glow, pills, icon tiles, gradient text, glow dots, speech bubbles, and an app window. Slide headers get a chapter chip (`chapter="auto"` numbers them; consecutive slides with the same title share a number) and the project kicker. Every add tool takes `insert_at` and `extra` (any other scene field as JSON).

| Tool | Parameters | Description |
|---|---|---|
| `demo_add_hero_scene` | `project_id`, `title`, `title_line2?`, `kicker?`, `subtitle?`, `chips?`, `badge?`, `footer?`, `align`, `background_path?`, `video_start_sec`, `video_end_sec?`, `fade_out_sec`, `logo_path?`, `show_logo`, `narration_lines?` | Opening (`left`) or closing (`center`) card over a darkened image or video range stretched to the scene, with the project logo (or `logo_path`) above the kicker. |
| `demo_add_demo_split_scene` | `project_id`, `title`, `video_path`, `segments`, `cards`, `window_label?`, `window_status?`, `window_side`, `crossfade_sec`, `narration_lines?` | Screen recording in an app window (cropped segments, crossfaded) beside key-message cards; segment *k* and card *k* switch on sentence *k*. A segment `focus` (`box` in source pixels, `at_frac`, `zoom_max`) plays the footage in the first part of its slot, then freezes, zooms into the box, and outlines it in the card's colour. |
| `demo_add_story_scene` | `project_id`, `title`, `cards`, `links?`, `steps?`, `bubbles?`, `counters?`, `banner?`, `zoom?`, `narration_lines?` | Story diagram: cards joined by request/response lanes, packets and bursts with counters, thinking dots, speech bubbles, and a takeaway banner, all on sentence anchors. `zoom` moves the camera into one card and opens a detail panel beside it. |
| `demo_add_timeline_scene` | `project_id`, `title`, `milestones`, `today?`, `today_label`, `narration_lines?` | Roadmap line with a TODAY marker, status pills, and milestone cards that pulse as they are named. |
| `demo_add_process_kpi_scene` | `project_id`, `title`, `steps?`, `stats?`, `footnote?`, `narration_lines?` | Process steps with flowing arrows, plus count-up KPI tiles with optional unit blocks. |
| `demo_add_tiles_scene` | `project_id`, `title`, `tiles`, `columns?`, `narration_lines?` | Value slide: 2-6 icon tiles in a grid; each lights up (glow and top bar) as it is narrated while the others dim. The last `len(tiles)` lines light them, so earlier lines can introduce the slide. |
| `demo_add_bullets_scene` | `project_id`, `title`, `items`, `style`, `image_path?`, `image_side`, `dim_previous`, `narration_lines?` | Key points (agenda, features, takeaways) that come in one by one: an icon or dot list, a numbered list, or a grid of cards, optionally beside a picture. |
| `demo_add_compare_scene` | `project_id`, `title`, `columns`, `rows`, `highlight?`, `narration_lines?` | Before/after, us vs them, or plan A/B/C: 2-3 columns, rows revealed per sentence; `"yes"`/`"no"`/`"partial"` cells draw check, cross, and half marks; the `highlight` column glows at the end. |
| `demo_add_chart_scene` | `project_id`, `title`, `points`, `kind`, `unit`, `unit_position`, `decimals`, `highlight?`, `caption?`, `max_value?`, `narration_lines?` | Animated `column`, `bar`, `line`, or `donut` chart: values grow and count up point by point with the narration; the highlighted point glows while the others dim; an optional takeaway pill. |
| `demo_add_quote_scene` | `project_id`, `title`, `quote`, `author?`, `role?`, `image_path?`, `emphasis?`, `narration_lines?` | Testimonial: the words light up in reading order with the narration, emphasised phrases in the theme gradient, then the author (with avatar or logo). |
| `demo_add_code_scene` | `project_id`, `title`, `code`, `language`, `file_name?`, `typing`, `typing_sec?`, `steps?`, `narration_lines?` | Code walkthrough in an editor window: syntax-highlighted code types in, then steps highlight lines (the rest dims) with a note beside the code. Up to 22 lines. |
| `demo_add_multi_clip_scene` | `project_id`, `title`, `video_path`, `segments`, `crossfade_sec`, `narration_lines?`, `duration_sec?` | Several cropped pieces of one or more recordings as one full-frame scene, cut on sentence anchors. |
| `demo_add_scene` | `project_id`, `scene`, `insert_at?` | Adds any scene type from one JSON object. |
| `demo_duplicate_scene` | `project_id`, `scene_id`, `insert_at?`, `patch?` | Copies a scene under a new id (right after the original by default), optionally patching fields. |

**Narration clock.** With `narration_mode="lines"` (or `narration_lines` on a scene) every sentence is synthesized on its own, trimmed of silence, cached by voice and text, and placed at `lead + previous lines + gap`. Anchors `{"sentence": k, "frac": f, "offset_sec": s}` or `{"time_sec": t}` drive every animation, so the picture follows the voice exactly. Scenes take `lead_sec`, `gap_sec`, `tail_sec`, `voice_rate`, `voice_pitch`, and `voice_volume`; the project `pronunciations` map (`{"API": "A P I"}`) is applied before TTS.

**Layout checks.** `demo_preview_frame` reports `layout:` notes for slide scenes: text overflowing its box, overlapping cards, text under 15 px on the 1920 stage, and text leaving the frame.

**Portrait and square.** The bullets, compare, chart, quote, and code slides lay out on a narrower stage scaled up for `9:16` (×1.5) and `1:1` (×1.25), and stack side-by-side parts (picture, donut legend, code notes) vertically, so vertical videos stay readable. Without anchors their items follow the last narration lines, or spread over the slide when there are fewer lines than items; a short narration gets enough time for every item to land.

**Transitions.** `transition_type` (project setting or per render) takes any of 44 ffmpeg `xfade` transitions: `fade`, `fadeblack`, `fadewhite`, `dissolve`, `zoomin`, `hblur`, `pixelize`, `radial`, `wipe*`/`slide*`/`smooth*` (`left`, `right`, `up`, `down`), `circleopen`/`circleclose`, `vertopen`, `horzclose`, `diagtl`, `squeezeh`, … or `none`, plus aliases (`cut`, `zoom`, `blur`, `push`, `iris`). Any scene can override the transition into it with `{"transition_in": "circleopen", "transition_sec": 0.8}` in `extra` or a `demo_update_scene` patch; changing it only recomposes the video.

**Story zoom.** A story scene can take `{"zoom": {"card": "core", "tag": "INSIDE", "heading": "What the core does", "items": [{"title": "Reads the bill", "icon": "doc"}, ...]}}`: the camera moves into that card while the rest of the diagram dims, and up to four detail items appear one at a time in a panel beside it, each lit while it is spoken. By default the zoom starts on the line before the last `len(items)` lines and each item takes one of those lines; `at` and per-item `at` anchors override that, `out_at` zooms back out, `side` (`auto`, `left`, `right`) picks the panel side, and `scale` (1.1–2.5) sets the zoom, capped so the card fits beside the panel.

**Brand logo.** `demo_update_project_settings(logo_path="C:/brand/logo.png")` puts a PNG, JPG, or WebP logo in a corner of the whole video (`logo_position`, default `bottom-right`; `logo_size` as a share of the video height; `logo_opacity`) and large above the kicker on hero cards, where the corner logo steps aside. It covers every scene type, including screen recordings, because it is added when the video is composed. A top-corner logo makes room in slide headers. A scene can set `corner_logo` (`false` hides it, `true` shows it on a hero card too), a hero card can use its own `logo_path` or `show_logo=false`, and `logo_corner=false` keeps the logo on hero cards only.

**Icons.** Cards, tiles, and list items take any of 61 icon names (`user`, `bolt`, `shield`, `chart`, `rocket`, `puzzle`, `trophy`, `brain`, `terminal`, …) or aliases such as `ai`, `integration`, `security`, `growth`, `delivery`; unknown names are reported when the scene is added.

### Category 10: Storyboards and recipes (3)

| Tool | Parameters | Description |
|---|---|---|
| `demo_list_scene_types` | `scene_type?`, `recipe?` | Lists every scene type (what it is for, the tool that adds it) and every recipe. `scene_type` adds its fields, read from the models, and a ready example scene; `recipe` returns a complete starter storyboard. |
| `demo_export_storyboard` | `project_id`, `path?`, `format?` | Writes settings and every scene as editable JSON or YAML (YAML needs the `yaml` extra). Managed fields are left out and paths are absolute. |
| `demo_import_storyboard` | `project_id`, `storyboard`, `mode`, `apply_settings`, `insert_at?`, `confirm` | Builds or extends a storyboard from a file, text, or `recipe:<name>`. Every scene is validated before anything is saved; `mode="replace"` needs `confirm=true`. |

**Recipes.** `demo_import_storyboard(project_id, storyboard="recipe:product_demo")` builds a complete starter video in one call, with a suggested theme and transition. Then rewrite titles and narration with `demo_update_scene` and add your screenshots or recordings where the recipe says. Recipes: `product_demo`, `exec_update`, `tutorial`, `launch`, `explainer`, `data_report`, `release_notes`, and `case_study`. They use only slide and diagram scenes, so they render without any media files.

### Category 11: Review (2)

| Tool | Parameters | Description |
|---|---|---|
| `demo_contact_sheet` | `project_id`, `mp4_path?`, `frames`, `columns`, `thumb_width` | One PNG of labelled thumbnails (one per scene, two for long scenes) from the newest render. |
| `demo_verify_render` | `project_id`, `mp4_path?`, `transcribe?`, `whisper_model?` | Checks length against the timeline, black frames, and narration lines that came out silent; with `transcribe=true` (the `verify` extra, faster-whisper) also compares each line with what is heard. |

Every render writes `<name>.timeline.json` next to the MP4: each scene's start, length, and narration lines with absolute times. `demo_render_project(draft=true)` renders a quick 960-wide, 15 fps check copy (`...-draft.mp4`) and keeps the synthesized narration for the full render. Background music is ducked under the voice with a sidechain compressor, and loudness is normalised once on the final mix.

---

## 🔌 Plugin API

Third-party packages can extend Demo Studio via the `demo_studio_mcp.plugins` entry-point group without modifying core files. Declare `[project.entry-points."demo_studio_mcp.plugins"]` in your plugin's `pyproject.toml` pointing to `my_plugin:register`:

```python
from pathlib import Path

def register(ctx) -> None:
    ctx.add_theme_dir(Path(__file__).parent / "themes")
    ctx.add_recipes({"my_recipe": {"title": "My Video", "scenes": [{"type": "title", "title": "Hi"}]}})
    ctx.add_music_bed("upbeat", lambda seconds, cache_dir: build_wav(seconds, cache_dir))

    @ctx.mcp.tool()
    def my_custom_tool(project_id: str) -> str:
        return f"Loaded {ctx.store.load(project_id).name}"
```

`ctx` exposes `mcp`, `store`, `jobs`, `add_theme_dir(path)`, `add_recipes(dict)`, and `add_music_bed(name, builder)`. Name clashes with built-in themes, recipes, or music beds are rejected; plugins that fail to load log one line to `stderr` while the server starts normally.

---

## 🧩 MCP Prompts & Resources

- **Prompts:**
  - `plan_demo_from_codebase(repo_path, audience, length_sec)` — guides an agent to map architecture and assemble a full storyboard.
  - `design_animated_flow(system_description)` — generates and validates a `FlowSpec` JSON object.
  - `plan_presentation_from_demo(project_id, audience)` — organizes summary slides, speaker notes, and `.pptx` export for leadership/engineering presentations.
  - `design_theme(brand, mood, audience)` — turns a brand or mood into a saved, previewed theme and applies it.
- **Resources:**
  - `demo://projects` — JSON list of projects under `DEMO_STUDIO_HOME`.
  - `demo://project/{project_id}/storyboard` — Markdown scene table and narration scripts.
  - `demo://presets/themes` — Every built-in and custom theme spec, plus the generator name syntax.

---

## 🎞️ Example Workflow

[`examples/build_sample_demo.py`](examples/build_sample_demo.py) builds and verifies a complete 1080p acceptance demo:

1. Creates a `1920x1080`, `30 fps`, `saas-dark` project (and generates `tests/fixtures/dashboard.png` if missing).
2. Adds an intro title (`Order Service Walkthrough`), a 4-node checkout flow diagram (`Web Client` → `API Gateway` → `Order Service` → `PostgreSQL`), a browser-framed screenshot with spotlight & callout, and an outro card.
3. Renders asynchronously with `burn_subtitles=false` and `transition_type="fade"`, polling `demo_get_render_status` every 2 seconds.
4. Verifies the output MP4 via `ffmpeg` (`1920x1080`, `30 fps`, 1 H.264 stream, 1 AAC stream) and `.srt` sidecar, exports QA frames into `examples/qa_frames/`, and renders a second time asserting `scenes_cached=4` and `scenes_rendered=0`.

```bash
uv run python examples/build_sample_demo.py
```

---

## 🔒 Security Best Practices

- Input images, videos, audio, and transcripts are copied into the project `assets/` folder before rendering.
- All project reads/writes stay confined to the project folder and `DEMO_STUDIO_HOME`.
- Only `http://` and `https://` URLs are allowed for `demo_record_web_clip` unless `DEMO_STUDIO_ALLOW_FILE_URLS=1`.
- `demo_set_tts_credentials` never echoes API keys back in tool responses.
- `fill` actions targeting `password` selectors are logged as `***`.
- Project deletion, scene deletion, and overwriting existing renders require explicit confirmation flags (`confirm=true` / `overwrite=true`).
- MCP `stdio` safety is enforced with `ruff` `T20` print checks on library/tool modules.

---

## 🛠️ Troubleshooting

| Symptom | What to do |
|---|---|
| FFmpeg not found | Install FFmpeg on `PATH`, let `imageio-ffmpeg` supply it, or set `DEMO_STUDIO_FFMPEG`. |
| Chromium missing | Run `uv run playwright install chromium`, or set `DEMO_STUDIO_BROWSER_CHANNEL=chrome` / `msedge` to use an installed browser (`auto` also falls back to Chrome/Edge). |
| `edge-tts` SSL / `CERTIFICATE_VERIFY_FAILED` | `truststore` loads the OS certificate store automatically. Ensure your corporate proxy/Zscaler root CA is trusted by the OS, or pass `tts_provider="openai"` / `"elevenlabs"`. |
| App Control blocks a DLL on Windows | Keep locked pins (`pydantic==2.13.5`, `pydantic-core==2.46.5`) and `mcp>=2.3,<3`. See [DECISIONS.md](DECISIONS.md). |
| `ffprobe` missing | Expected when not installed globally; durations are parsed from `ffmpeg -i` stderr. |
| HTTP mode cannot access local paths | Paths are resolved on the server filesystem; use `stdio` when assets are on your local machine. |
| Render stays `queued` | Another render holds the slot. `demo_get_render_status` shows `waiting_for_slot`, `queue_position`, and `waiting_behind`. Wait, cancel the other job, or raise `DEMO_STUDIO_RENDER_WORKERS`. |
| `async_mode=false` returns "render slot(s) are busy" | Synchronous renders now honor `DEMO_STUDIO_RENDER_WORKERS` too. Use `async_mode=true` to queue instead. |
| Two server processes share one `DEMO_STUDIO_HOME` | Supported: each job records its owner process, so a newly started server only marks jobs failed (`interrupted_by_restart`) when their owner process is gone. |

---

## 🧪 Development & Tests

```bash
uv run ruff check .
uv run python -m unittest discover -s tests -v
```

The test suite (**168 tests**) covers the theme engine (presets, generated and custom themes, contrast, every backdrop style, flow styles and directions, title layouts, theme previews), models, project store/caching, render job queueing and restart recovery, nested render progress, video clip timing, segment-based zoom regions and original-audio ducking, scene patches and project settings, previews of every scene type, background media, flow layout and readable node subtitles, subtitle punctuation alignment, orphan-free cue splitting & ASS/SRT/VTT round-trips, FFmpeg command builders, stdio JSON-RPC compliance, cancellation & web recording integration, Playwright visual/layout assertions, summary slides, `.pptx` presentation export, the `demo_studio_mcp.plugins` entry-point API, and enterprise TLS/browser fallback.

---

## 👤 Author & License

**Pawan Gunjkar** — pawangunjkar@gmail.com · [GitHub](https://github.com/Pawangunjkar)

MIT License — see [LICENSE](LICENSE).
