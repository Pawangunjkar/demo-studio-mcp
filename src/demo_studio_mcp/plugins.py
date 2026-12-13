"""
Plugin loader (`demo_studio_mcp.plugins` entry points) for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Third-party or add-on packages declare an entry point in the
``demo_studio_mcp.plugins`` group pointing to ``callable(plugin_ctx)``.
Each plugin receives a narrow ``PluginContext`` offering only:
``mcp``, ``store``, ``jobs``, ``add_theme_dir``, ``add_recipes``, ``add_music_bed``.
"""

from __future__ import annotations

import importlib.metadata
import sys
from pathlib import Path
from typing import Any, Callable

from demo_studio_mcp.catalog import register_recipes
from demo_studio_mcp.music import register_music_bed
from demo_studio_mcp.project_store import ProjectStore
from demo_studio_mcp.render_jobs import JobManager
from demo_studio_mcp.themes import register_theme_dir

PLUGIN_GROUP = "demo_studio_mcp.plugins"


class PluginContext:
    """Restricted extension handle handed to `demo_studio_mcp.plugins` entry points."""

    __slots__ = ("mcp", "store", "jobs")

    def __init__(self, mcp: Any, store: ProjectStore, jobs: JobManager) -> None:
        self.mcp = mcp
        self.store = store
        self.jobs = jobs

    def add_theme_dir(self, path: str | Path) -> Path:
        """Register a folder of JSON theme files, rejecting built-in name clashes."""
        return register_theme_dir(path)

    def add_recipes(self, recipes: dict[str, dict[str, Any]]) -> list[str]:
        """Register additional storyboard recipes, rejecting built-in or existing name clashes."""
        return register_recipes(recipes)

    def add_music_bed(self, name: str, builder: Callable[..., Path]) -> str:
        """Register an additional `builtin:<name>` music bed synthesizer."""
        return register_music_bed(name, builder)


def load_plugins(
    mcp: Any,
    store: ProjectStore,
    jobs: JobManager,
    *,
    entry_points_fn: Callable[[], Any] | None = None,
) -> list[str]:
    """Load all plugins in the `demo_studio_mcp.plugins` entry-point group."""
    ctx = PluginContext(mcp, store, jobs)
    if entry_points_fn is not None:
        eps = entry_points_fn()
    else:
        try:
            all_eps = importlib.metadata.entry_points()
            eps = all_eps.select(group=PLUGIN_GROUP) if hasattr(all_eps, "select") else all_eps.get(PLUGIN_GROUP, ())
        except Exception as exc:
            sys.stderr.write(f"demo-studio-mcp: could not discover plugins: {exc}\n")
            return []

    loaded: list[str] = []
    ordered = sorted(eps, key=lambda ep: (getattr(ep, "name", ""), str(getattr(ep, "value", ""))))
    for ep in ordered:
        name = getattr(ep, "name", repr(ep))
        try:
            init_fn = ep.load()
            init_fn(ctx)
            loaded.append(name)
        except Exception as exc:
            sys.stderr.write(f"demo-studio-mcp: plugin {name!r} failed to load: {exc}\n")
    return loaded
