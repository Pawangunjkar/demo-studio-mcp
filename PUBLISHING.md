# Publishing Guide — Demo Studio MCP

This guide walks you through publishing **demo-studio-mcp** so developers and AI agents can discover and install it.

## Checklist

- [x] `README.md` with install instructions
- [x] `pyproject.toml` with metadata and console script
- [x] `smithery.yaml` for Smithery registry
- [x] `mcpize.yaml` for hosted HTTP
- [x] `LICENSE` (MIT)
- [ ] Publish to PyPI
- [ ] Submit to Smithery
- [ ] Submit to MCPize
- [ ] Submit to Glama and Pulse MCP directories
- [ ] Set GitHub topics

---

## 1. Publish to PyPI

### One-time setup

```bash
pip install build twine
```

Create an account at https://pypi.org/account/register/ if you do not have one.

### Build and publish

```bash
cd demo-studio-mcp
python -m build
twine upload dist/*
```

The project name in `pyproject.toml` is `demo-studio-mcp`. After publish:

```bash
uvx demo-studio-mcp
```

`smithery.yaml` currently launches `uvx pawangunjkar-demo-studio-mcp`. If the PyPI project stays `demo-studio-mcp`, change that `args` entry to match before submitting to Smithery, or publish the distribution under the prefixed name.

---

## 2. Submit to Smithery

Smithery is the primary MCP package registry.

1. Go to [https://smithery.ai](https://smithery.ai) and sign in with GitHub.
2. Click **Publish Server** and connect `Pawangunjkar/demo-studio-mcp`.
3. Smithery reads `smithery.yaml`.
4. Complete the review flow.

**Prerequisite:** the package Smithery launches with `uvx` must already be on PyPI.

```bash
npm install -g @smithery/cli
smithery login
smithery publish
```

---

## 3. Submit to MCPize

`mcpize.yaml` describes the hosted HTTP build (`python -m server --http`).

1. Open [https://mcpize.com](https://mcpize.com).
2. Create a server named `pawangunjkar-demo-studio-mcp`.
3. Point it at this repository. Optional credentials are `OPENAI_API_KEY`, `ELEVENLABS_API_KEY`, and `DEMO_STUDIO_HOME`.

Hosted HTTP mode reads and writes the server disk. There is no upload API in this version.

---

## 4. List on MCP directories

### Glama.ai

- Visit [https://glama.ai/mcp/servers](https://glama.ai/mcp/servers)
- Submit `https://github.com/Pawangunjkar/demo-studio-mcp`

### Pulse MCP

- Visit [https://www.pulsemcp.com](https://www.pulsemcp.com)
- Submit the repository for indexing

---

## 5. GitHub discoverability

Suggested topics: `mcp`, `model-context-protocol`, `video`, `ffmpeg`, `playwright`, `text-to-speech`, `demo`.

Do not commit `.cursor/mcp.json`, `scripts/`, or `agensi_build/`.
