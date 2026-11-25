# Decisions

Deviations from the build spec, and v1 → v2 translations. Newest notes are at the top of each section.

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

## Project data

- Projects created with `output_dir` are recorded in `DEMO_STUDIO_HOME/index.json` so `demo_list_projects` can find folders that are not under the data root. The project itself is still only written inside its own folder.
- `resolution` on `demo_create_project` is a `WxH` string. MCP clients pass scalars more reliably than a pair, and the string is checked against the allowed table.
- Scene `error` is an extra field so a failed scene can explain itself. It is excluded from `content_hash`.
- Complex tool inputs (`flow_spec`, `actions`, highlight lists) are JSON strings. The spec already describes `flow_spec` as JSON.
