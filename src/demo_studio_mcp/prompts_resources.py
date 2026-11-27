"""
MCP prompts and resources for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Resources expose the storyboard and theme presets. Prompts tell the agent
how to plan a demo and how to design a flow spec.
"""

from __future__ import annotations

import json

from demo_studio_mcp.models import BACKDROP_STYLES, FLOW_LAYOUTS
from demo_studio_mcp.project_store import ProjectStore
from demo_studio_mcp.themes import BUILTIN, GENERATOR_HELP, MOODS, custom_themes


def register_prompts_resources(mcp, store: ProjectStore) -> None:
    """Register demo:// resources and the two planning prompts."""

    @mcp.resource("demo://projects")
    def projects_resource() -> str:
        """JSON list of projects under the data root."""
        rows = [
            {
                "project_id": project.project_id,
                "name": project.name,
                "scenes": len(project.scenes),
                "updated_at": project.updated_at,
            }
            for project in store.list_projects()
        ]
        return json.dumps(rows, indent=2)

    @mcp.resource("demo://project/{project_id}/storyboard")
    def storyboard_resource(project_id: str) -> str:
        """Markdown storyboard: scene table, then each narration script."""
        project = store.load(project_id)
        lines = [
            f"# {project.name}",
            "",
            "| # | Scene | Type | Title | Duration | Status |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for index, scene in enumerate(project.scenes, start=1):
            duration = f"{scene.duration_sec:.1f}s" if scene.duration_sec else "-"
            lines.append(f"| {index} | {scene.scene_id} | {scene.type} | {scene.title} | {duration} | {scene.status} |")
        lines.append("")
        for index, scene in enumerate(project.scenes, start=1):
            lines.append(f"## {index}. {scene.title}")
            lines.append(scene.narration_script or "(no narration)")
            lines.append("")
        return "\n".join(lines)

    @mcp.resource("demo://presets/themes")
    def themes_resource() -> str:
        """JSON of every curated and custom theme, plus how to build generated themes."""
        specs = {**BUILTIN, **custom_themes()}
        payload = {
            "themes": {name: spec.model_dump(mode="json", exclude_none=True) for name, spec in specs.items()},
            "generated": GENERATOR_HELP,
        }
        return json.dumps(payload, indent=2)

    @mcp.prompt()
    def plan_demo_from_codebase(repo_path: str = "", audience: str = "developers", length_sec: int = 90) -> str:
        """Plan a software demo from a repository, then create the storyboard with demo tools."""
        return f"""You are planning a software demo video with the demo-studio MCP server.

Repository: {repo_path or "(the project open in this workspace)"}
Audience: {audience}
Target length: about {length_sec} seconds. Narration pace is about 130 words per minute.

Do this in order:
1. Map the architecture from the file tree and README. Note entry points, services, data stores, and external APIs. Do not read every file.
2. Choose 3 to 6 flows worth showing.
3. Write narration at about 130 words per minute. One idea per sentence. Do not use jargon you have not just explained.
4. Plan the scenes: an intro title, one flow diagram per key flow, a screenshot or web recording per UI moment, and an outro. Pick a look that fits the audience (demo_list_themes; preview with demo_preview_theme) and vary diagram layout and style where it helps the story.
5. Show the plan as a numbered list. Then call demo_create_project and the demo_add_* tools in that order. Call demo_preview_frame on each flow scene before demo_render_project.
6. Leave burn_subtitles at its default, false. The voice carries the explanation. The SRT sidecar is still written. Burn captions only when the video must be watched muted.
"""

    @mcp.prompt()
    def design_animated_flow(system_description: str = "") -> str:
        """Design one FlowSpec and validate it before adding a scene."""
        example = {
            "layout": "left_to_right",
            "nodes": [
                {"id": "client", "label": "Web Client", "icon": "browser", "group": "frontend", "subtitle": "React"},
                {"id": "api", "label": "API Gateway", "icon": "gateway", "group": "edge"},
                {"id": "svc", "label": "Order Service", "icon": "server", "group": "backend"},
                {"id": "db", "label": "PostgreSQL", "icon": "database", "group": "data"},
            ],
            "groups": [
                {"id": "frontend", "label": "Frontend", "color": "#22D3EE"},
                {"id": "backend", "label": "Backend", "color": "#6366F1"},
            ],
            "edges": [
                {"id": "e1", "from": "client", "to": "api", "label": "HTTPS", "packets": 2},
                {"id": "e2", "from": "api", "to": "svc", "label": "gRPC", "packets": 2},
                {"id": "e3", "from": "svc", "to": "db", "label": "SQL", "packets": 1},
            ],
            "camera_mode": "guided",
            "steps": [
                {"at": {"sentence": 0}, "activate": ["client"], "camera": "client", "caption": "Place order"},
                {"at": {"sentence": 1}, "activate": ["api"], "reveal_edges": ["e1"], "send_packets": ["e1"], "camera": "api", "caption": "Gateway"},
                {"at": {"sentence": 2}, "activate": ["svc", "db"], "reveal_edges": ["e2", "e3"], "send_packets": ["e2", "e3"], "camera": "svc", "caption": "Stored"},
            ],
        }
        return f"""Design one animated architecture diagram for this system:

{system_description or "Describe the system in a few sentences, then design the diagram."}

Output one FlowSpec JSON object:
- at most 8 nodes
- unique node and edge ids
- icons from this set: browser, gateway, server, database, queue, cloud, user, lock, cache, function, generic
- 3 to 6 steps aligned to narration sentences (at.sentence is zero-based)
- step captions are optional and only 2 to 6 words, such as "Order saved". Put the explanation in the narration, not on screen. Leave caption off when the diagram labels are enough.
- camera_mode is optional. "guided" (default) opens on the whole diagram, zooms toward each step, then returns to the overview. "static" keeps every node in frame and does not zoom.
- layout is one of {", ".join(FLOW_LAYOUTS)}. Pick the direction that reads naturally: left_to_right for request paths, top_to_bottom for pipelines and layers, radial for one hub (an event bus, a platform core) with spokes, right_to_left or bottom_to_top for right-to-left reading or upward data flows.
- style is optional and restyles only this diagram: {{"node": {{"shape": "rounded|pill|sharp", "fill": "solid|glass|outline|gradient|tinted", "border_width": 1, "glow": true}}, "edge": {{"curve": "bezier|straight|elbow", "dash": "solid|dashed|dotted", "width": 3, "arrow": true, "flow": true}}, "packet": {{"shape": "dot|square|diamond|ring", "size": 1, "glow": true}}}}. Elbow edges with arrows read as formal architecture; bezier with flowing packets reads as live traffic.
- the last step stays on screen until the scene ends

Call demo_validate_flow_spec before demo_add_flow_diagram_scene.

Example:
{json.dumps(example, indent=2)}
"""

    @mcp.prompt()
    def design_theme(brand: str = "", mood: str = "", audience: str = "") -> str:
        """Design a custom visual theme (palette, backdrop, diagram style) and apply it."""
        return f"""Design a visual theme for a Demo Studio video.

Brand or product: {brand or "(not given; ask for a brand colour or pick one that fits)"}
Mood: {mood or "(pick one: " + ", ".join(MOODS) + ")"}
Audience: {audience or "(general)"}

Steps:
1. Call demo_list_themes. If a curated theme already fits, use it, optionally with brand colours via demo_update_project_settings.
2. Otherwise try generated themes first, since they need no setup: gen-<rrggbb>-dark or -light, with an optional harmony (analogous, complementary, triadic, split, mono) and backdrop ({", ".join(BACKDROP_STYLES)}), or mood-<mood>-dark/light.
3. Preview two or three candidates with demo_preview_theme(theme, kind="flow") and kind="title". Look at the PNGs and pick one.
4. To keep it, call demo_create_theme with extends or base_color, then override palette, backdrop, node_style, edge_style, packet_style, fonts, title_layout. Fix any low-contrast warning it reports.
5. Apply it with demo_update_project_settings(project_id, theme=...). Use theme_override on single scenes for contrast, such as a split-layout title in a bolder theme.

Guidelines: animated backdrops look premium but should stay subtle (intensity 0.4 to 0.65). Keep text contrast at 4.5:1 or more. Use one accent colour for motion (edges, packets) and the primary colour for emphasis.
"""

    @mcp.prompt()
    def plan_presentation_from_demo(project_id: str = "", audience: str = "engineering leadership") -> str:
        """Turn a storyboard into a professional PowerPoint summary deck with demo_export_presentation."""
        return f"""You are building an executive/technical PowerPoint summary deck from a Demo Studio project.

Project: {project_id or "(call demo_list_projects to pick the project_id)"}
Audience: {audience}

Steps:
1. Inspect the storyboard using demo_get_project(project_id).
2. Add or refine concise takeaway slides with demo_add_summary_slide(project_id, title, bullets, layout="cards") so key architecture decisions, metrics, or next steps stand out cleanly.
3. Ensure each scene has clear, presentation-ready narration_script text (exported into PowerPoint Speaker Notes). Use demo_update_scene to tighten notes if needed.
4. Export the .pptx deck with demo_export_presentation(project_id, flow_mode="overview", include_agenda=True, include_notes=True) — or flow_mode="step_by_step" when presenting each flow transition on its own slide.
"""
