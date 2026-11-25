# Build log

## Phase 1 report
- Built: `pyproject.toml` and `uv.lock` (mcp 2.3.0, pydantic 2.13.5, pydantic-core 2.46.5); `README.md` skeleton; `LICENSE`; `.gitignore`; `.env.example`; `DECISIONS.md`; `models.py`; `project_store.py`; `binaries.py`; `credential_store.py`; `server.py` (CATEGORY 1–2, `/health`, `main`); `tests/test_demo_studio_models.py`; `tests/test_demo_studio_cache.py`; `tests/test_demo_studio_stdio.py`
- Tests: `.venv\Scripts\python.exe -m unittest discover -s tests -v` — 11 passed, 0 failed, 0 skipped
- Gate: pass. Native import smoke test printed `ok`. `mcp` version `2.3.0`. `demo_check_environment` reported Python 3.14.5, imageio-ffmpeg `ffmpeg-win-x86_64-v9.0.2.exe`, ffprobe missing (ffmpeg stderr fallback), Chromium at `ms-playwright\chromium-1255`, edge-tts reachable, data root writable. Stdio test proves `server.py` starts and speaks JSON-RPC.
- Decisions: see `DECISIONS.md` (PyPI version lookup, ToolAnnotations from `mcp_types`, newline JSON stdio, project index, JSON-string tool inputs)
- Known gaps: `uv run` is not the runner yet because `force-include` only lists Phase 1 modules; ffprobe is not installed (expected fallback). Full README is still a skeleton.
- Commit: recorded below after `git commit`
- Next: starting Phase 2 now
