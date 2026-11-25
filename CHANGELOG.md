# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
