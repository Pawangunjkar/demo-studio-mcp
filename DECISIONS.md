# Decisions

Deviations from the build spec, and v1 → v2 translations. Newest notes are at the top of each section.

## Package layout

- All runtime Python modules and `templates/` live under `src/demo_studio_mcp/` using standard Hatchling package discovery (`packages = ["src/demo_studio_mcp"]`), replacing the initial flat-root `force-include` layout.

## Spacing pass

- Rank gaps are computed in the page from the frame: at least 12% of the frame, wide enough for the edge-label chip, and at most 28% unless the chip is wider. The row then spreads toward 80% of the frame.
- The overview zoom can go above 1, clamped to 0.5–1.6, so a short diagram fills the frame. Close-up zoom is that overview zoom times 1.25–1.5.
- Composition files are written under `scenes/_compose/<render_id>/` and deleted after the mp4 and srt are in `out/`. A failed compose keeps that folder and names it in the error.

## Polish pass

- Card width is measured in the page after `document.fonts.ready`, before `window.__ready`. Python still places ranks; the page replaces widths and spreads columns with a 60px gap at 1080p.
- Guided overview is a fit transform (everything centered, never zoomed past 1x, 8% margin when the diagram is larger than the frame). Static mode is the identity transform for the whole scene, which is what the visual test checks.
- Step zoom is 1.25x–1.5x. The opening hold is `max(0.8s, first step time)`. The last 1.2s eases back to the fit view.

## Environment

- `uv pip index versions mcp` is not a command in uv 0.11.28. Latest `mcp` was read from PyPI instead: **2.3.0** (highest 2.x; 2.0.0 through 2.3.0 exist). Dependency stays `mcp[cli]>=2.3,<3`.
- Smoke test `import pydantic_core, cryptography, PIL, greenlet, playwright; from mcp.server.mcpserver import MCPServer` printed `ok` with the locked set. No native package had to be downgraded.
- Locked pins that matter on this Windows machine: `mcp==2.3.0`, `pydantic==2.13.5`, `pydantic-core==2.46.5`, `cryptography==50.0.2`, `pillow==13.0.0`, `greenlet==3.5.6`, `pywin32==312`, `playwright==1.65.2`, `edge-tts==7.3.1`, `imageio-ffmpeg==0.8.1`, `httpx==0.28.1`, `jinja2==3.1.6`.
- `uv run` builds the project. Until every `force-include` path exists, commands use `.venv\Scripts\python.exe`. `force-include` grows as modules are added so hatch can build.

## MCP SDK v2 (official `mcp` 2.3.0)

Translations relied on, from the v2 migration guide and the installed package:

| v1 | v2 used here |
|---|---|
| `from mcp.server.fastmcp import FastMCP` | `from mcp.server.mcpserver import MCPServer` |
| `FastMCP(...)` | `MCPServer(name, title=, version=, instructions=)` — `instructions` is keyword-only |
| `mcp.settings.host/port/stateless_http/json_response/transport_security` | keyword arguments of `MCPServer.run` |
| `mcp.run(transport="stdio")` | `mcp.run("stdio")` or `mcp.run("streamable-http", host=, port=, stateless_http=, json_response=, transport_security=)` |
| tool decorator `@mcp.tool()` | same shape; `annotations=` and `structured_output=` are extra |

- `ToolAnnotations` is imported from `mcp_types` (the module `mcp.server.mcpserver.server` imports). Fields are `read_only_hint`, `destructive_hint`, `open_world_hint` (wire aliases `readOnlyHint`, `destructiveHint`, `openWorldHint`).
- `Context.report_progress` is a coroutine. `demo_render_project` is `async` and awaits it when `async_mode` is false. Async jobs report through `demo_get_render_status` instead.
- Every `@mcp.tool` passes `structured_output=False` once tools return plain text, so a `str` annotation is not turned into a structured schema. Phase 1 tools set it where the decorator is applied; the default for a `str` return is already unstructured, and `structured_output=False` is still passed on tools that might otherwise be inferred.
- Stdio is newline-delimited JSON (`mcp.server.stdio` writes `model_dump_json() + "\\n"`). There is no `Content-Length` framing.
- `TransportSecuritySettings` still lives at `mcp.server.transport_security`.
- `@mcp.custom_route`, `@mcp.resource`, and `@mcp.prompt` keep the v1 call shape.

## Tools and jobs

- The category tables list 20 tools. The heading that says 17 is the count of tools outside categories 1 and 2, not the full set. All 20 are registered.
- Render workers are daemon threads limited by a semaphore (`DEMO_STUDIO_RENDER_WORKERS`). `ThreadPoolExecutor` threads are already running when the pool exposes them, and Python refuses to mark an active thread as a daemon.
- `os.replace` of `project.json` and job files retries on `PermissionError`. Windows sometimes holds the destination for a moment while another read is in flight.
- `edge-tts` 7.3.1 defaults to sentence boundaries. The provider passes `boundary="WordBoundary"`. Stream chunks have `type` of `audio` or `WordBoundary`. `offset` and `duration` are 100-nanosecond ticks; seconds are ticks / 10_000_000.

## FFmpeg

- The `imageio-ffmpeg` 0.8.1 Windows binary (ffmpeg 9.0.2 essentials) does not recognize `-filter_complex_script`. Builders still write the graph file and still put `-filter_complex_script` on the argument list, which is what the command tests check. `run_ffmpeg` reads that file and passes `-filter_complex <graph>` as one argv element when the binary lacks the option. No shell is involved, so the Windows drive-letter problem the script option was meant to avoid does not come back.
- ffmpeg 9 `loudnorm` emits NaN on digital silence, and the AAC encoder then aborts. The loudnorm chain applies a tiny `dcshift` first. The loudnorm targets stay `I=-16:TP=-1.5:LRA=11`.
- Output audio is forced with `-ar 48000 -ac 2`. `aformat` alone left a 96 kHz stream on this binary.
- This machine has no `ffprobe`. Durations come from `ffmpeg -i` stderr, and `demo_check_environment` says so.

## Project data

- Projects created with `output_dir` are recorded in `DEMO_STUDIO_HOME/index.json` so `demo_list_projects` can find folders that are not under the data root. The project itself is still only written inside its own folder.
- `resolution` on `demo_create_project` is a `WxH` string. MCP clients pass scalars more reliably than a pair, and the string is checked against the allowed table.
- Scene `error` is an extra field so a failed scene can explain itself. It is excluded from `content_hash`.
- Complex tool inputs (`flow_spec`, `actions`, highlight lists) are JSON strings. The spec already describes `flow_spec` as JSON.
- `pyproject.toml` name is `demo-studio-mcp`. `smithery.yaml` launches `uvx demo-studio-mcp` so the registry command matches the package.
- Burned subtitles default to off. A demo is the moving diagram, not a paragraph of narration. The SRT sidecar is always written. When burning is requested, captions are an ASS file with `PlayResX`/`PlayResY` set to the project size, because libass otherwise treats SRT font sizes as if the frame were 288 pixels tall.
- edge-tts word events omit punctuation. `align_words_to_script` copies the script tokens, including periods, onto those times before cues are built.
- The flow camera is `translate(tx, ty) scale(z)` with origin 0, 0, applied in `seekTo`. GSAP's `transformOrigin` on an SVG group is relative to the group box, which pushed the focused node off center.

## Plugin hook (v1.2.0)

- `plugins.py` exposes only `mcp`, `store`, `jobs`, `add_theme_dir(path)`, `add_recipes(dict)`, and `add_music_bed(name, builder)` via `PluginContext.__slots__`, keeping `_credentials` and internal helpers private.
- Plugin errors are written directly via `sys.stderr.write(...)` (one line) rather than `print(..., file=sys.stderr)` to comply with `ruff` `T20` without widening ignores.
- A legacy built-in theme was renamed to `telecom-ai` and kept only in `_THEME_ALIASES` inside `themes.py` (resolved by `resolve_theme`, omitted from `catalog()` and `demo_list_themes`).
