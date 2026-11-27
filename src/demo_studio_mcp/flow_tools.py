"""
Flow diagram tools for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Validates a FlowSpec and appends a flow scene. Layout is computed for the
summary and again at render time.
"""

from __future__ import annotations

import json
from typing import Annotated

from mcp_types import ToolAnnotations
from pydantic import Field, ValidationError

from demo_studio_mcp.flow_layout import layout_flow, summary
from demo_studio_mcp.models import BUILTIN_ICONS, MAX_FLOW_NODES, WARN_FLOW_NODES, FlowScene, FlowSpec
from demo_studio_mcp.project_store import ProjectStore, fmt_err, fmt_ok, fmt_warn

_PROJECT = "Project id returned by demo_create_project or demo_list_projects."
_READ = ToolAnnotations(read_only_hint=True)


def validate_flow_payload(raw: str | dict) -> tuple[FlowSpec | None, list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    data = raw if isinstance(raw, dict) else None
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            return None, [f"flow_spec is not valid JSON ({exc})"], []
    if not isinstance(data, dict):
        return None, ["flow_spec must be a JSON object"], []
    nodes = data.get("nodes") or []
    if not isinstance(nodes, list) or not nodes:
        errors.append("nodes must be a non-empty list")
    ids = [node.get("id") for node in nodes if isinstance(node, dict)]
    if len(ids) != len(set(ids)):
        errors.append("nodes contain a duplicate id")
    if len(nodes) > MAX_FLOW_NODES:
        errors.append(f"nodes has {len(nodes)} items; the maximum is {MAX_FLOW_NODES}")
    elif len(nodes) > WARN_FLOW_NODES:
        warnings.append(f"nodes has {len(nodes)} items; diagrams stay clearer with {WARN_FLOW_NODES} or fewer")
    known = set(ids)
    for index, node in enumerate(nodes):
        if not isinstance(node, dict):
            errors.append(f"nodes[{index}] must be an object")
            continue
        icon = node.get("icon") or "generic"
        if icon not in BUILTIN_ICONS:
            warnings.append(f"nodes[{index}].icon {icon!r} is unknown and will use generic")
            node["icon"] = "generic"
    edges = data.get("edges") or []
    edge_ids = []
    for index, edge in enumerate(edges):
        if not isinstance(edge, dict):
            errors.append(f"edges[{index}] must be an object")
            continue
        edge_ids.append(edge.get("id"))
        if edge.get("from") not in known:
            errors.append(f"edges[{index}].from does not match a node")
        if edge.get("to") not in known:
            errors.append(f"edges[{index}].to does not match a node")
    if len(edge_ids) != len(set(edge_ids)):
        errors.append("edges contain a duplicate id")
    known_edges = set(edge_ids)
    for index, step in enumerate(data.get("steps") or []):
        if not isinstance(step, dict):
            errors.append(f"steps[{index}] must be an object")
            continue
        for node_id in step.get("activate") or []:
            if node_id not in known:
                errors.append(f"steps[{index}].activate references missing node {node_id}")
        if step.get("camera") and step["camera"] not in known:
            errors.append(f"steps[{index}].camera references missing node {step['camera']}")
        for edge_id in (step.get("reveal_edges") or []) + (step.get("send_packets") or []):
            if edge_id not in known_edges:
                errors.append(f"steps[{index}] references missing edge {edge_id}")
    mode = data.get("camera_mode", "guided")
    if mode not in ("guided", "static"):
        errors.append("camera_mode must be guided or static")
    if errors:
        return None, errors, warnings
    try:
        spec = FlowSpec.model_validate(data)
    except ValidationError as exc:
        return None, [err["loc"][0].__str__() + ": " + err["msg"] if False else _fmt_error(err) for err in exc.errors()], warnings
    return spec, [], warnings


def _fmt_error(err: dict) -> str:
    loc = ".".join(str(part) for part in err.get("loc", ()))
    return f"{loc}: {err.get('msg')}"


def register_flow_tools(mcp, store: ProjectStore) -> None:
    """Register flow validation and scene creation."""

    # ============================================================
    # CATEGORY 4: Flow Diagram Scenes (2 tools)
    # ============================================================

    @mcp.tool(annotations=_READ, structured_output=False)
    def demo_validate_flow_spec(
        flow_spec: Annotated[str, Field(description="FlowSpec JSON object.")],
    ) -> str:
        """
        Check a flow spec without saving it.

        Returns errors, warnings, and a layout summary. Unknown icons become generic.

        Example:
            demo_validate_flow_spec(flow_spec='{"layout":"left_to_right","nodes":[{"id":"a","label":"A"}]}')
        """
        spec, errors, warnings = validate_flow_payload(flow_spec)
        if errors:
            return fmt_err("; ".join(errors), "fix the named field and validate again")
        assert spec is not None
        laid = summary(layout_flow(spec, 1920, 1080))
        head = fmt_warn if warnings else fmt_ok
        lines = [f"nodes: {len(spec.nodes)}", f"edges: {len(spec.edges)}", f"direction: {laid['direction']}"]
        lines.extend(warnings)
        return head("Flow spec is valid" if not warnings else "Flow spec is valid with warnings", lines, {"warnings": warnings, "layout": laid})

    @mcp.tool(structured_output=False)
    def demo_add_flow_diagram_scene(
        project_id: Annotated[str, Field(description=_PROJECT)],
        title: Annotated[str, Field(description="Scene title.")],
        flow_spec: Annotated[str, Field(description="FlowSpec JSON object.")],
        narration_script: Annotated[str | None, Field(description="Spoken script. Align steps to sentence indexes.")] = None,
        theme: Annotated[str | None, Field(description="Optional theme for this scene only: any name from demo_list_themes, or gen-<rrggbb>-dark, mood-tech-dark, and so on.")] = None,
        background_path: Annotated[
            str | None,
            Field(description="Optional image or video behind the diagram. It is copied into the project."),
        ] = None,
        background_dim: Annotated[float, Field(description="Theme-colour cover over the background, 0 to 0.95.")] = 0.55,
        backdrop: Annotated[str | None, Field(description='Optional JSON backdrop override, e.g. {"style": "grid", "animated": true}.')] = None,
        insert_at: Annotated[int | None, Field(description="Storyboard position: 0 = first scene. Omit to append at the end.")] = None,
    ) -> str:
        """
        Append a flow diagram scene.

        The spec is validated first. Nothing is added when validation fails.
        camera_mode "static" keeps the whole diagram framed for the full scene.
        layout: left_to_right, right_to_left, top_to_bottom, bottom_to_top, radial (hub in the
        centre), or auto. flow_spec.style restyles this diagram, for example
        {"node": {"shape": "pill", "fill": "glass"}, "edge": {"curve": "elbow", "dash": "dashed",
        "arrow": true, "flow": true}, "packet": {"shape": "diamond"}}.

        Example:
            demo_add_flow_diagram_scene(project_id="acme-api-3f9a1c", title="Checkout", flow_spec="{...}", theme="blueprint")
        """
        spec, errors, warnings = validate_flow_payload(flow_spec)
        if errors or spec is None:
            return fmt_err("; ".join(errors) or "invalid flow_spec", "run demo_validate_flow_spec and fix the named field")
        try:
            from demo_studio_mcp.scene_tools import background_asset, check_theme
            from demo_studio_mcp.theme_tools import parse_json_object

            check_theme(theme)
            extra = parse_json_object(backdrop, "backdrop") or None
        except ValueError as exc:
            return fmt_err(str(exc), "call demo_list_themes, and pass backdrop as a JSON object")
        try:
            project = store.load(project_id)
            scene = FlowScene(
                scene_id=store.new_scene_id(),
                title=title,
                flow_spec=spec,
                narration_script=narration_script,
                narration_source="tts" if narration_script else "none",
                theme_override=theme,
                background_path=background_asset(store, project, background_path),
                background_dim=background_dim,
                backdrop=extra,
            )
            from demo_studio_mcp.project_store import insert_scene

            position = insert_scene(project, scene, insert_at)
            store.save(project)
        except Exception as exc:
            return fmt_err(str(exc), "check project_id and the flow spec")
        lines = [f"scene_id: {scene.scene_id}", f"nodes: {len(spec.nodes)}", f"position: {position}"]
        lines.extend(warnings)
        payload = {"scene_id": scene.scene_id, "warnings": warnings, "position": position}
        if warnings:
            return fmt_warn("Flow scene added with warnings", lines, payload)
        return fmt_ok("Flow scene added", lines, payload)

    from demo_studio_mcp import flow_tools as _self
    _self.demo_validate_flow_spec = demo_validate_flow_spec
    _self.demo_add_flow_diagram_scene = demo_add_flow_diagram_scene
