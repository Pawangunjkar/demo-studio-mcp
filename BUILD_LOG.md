# Build log

## Phase 1 report
- Built: `pyproject.toml` and `uv.lock` (mcp 2.3.0, pydantic 2.13.5, pydantic-core 2.46.5); `README.md` skeleton; `LICENSE`; `.gitignore`; `.env.example`; `DECISIONS.md`; `models.py`; `project_store.py`; `binaries.py`; `credential_store.py`; `server.py` (CATEGORY 1–2, `/health`, `main`); `tests/test_demo_studio_models.py`; `tests/test_demo_studio_cache.py`; `tests/test_demo_studio_stdio.py`
- Tests: `.venv\Scripts\python.exe -m unittest discover -s tests -v` — 11 passed, 0 failed, 0 skipped
- Gate: pass. Native import smoke test printed `ok`. `mcp` version `2.3.0`. `demo_check_environment` reported Python 3.14.5, imageio-ffmpeg `ffmpeg-win-x86_64-v9.0.2.exe`, ffprobe missing (ffmpeg stderr fallback), Chromium at `ms-playwright\chromium-1255`, edge-tts reachable, data root writable. Stdio test proves `server.py` starts and speaks JSON-RPC.
- Decisions: see `DECISIONS.md` (PyPI version lookup, ToolAnnotations from `mcp_types`, newline JSON stdio, project index, JSON-string tool inputs)
- Known gaps: none left from this phase. `uv run` works after the later `force-include` update.
- Commit: `b8d17ec` `feat: scaffold demo-studio-mcp on MCP SDK 2.x` on `main` (not pushed)
- Next: starting Phase 2 now

## Phase 2 report
- Built: `tts_engine.py`, `subtitles.py`, `ffmpeg_composer.py`, `templates/title_card.html.j2`, title-card capture in `flow_renderer.py`, `scene_tools.py` (title, reorder, delete), `tests/test_demo_studio_subtitles.py`, `tests/test_demo_studio_tts_timing.py`, `tests/test_demo_studio_ffmpeg_commands.py`
- Tests: those three modules passed inside the full suite (30 passed, 0 failed, 0 skipped)
- Gate: pass. Two narrated title scenes rendered synchronously to `C:\Users\pawan\AppData\Local\Temp\demo-studio-gate\gate-titles-07ff4f\out\gate-d0caec62.mp4` (H.264 1280x720 24 fps, AAC, SRT with both lines). The first attempt failed because imageio-ffmpeg has no `-filter_complex_script`. `run_ffmpeg` now inlines the graph.
- Decisions: filter-script fallback, 48 kHz output flags, loudnorm `dcshift` so silence does not become NaN
- Known gaps: none
- Commit: `c1be010` `feat: render storyboards with narration, flows, and jobs` (this commit also contains Phases 3 and 4; the pipeline was committed once the later gates were green)
- Next: starting Phase 3 now

## Phase 3 report
- Built: `flow_layout.py`, `flow_renderer.py`, `flow_tools.py`, `screenshot_animator.py`, `templates/flow_diagram.html.j2`, `templates/icons.svg.j2`, `templates/screenshot_annotated.html.j2`, `templates/vendor/gsap.min.js`, `demo_preview_frame`, `tests/test_demo_studio_flow_layout.py`
- Tests: flow layout tests passed. `test_flow_preview_frames_differ` passed.
- Gate: pass. Preview of one flow at 0.5 s and 6.0 s produced two PNGs with different SHA-256 hashes.
- Decisions: GSAP `call()` is not seek-accurate, so the template places packets and captions inside `seekTo`. Barycenter ordering uses `sorted()` because an in-place `list.sort` key saw an empty list.
- Known gaps: none
- Commit: `c1be010` (shared with Phases 2 and 4)
- Next: starting Phase 4 now

## Phase 4 report
- Built: `web_recorder.py`, `templates/cursor_overlay.js`, `recording_tools.py`, `render_jobs.py`, `render_tools.py`, `prompts_resources.py`, `tests/test_demo_studio_render.py`
- Tests: `test_local_web_recording_renders` passed. `test_cancel_render_stops_quickly` passed in 2.7 s. Full suite: 30 passed, 0 failed, 0 skipped.
- Gate: pass. A `file://` HTML page recorded and rendered to an MP4. `demo_cancel_render` moved a running job to `cancelled` within 5 seconds.
- Decisions: daemon worker threads via a semaphore. Windows `os.replace` retries on `PermissionError`. Cancel catches `CaptureCancelled`.
- Known gaps: none
- Commit: `c1be010` (shared with Phases 2 and 3)
- Next: starting Phase 5 now

## Phase 5 report
- Built: full `README.md`, `CHANGELOG.md`, `PUBLISHING.md`, `Dockerfile`, `.dockerignore`, `.mcpizeignore`, `mcpize.yaml`, `smithery.yaml`, `.cursor/mcp.json` (gitignored), `examples/build_sample_demo.py`, `tests/fixtures/dashboard.png`, `scripts/make_fixtures.py`, `scripts/build_agensi_zip.py`, `agensi_build/demo-studio-mcp-pro/SKILL.md` (scripts and the skill stay gitignored)
- Tests: `.venv\Scripts\python.exe -m unittest discover -s tests -v` — 30 passed, 0 failed, 0 skipped. `uv sync` installed the package. `uvx --from . demo-studio-mcp` exited 0.
- Gate: pass. Sample MP4 `C:\Users\pawan\AppData\Local\Temp\demo-studio-preview\order-service-walkthrough-7d773c\out\order-5da3e97e.mp4` is 25.7 s, 1920x1080, 30 fps, one H.264 stream, one AAC stream, with an SRT. The second render reported `scenes_cached=4` and `scenes_rendered=0`.
- Decisions: Smithery launches `uvx pawangunjkar-demo-studio-mcp` while the PyPI name is `demo-studio-mcp`. `PUBLISHING.md` says to align them before submit.
- Known gaps: this machine has no `ffprobe` (durations come from `ffmpeg -i`). The Docker image was not built here. Phases 2–4 share commit `c1be010`.
- Commit: `f63d942` `docs: add publishing files and the sample demo` on `main` (not pushed)
- Next: all phases done

## Fix pass report
- Built: burned subtitles now default off and the SRT is still written; ASS captions use the real frame size; script punctuation is restored onto word timings; the flow camera is a `translate` + `scale` from the origin; step captions are a short pill and hide when burning; active nodes keep a pulsing glow; `RENDERER_VERSION` is `2`; Smithery launches `uvx demo-studio-mcp`; `tests/test_demo_studio_visual.py`
- Tests: `.venv\Scripts\python.exe -m unittest discover -s tests -v` — 36 passed, 0 failed, 0 skipped
- Gate: pass. Camera offset at 1280x720: Web Client 0.36% x and 0.60% y, PostgreSQL 0.74% x and 0.60% y (limit 6%). Bottom-band difference versus the unsubtitled preview: 0.997. Burned caption box height 2.1% of the frame, top at 93.3% (limits 12% and 78%). QA frames for the sample have no subtitle blocks. The focused gateway node is centered, with its glow and the "Gateway" pill. The screenshot shows the orders card and the "New orders land here" callout. `examples/qa_frames/burned.png` shows one small caption line in the bottom strip.
- Decisions: see `DECISIONS.md` (burn default, ASS PlayRes, word alignment, camera matrix)
- Known gaps: the spotlight dim on the dark dashboard is faint next to the purple orders card. The first sample attempt in this pass still burned captions because the installed package copy was stale; `uv sync` refreshed it and the re-render used `burn_subtitles=false`.
- Commit: `825816c` `fix: no burned subtitles by default, center flow camera, keep punctuation` on `main` (not pushed)
- Next: all phases done

## Polish pass report
- Built: node cards are sized in the browser after fonts load, before `window.__ready`; edge labels sit on a background chip beside the curve; guided scenes hold a fit-all overview, zoom between 1.25x and 1.5x, then return to the overview; `camera_mode` is `guided` or `static`; icons are 24x24 strokes and the gateway is a door with an arrow; screenshot dim is 0.7 with an accent outline; `RENDERER_VERSION` is `3`; package version is 1.0.2
- Tests: `.venv\Scripts\python.exe -m unittest discover -s tests -v` — 40 passed, 0 failed, 0 skipped
- Gate: pass. Camera offset at 1280x720: Web Client 0.21% x and 0.12% y, PostgreSQL 0.20% x and 0.12% y (limit 6%). Long labels "Payment Authorization Service" (326 px) and "PostgreSQL Primary" (204 px) sit inside cards 403 px and 277 px wide, and the cards do not overlap. The SQL chip center is 19.5 px from the path midpoint (limit 6.7 px at 720p). At 0.4 s and at 5.32 s every card is inside the 1280x720 frame. Static mode stays `translate(0 0) scale(1)`. Bottom-band difference 0.999. Burned caption box height 2.1% of the frame, top at 93.3%. QA frames: `examples/qa_frames/flow_overview.png` shows all four nodes after the title fade; `flow.png` centers API Gateway, with the glow, the "Gateway" pill, and "HTTPS" beside the line; the gateway icon is a door with an arrow; `screenshot.png` has a cyan outline around the orders card. Sample MP4 `C:\Users\pawan\AppData\Local\Temp\demo-studio-sample\order-service-walkthrough-b44d39\out\order-d9dda4aa.mp4` is 25.7 s, 1920x1080, 30 fps. The second render reported `scenes_cached=4` and `scenes_rendered=0`.
- Decisions: see `DECISIONS.md` (measured cards, fit overview versus identity static camera, zoom range)
- Known gaps: during the gateway close-up the far PostgreSQL card is partly past the right edge. Unrevealed nodes stay at 35% opacity in the overview, so they look faint until their step. `flow_overview.png` is taken just after the crossfade (local time about 0.65 s) so the title card is not mixed in.
- Commit: `c885634` `fix: fit node labels, overview camera, clearer icons and edge labels` on `main` (not pushed)
- Next: all phases done

## Spacing pass report
- Built: frame-based rank spacing in `templates/flow_diagram.html.j2` (gaps at least 12% of the frame width and wide enough for edge-label chips, capped at 28% unless the chip is wider, spreading rows toward 80%), overview zoom up to 1.6x with close-up zoom relative to overview (`1.25x`–`1.5x`), packet glow (`drop-shadow`), composition intermediates isolated under `scenes/_compose/<render_id>/` and deleted on success (`render_tools.py`, `render_jobs.py`), `RENDERER_VERSION = "4"`, package version `1.0.3`, ruff `T20` lint rules (`pyproject.toml`), plus 3-node and 4-node gap/chip visual tests (`tests/test_demo_studio_visual.py`). Cursor wrote the implementation and Antigravity completed verification and added the 4-node gap test.
- Tests: `.venv\Scripts\python.exe -m unittest discover -s tests -v` — 43 passed, 0 failed, 0 skipped; `.venv\Scripts\python.exe -m ruff check .` — All checks passed.
- Gate: pass. At 1280x720 (t = 0.4 s), 3-node overview spans 83.96% of frame width (`fit.zoom = 1.05`) with gaps 17.78% and 17.75% (limit 12%) and min label height 4.17%; 4-node sample overview spans 84.01% of frame width (`fit.zoom = 0.741`) with gaps 12.43%, 12.67%, and 12.68% (limit 12%) and min label height 2.92%; every card stays in frame and no edge-label chip intersects a card. Camera offset: Web Client 0.16% x and 0.09% y, PostgreSQL 0.16% x and 0.09% y (limit 6%). Bottom-band difference 0.998; burned caption box height 2.1% of frame, top at 93.3%. QA frames (`examples/qa_frames/`): `title.png`, `flow_overview.png`, `flow.png`, `screenshot.png`, `outro.png` have no burned subtitles, wide edges with glowing packets, clear edge chips, and fitting card labels; `burned.png` shows one small lower-third caption. Sample MP4 `C:\Users\pawan\AppData\Local\Temp\demo-studio-sample\order-service-walkthrough-b3a896\out\order-c0bd1324.mp4` is 25.7 s, 1920x1080, 30 fps (`scenes_cached=4`, `scenes_rendered=0`); `out/` holds only `.mp4` and `.srt` files and `scenes/_compose/` has no leftover files or `<render_id>` folders.
- Decisions: see `DECISIONS.md` (frame-based rank gaps, overview zoom above 1x, `_compose/<render_id>/` work directory)
- Known gaps: `scenes/_compose/` remains as an empty parent directory after its `<render_id>` work folder is deleted. `examples/build_sample_demo.py` leaves two `.mp4`/`.srt` pairs in `out/` because its second render pass uses a new `job_id` hash (`render_id`) even with `overwrite=True`.
- Commit: `88d4759` `fix: spread flow layout across the frame and keep out/ clean` on `main` (not pushed)
- Next: all phases done
