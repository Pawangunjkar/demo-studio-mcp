"""
Theme library tools for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

List, create, preview, and delete themes. Custom themes are JSON files in
DEMO_STUDIO_HOME/themes, so they are shared by every project on the machine.
"""

from __future__ import annotations

import json
import re
from typing import Annotated, Any

from mcp_types import ToolAnnotations
from pydantic import Field, ValidationError

from demo_studio_mcp.models import (
    BACKDROP_STYLES,
    COLOR_PATTERN,
    FlowEdge,
    FlowGroup,
    FlowNode,
    FlowScene,
    FlowSpec,
    FlowStep,
    Project,
    Settings,
    StepAt,
    SummaryScene,
    TitleScene,
)
from demo_studio_mcp.project_store import ProjectStore, fmt_err, fmt_ok, fmt_warn, utc_now
from demo_studio_mcp.themes import (
    BUILTIN,
    GENERATOR_HELP,
    HARMONIES,
    MOODS,
    ThemeSpec,
    catalog,
    check_new_name,
    contrast,
    custom_theme_path,
    custom_themes,
    deep_merge,
    generate_theme,
    resolve_theme,
    save_theme,
    themes_dir,
)

_READ = ToolAnnotations(read_only_hint=True)
_DESTROY = ToolAnnotations(destructive_hint=True)
_COLOR = re.compile(COLOR_PATTERN)


def parse_json_object(raw: str | dict | None, label: str) -> dict[str, Any]:
    """Accept a JSON object string (or an already-parsed dict). Empty means {}."""
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return raw
    text = raw.strip()
    if not text:
        return {}
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{label} is not valid JSON ({exc})") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    return value


def contrast_warnings(spec: ThemeSpec) -> list[str]:
    palette = spec.palette
    checks = (
        ("text on background", palette.text, palette.bg, 4.5),
        ("text on cards", palette.text, palette.card, 4.5),
        ("muted text on background", palette.muted, palette.bg, 3.0),
        ("accent on background", palette.accent, palette.bg, 2.0),
    )
    warnings = []
    for label, first, second, minimum in checks:
        if first.startswith("rgba") or second.startswith("rgba"):
            continue
        ratio = contrast(first, second)
        if ratio < minimum:
            warnings.append(f"low contrast: {label} is {ratio:.1f}:1 (aim for {minimum}:1 or more)")
    return warnings


def _preview_project(theme: str, folder) -> Project:
    now = utc_now()
    return Project(
        project_id="theme-preview",
        name="Theme preview",
        created_at=now,
        updated_at=now,
        settings=Settings(theme=theme, resolution=(1280, 720)),
        folder=str(folder),
    )


def _preview_scene(kind: str, label: str):
    if kind == "title":
        return TitleScene(scene_id="preview", title="Your product, explained", subtitle=f"Theme preview: {label}", badge_text="Demo Studio")
    if kind == "summary":
        return SummaryScene(
            scene_id="preview",
            title="Key takeaways",
            subtitle=label,
            badge_text="Summary",
            bullets=["One call creates the order", "Payments settle in under a second", "Every step is audited"],
        )
    nodes = [
        FlowNode(id="web", label="Web App", icon="browser", subtitle="React", group="edge"),
        FlowNode(id="api", label="API Gateway", icon="gateway", group="edge"),
        FlowNode(id="svc", label="Order Service", icon="server", subtitle="Java"),
        FlowNode(id="db", label="Orders DB", icon="database"),
    ]
    edges = [
        FlowEdge(id="e1", **{"from": "web"}, to="api", label="HTTPS"),
        FlowEdge(id="e2", **{"from": "api"}, to="svc", label="gRPC"),
        FlowEdge(id="e3", **{"from": "svc"}, to="db", label="SQL"),
    ]
    steps = [
        FlowStep(at=StepAt(time_sec=0.2), activate=["web"], reveal_edges=["e1"], send_packets=["e1"]),
        FlowStep(at=StepAt(time_sec=1.0), activate=["api"], reveal_edges=["e2"], send_packets=["e2"]),
        FlowStep(at=StepAt(time_sec=1.8), activate=["svc"], reveal_edges=["e3"], send_packets=["e3"], caption=label),
    ]
    spec = FlowSpec(layout="left_to_right", camera_mode="static", nodes=nodes, edges=edges, steps=steps, groups=[FlowGroup(id="edge", label="Edge")])
    return FlowScene(scene_id="preview", title="Preview", flow_spec=spec)


def render_theme_preview(theme: str, kind: str = "flow", at_sec: float | None = None):
    """Render one sample frame for a theme and return the PNG path."""
    from demo_studio_mcp.flow_renderer import capture_html_png, render_flow_html, render_summary_html, render_title_html

    spec = resolve_theme(theme)
    folder = themes_dir() / "_previews" / f"{theme}-{kind}"
    project = _preview_project(theme, folder)
    scene = _preview_scene(kind, spec.label)
    duration = 4.0
    if kind == "title":
        html = render_title_html(project, scene, duration, folder)
    elif kind == "summary":
        html = render_summary_html(project, scene, duration, folder)
    else:
        html = render_flow_html(project, scene, duration, folder)
    stamp = at_sec if at_sec is not None else (2.6 if kind == "flow" else 1.8)
    png = folder / "preview.png"
    capture_html_png(html, png, 1280, 720, max(0.0, min(duration, stamp)))
    return png


def register_theme_tools(mcp, store: ProjectStore) -> None:
    """Register theme library tools."""

    # ============================================================
    # CATEGORY 8: Themes (4 tools)
    # ============================================================

    @mcp.tool(annotations=_READ, structured_output=False)
    def demo_list_themes(
        query: Annotated[str | None, Field(description="Optional filter on name, label, tags, or description, e.g. 'animated' or 'light'.")] = None,
        mode: Annotated[str | None, Field(description="Optional: dark or light.")] = None,
    ) -> str:
        """
        List curated and custom themes, and explain the generated theme names.

        Besides the listed themes, any colour or mood works as a theme name without setup:
        gen-<rrggbb>[-dark|-light][-harmony][-backdrop] (millions of combinations) or
        mood-<mood>[-dark|-light]. Use demo_preview_theme to see one before applying it.

        Example:
            demo_list_themes(query="animated")
        """
        rows = catalog()
        if mode:
            rows = [row for row in rows if row["mode"] == mode.strip().lower()]
        if query:
            needle = query.strip().lower()
            rows = [
                row for row in rows
                if needle in " ".join([row["name"], row["label"], row["description"], row["backdrop"], *row["tags"]]).lower()
            ]
        lines = [
            f"{row['name']}  [{row['source']}, {row['mode']}]  backdrop={row['backdrop']}  {row['description']}"
            for row in rows
        ]
        lines.append("")
        lines.append(GENERATOR_HELP)
        payload = {
            "themes": rows,
            "generated": {
                "pattern": "gen-<rrggbb>[-dark|-light][-harmony][-backdrop]",
                "harmonies": list(HARMONIES),
                "backdrops": list(BACKDROP_STYLES),
                "mood_pattern": "mood-<mood>[-dark|-light]",
                "moods": list(MOODS),
                "examples": ["gen-e6007e-dark", "gen-0ea5e9-light-complementary-waves", "mood-futuristic-dark", "mood-elegant-light"],
            },
        }
        return fmt_ok(f"{len(rows)} theme(s) listed, plus unlimited generated themes", lines, payload)

    @mcp.tool(structured_output=False)
    def demo_create_theme(
        name: Annotated[str, Field(description="New theme name: lowercase letters, digits, hyphens, e.g. acme-dark.")],
        extends: Annotated[str | None, Field(description="Start from this theme (built-in, custom, or generated) and change only what you pass.")] = None,
        base_color: Annotated[str | None, Field(description="Brand colour, e.g. #E6007E. Builds a full readable palette from it.")] = None,
        mode: Annotated[str | None, Field(description="dark or light (used with base_color or mood).")] = None,
        mood: Annotated[str | None, Field(description="corporate, tech, futuristic, calm, energetic, playful, elegant, nature, warm, cool, minimal, luxury, technical.")] = None,
        harmony: Annotated[str | None, Field(description="How the accent relates to base_color: analogous, complementary, triadic, split, mono.")] = None,
        palette: Annotated[str | None, Field(description="JSON colours to set: bg, bg2, text, muted, primary, accent, card, line, caption_bg.")] = None,
        backdrop: Annotated[str | None, Field(description='JSON backdrop, e.g. {"style": "aurora", "animated": true, "intensity": 0.6, "vignette": true}.')] = None,
        node_style: Annotated[str | None, Field(description='JSON, e.g. {"shape": "pill", "fill": "glass", "border_width": 2, "glow": true}. shape: rounded, pill, sharp. fill: solid, glass, outline, gradient, tinted.')] = None,
        edge_style: Annotated[str | None, Field(description='JSON, e.g. {"curve": "elbow", "dash": "dashed", "width": 3, "arrow": true, "flow": true}. curve: bezier, straight, elbow. dash: solid, dashed, dotted.')] = None,
        packet_style: Annotated[str | None, Field(description='JSON, e.g. {"shape": "diamond", "size": 1.2, "glow": true}. shape: dot, square, diamond, ring.')] = None,
        font: Annotated[str | None, Field(description="Body font: sans, serif, mono, rounded, condensed, display, or a CSS font list.")] = None,
        heading_font: Annotated[str | None, Field(description="Heading font, same choices as font.")] = None,
        title_layout: Annotated[str | None, Field(description="Default title card layout: center, left, or split.")] = None,
        corner_radius: Annotated[float | None, Field(description="Card corner radius in pixels, 0 to 40.")] = None,
        label: Annotated[str | None, Field(description="Display name.")] = None,
        description: Annotated[str | None, Field(description="One line on when to use it.")] = None,
        overwrite: Annotated[bool, Field(description="Replace an existing custom theme with this name.")] = False,
    ) -> str:
        """
        Create or replace a reusable custom theme: palette, fonts, backdrop, and flow diagram styles.

        Start from extends (any theme), from base_color (+ mode, harmony), or from a mood, then
        override any part. The theme is validated, saved to DEMO_STUDIO_HOME/themes/<name>.json, and
        is immediately usable as theme or theme_override in every project. Scenes using it re-render
        when it changes.

        Examples:
            demo_create_theme(name="acme-dark", base_color="#E6007E", mode="dark", harmony="complementary", backdrop='{"style": "aurora", "animated": true}')
            demo_create_theme(name="acme-blueprint", extends="blueprint", palette='{"primary": "#E6007E"}', edge_style='{"flow": true}')
            demo_create_theme(name="launch-day", mood="energetic", mode="light", heading_font="display", title_layout="split")
        """
        try:
            check_new_name(name)
        except ValueError as exc:
            return fmt_err(str(exc), "pick a new lowercase name such as acme-dark")
        if not overwrite and custom_theme_path(name).exists():
            return fmt_err(f"theme {name} already exists", "pass overwrite=true to replace it, or pick another name")
        if mode is not None and mode not in ("dark", "light"):
            return fmt_err("mode must be dark or light", "pass dark or light")
        if mood is not None and mood not in MOODS:
            return fmt_err(f"unknown mood {mood}", "use one of: " + ", ".join(MOODS))
        if harmony is not None and harmony not in HARMONIES:
            return fmt_err(f"unknown harmony {harmony}", "use one of: " + ", ".join(HARMONIES))
        if base_color is not None and not _COLOR.match(base_color.strip()):
            return fmt_err(f"base_color must be a colour such as #E6007E, got {base_color!r}", "pass a hex colour")
        try:
            parts = {
                "palette": parse_json_object(palette, "palette"),
                "backdrop": parse_json_object(backdrop, "backdrop"),
                "node": parse_json_object(node_style, "node_style"),
                "edge": parse_json_object(edge_style, "edge_style"),
                "packet": parse_json_object(packet_style, "packet_style"),
            }
        except ValueError as exc:
            return fmt_err(str(exc), "pass each style as a JSON object")
        try:
            if extends:
                base = resolve_theme(extends).model_dump()
                if base_color or mood:
                    generated = generate_theme(name, base_color.strip() if base_color else None, mode or base["mode"], harmony, None, mood)
                    base["palette"] = generated.palette.model_dump()
                    base["mode"] = generated.mode
                elif mode:
                    base["mode"] = mode
            elif base_color or mood:
                base = generate_theme(name, base_color.strip() if base_color else None, mode or "dark", harmony, None, mood).model_dump()
            elif len(parts["palette"]) >= 9:
                base = {"mode": mode or "dark", "palette": {}}
            else:
                return fmt_err(
                    "nothing to build the theme from",
                    "pass extends (any theme name), base_color, mood, or a full palette with all nine colours",
                )
            spec_data = dict(base)
            for key, value in parts.items():
                if value:
                    spec_data[key] = deep_merge(spec_data.get(key) or {}, value)
            spec_data.update(
                {
                    "name": name,
                    "label": (label or name.replace("-", " ").title())[:60],
                    "description": description or f"Custom theme{' based on ' + extends if extends else ''}.",
                    "tags": ["custom"] + ([mood] if mood else []),
                }
            )
            for key, value in (("font_family", font), ("heading_font", heading_font), ("title_layout", title_layout), ("corner_radius", corner_radius)):
                if value is not None:
                    spec_data[key] = value
            spec = ThemeSpec.model_validate(spec_data)
            path = save_theme(spec, overwrite=overwrite)
        except (ValueError, ValidationError) as exc:
            return fmt_err(str(exc), "fix the named field; nothing was saved")
        warnings = contrast_warnings(spec)
        lines = [
            f"name: {spec.name}",
            f"file: {path}",
            f"mode: {spec.mode}",
            f"primary: {spec.palette.primary}  accent: {spec.palette.accent}  background: {spec.palette.bg}",
            f"backdrop: {spec.backdrop.style}{' (animated)' if spec.backdrop.animated else ''}",
            f"nodes: {spec.node.shape}/{spec.node.fill}  edges: {spec.edge.curve}/{spec.edge.dash}  packets: {spec.packet.shape}",
            "use it: demo_update_project_settings(theme=...) or theme_override on a scene; check it with demo_preview_theme",
            *warnings,
        ]
        result = fmt_warn if warnings else fmt_ok
        return result("Theme saved", lines, spec.model_dump(mode="json"))

    @mcp.tool(annotations=_READ, structured_output=False)
    def demo_preview_theme(
        theme: Annotated[str, Field(description="Any theme name, including generated ones such as gen-e6007e-dark.")],
        kind: Annotated[str, Field(description="flow, title, or summary.")] = "flow",
        at_sec: Annotated[float | None, Field(description="Time of the sample frame, 0 to 4 seconds. Default shows the scene mid-animation.")] = None,
    ) -> str:
        """
        Render a 1280x720 sample frame of a theme without touching any project.

        Use it to compare themes before applying one. Returns the PNG path.

        Example:
            demo_preview_theme(theme="neon-cyber", kind="flow")
        """
        if kind not in ("flow", "title", "summary"):
            return fmt_err("kind must be flow, title, or summary", "pick one of those three")
        try:
            png = render_theme_preview(theme, kind, at_sec)
        except ValueError as exc:
            return fmt_err(str(exc), "call demo_list_themes")
        except Exception as exc:
            return fmt_err(f"preview failed: {exc}", "run demo_check_environment to confirm Chromium is available")
        return fmt_ok("Theme preview rendered", [f"theme: {theme}", f"kind: {kind}", f"png: {png}"], {"png": str(png)})

    @mcp.tool(annotations=_DESTROY, structured_output=False)
    def demo_delete_theme(
        name: Annotated[str, Field(description="Custom theme to delete. Built-in and generated themes cannot be deleted.")],
        confirm: Annotated[bool, Field(description="Must be true to delete the theme file.")] = False,
    ) -> str:
        """
        Delete a custom theme file. Without confirm=true this only describes it.

        Projects that still use the theme will fail validation at render time until they switch theme.

        Example:
            demo_delete_theme(name="acme-dark", confirm=True)
        """
        if name in BUILTIN or name.startswith(("gen-", "mood-")):
            return fmt_err(f"{name} is not a custom theme", "only themes made with demo_create_theme can be deleted")
        path = custom_theme_path(name)
        if name not in custom_themes() or not path.is_file():
            return fmt_err(f"custom theme not found: {name}", "call demo_list_themes(query='custom')")
        users = [project.project_id for project in _projects_using(store, name)]
        if not confirm:
            return fmt_ok(
                "Confirmation required",
                [f"would delete theme: {name}", f"file: {path}", f"projects using it: {', '.join(users) or 'none'}", "pass confirm=true to delete it"],
            )
        path.unlink()
        return fmt_ok("Theme deleted", [f"name: {name}", f"projects still using it: {', '.join(users) or 'none'}"])

    @mcp.tool(structured_output=False)
    def demo_set_project_theme(
        project_id: Annotated[str, Field(description="Project id returned by demo_create_project or demo_list_projects.")],
        theme_path: Annotated[str | None, Field(description="JSON theme file: the full theme format (as demo_create_theme saves) or the simple brand format.")] = None,
        theme_json: Annotated[str | None, Field(description="The same theme as inline JSON, instead of theme_path.")] = None,
        name: Annotated[str | None, Field(description="Theme name to save it under. Default: the name in the file.")] = None,
        overwrite: Annotated[bool, Field(description="Replace a custom theme of the same name.")] = False,
        keep_brand: Annotated[bool, Field(description="Keep the project's brand colour overrides instead of clearing them.")] = False,
    ) -> str:
        """
        Load a brand theme from a JSON file, save it to the theme library, and make it the project theme in one call.

        Simple brand format: {"name": "acme", "mode": "dark",
        "colors": {"bg": "#07070E", "text": "#F6F7FB", "muted": "#A0A4B8", "primary": "#EC008C", "secondary": "#8040FF", "accent": "#00C2FF",
        "success": "#2ECC71", "warning": "#FDB515", "danger": "#F2665F"},
        "gradients": {"title": ["#EC008C", "#FF5CAA"], "chip": ["#EC008C", "#8040FF"]},
        "fonts": {"title": "C:/fonts/GOTHICB.TTF", "body": "Segoe UI"},
        "card": {"style": "glass", "radius": 22, "fill_alpha": 0.62, "glow": true},
        "background": {"type": "orbs", "dot_grid": true, "vignette": true, "animated": true},
        "header": {"chapter_chip": true, "kicker": "ACME  ·  PRODUCT TOUR"},
        "status_colors": {"ADOPTED": "success", "PILOT": "warning"}}

        Example:
            demo_set_project_theme(project_id="acme-3f9a1c", theme_path="C:/brand/acme-theme.json")
        """
        if bool(theme_path) == bool(theme_json):
            return fmt_err("pass theme_path or theme_json (one of them)", "point theme_path at a .json file")
        try:
            project = store.load(project_id)
            if theme_path:
                from pathlib import Path

                path = Path(theme_path).expanduser()
                if not path.is_file():
                    return fmt_err(f"file not found: {path}", "check theme_path")
                data = json.loads(path.read_text(encoding="utf-8"))
            else:
                data = json.loads(theme_json or "")
            from demo_studio_mcp.themes import theme_from_brand_json

            spec = theme_from_brand_json(data, name)
            saved = save_theme(spec, overwrite=overwrite)
            settings = project.settings.model_dump(mode="json")
            settings["theme"] = spec.name
            if not keep_brand:
                settings["brand"] = {}
            project.settings = Settings.model_validate(settings)
            store.save(project)
        except json.JSONDecodeError as exc:
            return fmt_err(f"the theme is not valid JSON ({exc})", "check the file")
        except (ValueError, ValidationError) as exc:
            return fmt_err(str(exc), "fix the named field; nothing was saved (pass overwrite=true to replace an existing theme)")
        except Exception as exc:
            return fmt_err(str(exc), "check project_id")
        warnings = contrast_warnings(spec)
        lines = [
            f"theme: {spec.name}", f"file: {saved}", f"mode: {spec.mode}",
            f"backdrop: {spec.backdrop.style}{' (animated)' if spec.backdrop.animated else ''}",
            f"fonts: {', '.join(f'{role}={value}' for role, value in spec.font_files.items()) or 'CSS families'}",
            f"brand overrides: {'kept' if keep_brand else 'cleared'}", *warnings,
        ]
        return (fmt_warn if warnings else fmt_ok)("Project theme set", lines, {"theme": spec.name, "file": str(saved), "warnings": warnings})

    from demo_studio_mcp import theme_tools as _self

    _self.demo_set_project_theme = demo_set_project_theme
    _self.demo_list_themes = demo_list_themes
    _self.demo_create_theme = demo_create_theme
    _self.demo_preview_theme = demo_preview_theme
    _self.demo_delete_theme = demo_delete_theme


def _projects_using(store: ProjectStore, name: str) -> list[Project]:
    try:
        projects = store.list_projects()
    except Exception:
        return []
    return [
        project for project in projects
        if project.settings.theme == name or any(getattr(scene, "theme_override", None) == name for scene in project.scenes)
    ]
