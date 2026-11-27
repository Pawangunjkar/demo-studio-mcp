"""
Data models for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Pydantic models for projects, scenes, flow specs, and render jobs.
Themes live in themes.py. Resolution must match the aspect ratio.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, Field, model_validator

RENDERER_VERSION = "7"

# Colours older projects stored as "brand"; equal to the theme, so they are dropped on load.
BRAND_DEFAULTS: dict[str, dict[str, str]] = {
    "saas-dark": {"primary": "#6366F1", "accent": "#22D3EE", "text": "#F8FAFC", "background": "#0B1020"},
    "saas-light": {"primary": "#4F46E5", "accent": "#0891B2", "text": "#0F172A", "background": "#F8FAFC"},
    "terminal": {"primary": "#22C55E", "accent": "#A3E635", "text": "#D1FAE5", "background": "#0C0F0A"},
    "minimal": {"primary": "#E5E5E5", "accent": "#F5F5F5", "text": "#FAFAFA", "background": "#111111"},
}

ALLOWED_RESOLUTIONS: dict[str, list[tuple[int, int]]] = {
    "16:9": [(1920, 1080), (1280, 720)],
    "9:16": [(1080, 1920)],
    "1:1": [(1080, 1080)],
}
ALLOWED_FPS = {24, 30, 60}
BUILTIN_ICONS = {
    "browser",
    "gateway",
    "server",
    "database",
    "queue",
    "cloud",
    "user",
    "lock",
    "cache",
    "function",
    "generic",
}
MAX_FLOW_NODES = 12
WARN_FLOW_NODES = 8


COLOR_PATTERN = (
    r"^(#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})"
    r"|rgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*(?:,\s*(?:0|1|0?\.\d+)\s*)?\))$"
)
Color = Annotated[str, Field(pattern=COLOR_PATTERN)]
THEME_NAME_PATTERN = r"^[a-z0-9][a-z0-9-]{0,63}$"
LEGACY_FONT = "Inter, Segoe UI, Arial, sans-serif"
UNSAFE_FONT = r"[;{}<>\\]"
BACKDROP_STYLES = (
    "solid", "gradient", "radial", "mesh", "aurora", "grid", "dots",
    "blueprint", "waves", "particles", "bokeh", "noise", "stripes",
)


class Brand(BaseModel):
    """Project colour overrides on top of the project theme. None keeps the theme's colour."""

    primary: Color | None = None
    accent: Color | None = None
    text: Color | None = None
    background: Color | None = None


class Backdrop(BaseModel):
    """Procedural scene background. Colours default to the theme's primary, accent, and second background."""

    model_config = {"extra": "forbid"}

    style: Literal[BACKDROP_STYLES] = "solid"  # type: ignore[valid-type]
    colors: list[Color] = Field(default_factory=list, max_length=4)
    angle: float = Field(default=135, ge=0, le=360)
    intensity: float = Field(default=0.5, ge=0, le=1)
    animated: bool = False
    speed: float = Field(default=1.0, ge=0.1, le=4)
    vignette: bool = False
    grain: bool = False


class NodeStyle(BaseModel):
    model_config = {"extra": "forbid"}

    shape: Literal["rounded", "pill", "sharp"] = "rounded"
    fill: Literal["solid", "glass", "outline", "gradient", "tinted"] = "solid"
    border_width: float = Field(default=1.0, ge=0, le=6)
    glow: bool = True


class EdgeStyle(BaseModel):
    model_config = {"extra": "forbid"}

    curve: Literal["bezier", "straight", "elbow"] = "bezier"
    dash: Literal["solid", "dashed", "dotted"] = "solid"
    width: float = Field(default=3.0, ge=1, le=8)
    arrow: bool = False
    flow: bool = False


class PacketStyle(BaseModel):
    model_config = {"extra": "forbid"}

    shape: Literal["dot", "square", "diamond", "ring"] = "dot"
    size: float = Field(default=1.0, ge=0.5, le=2.5)
    glow: bool = True


FLOW_STYLE_PARTS = {"node": NodeStyle, "edge": EdgeStyle, "packet": PacketStyle}


def check_partial(model: type[BaseModel], value: dict[str, Any] | None, label: str) -> dict[str, Any] | None:
    """Validate a partial style override (only the keys given) and return it unchanged."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    model.model_validate(value)
    return value


def check_flow_style(style: dict[str, Any] | None) -> None:
    if style is None:
        return
    if not isinstance(style, dict):
        raise ValueError("style must be a JSON object with node, edge, and/or packet")
    unknown = sorted(set(style) - set(FLOW_STYLE_PARTS))
    if unknown:
        raise ValueError(f"style accepts node, edge, and packet, not {', '.join(unknown)}")
    for key, part in style.items():
        check_partial(FLOW_STYLE_PARTS[key], part, f"style.{key}")


class Transition(BaseModel):
    type: Literal["fade", "wipeleft", "slideup", "none"] = "fade"
    duration_sec: float = 0.5


class Settings(BaseModel):
    theme: str = Field(default="saas-dark", pattern=THEME_NAME_PATTERN)
    brand: Brand = Field(default_factory=Brand)
    font_family: str | None = None
    backdrop: dict[str, Any] | None = None
    flow_style: dict[str, Any] | None = None
    aspect_ratio: Literal["16:9", "9:16", "1:1"] = "16:9"
    resolution: tuple[int, int] = (1920, 1080)
    fps: Literal[24, 30, 60] = 30
    default_voice: str = "en-US-AriaNeural"
    scene_padding_before_sec: float = 0.4
    scene_padding_after_sec: float = 0.6
    min_scene_duration_sec: float = 2.0
    transition: Transition = Field(default_factory=Transition)

    @model_validator(mode="before")
    @classmethod
    def drop_legacy_defaults(cls, data: Any) -> Any:
        """Older projects stored the theme's own colours and the default font; treat those as no override."""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        brand = data.get("brand")
        if isinstance(brand, dict) and brand == BRAND_DEFAULTS.get(data.get("theme", "saas-dark")):
            data["brand"] = {}
        if data.get("font_family") == LEGACY_FONT:
            data["font_family"] = None
        return data

    @model_validator(mode="after")
    def valid_overrides(self) -> "Settings":
        check_partial(Backdrop, self.backdrop, "backdrop")
        check_flow_style(self.flow_style)
        if self.font_family is not None and (len(self.font_family) > 160 or re.search(UNSAFE_FONT, self.font_family)):
            raise ValueError("font_family must be a plain CSS font list without ; { } < > or backslashes")
        return self

    @model_validator(mode="after")
    def resolution_matches_aspect(self) -> "Settings":
        pair = (int(self.resolution[0]), int(self.resolution[1]))
        allowed = ALLOWED_RESOLUTIONS[self.aspect_ratio]
        if pair not in allowed:
            raise ValueError(
                f"resolution {pair[0]}x{pair[1]} does not match aspect_ratio {self.aspect_ratio}. "
                f"Allowed: {', '.join(f'{w}x{h}' for w, h in allowed)}"
            )
        if self.fps not in ALLOWED_FPS:
            raise ValueError("fps must be 24, 30, or 60")
        self.resolution = pair
        return self


class WordTiming(BaseModel):
    text: str
    start_sec: float
    end_sec: float
    estimated: bool = False


class NormPoint(BaseModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)


class PixelRect(BaseModel):
    x: float
    y: float
    w: float
    h: float
    label: str | None = None
    color: str | None = None


class Callout(BaseModel):
    x: float
    y: float
    text: str


class KenBurns(BaseModel):
    mode: Literal["auto", "manual"] = "auto"
    start_scale: float = 1.0
    end_scale: float = 1.12


class ZoomRegion(BaseModel):
    """Times are seconds into the trimmed clip, before the speed change. x, y, w, h are source pixels."""

    start_sec: float = Field(ge=0)
    end_sec: float
    x: float = Field(ge=0)
    y: float = Field(ge=0)
    w: float = Field(gt=0)
    h: float = Field(gt=0)

    @model_validator(mode="after")
    def ordered(self) -> "ZoomRegion":
        if self.end_sec <= self.start_sec:
            raise ValueError("zoom region end_sec must be greater than start_sec")
        return self


def check_zoom_regions(regions: list[ZoomRegion]) -> list[ZoomRegion]:
    """Return regions sorted by start time. Overlapping regions are rejected."""
    ordered = sorted(regions, key=lambda region: region.start_sec)
    for previous, current in zip(ordered, ordered[1:]):
        if current.start_sec < previous.end_sec - 1e-6:
            raise ValueError(
                f"zoom regions overlap ({previous.start_sec}-{previous.end_sec}s and {current.start_sec}-{current.end_sec}s)"
            )
    return ordered


BadgeCase = Literal["auto", "upper", "as_typed"]


def display_badge(text: str | None, case: str = "auto") -> str:
    """auto uppercases a badge unless a word mixes cases on purpose (for example "aOS" or "iPhone")."""
    value = (text or "").strip()
    if case == "as_typed":
        return value
    if case == "upper":
        return value.upper()
    words = [word for word in value.split() if any(char.isalpha() for char in word)]
    plain = all(
        word == word.lower() or word == word.upper() or (word[:1].isupper() and word[1:] == word[1:].lower())
        for word in words
    )
    return value.upper() if plain else value


class FlowNode(BaseModel):
    id: str
    label: str
    icon: str = "generic"
    group: str | None = None
    subtitle: str | None = None
    position: NormPoint | None = None


class FlowGroup(BaseModel):
    id: str
    label: str
    color: str | None = None


class FlowEdge(BaseModel):
    id: str
    from_node: str = Field(alias="from")
    to: str
    label: str | None = None
    packets: int = 1

    model_config = {"populate_by_name": True}


class StepAt(BaseModel):
    sentence: int | None = None
    time_sec: float | None = None

    @model_validator(mode="after")
    def one_clock(self) -> "StepAt":
        if (self.sentence is None) == (self.time_sec is None):
            raise ValueError("steps[].at needs exactly one of sentence or time_sec")
        return self


class FlowStep(BaseModel):
    at: StepAt
    activate: list[str] = Field(default_factory=list)
    reveal_edges: list[str] = Field(default_factory=list)
    send_packets: list[str] = Field(default_factory=list)
    camera: str | None = None
    caption: str | None = None


FLOW_LAYOUTS = ("left_to_right", "right_to_left", "top_to_bottom", "bottom_to_top", "radial", "auto")


class FlowSpec(BaseModel):
    layout: Literal[FLOW_LAYOUTS] = "left_to_right"  # type: ignore[valid-type]
    camera_mode: Literal["guided", "static"] = "guided"
    nodes: list[FlowNode]
    groups: list[FlowGroup] = Field(default_factory=list)
    edges: list[FlowEdge] = Field(default_factory=list)
    steps: list[FlowStep] = Field(default_factory=list)
    style: dict[str, Any] | None = None

    @model_validator(mode="after")
    def valid_style(self) -> "FlowSpec":
        check_flow_style(self.style)
        return self


class SceneBase(BaseModel):
    scene_id: str
    title: str
    narration_script: str | None = None
    narration_source: Literal["tts", "imported", "none"] = "none"
    audio_path: str | None = None
    transcript_path: str | None = None
    duration_sec: float | None = None
    word_timings: list[WordTiming] = Field(default_factory=list)
    status: Literal["pending", "rendered", "error"] = "pending"
    content_hash: str | None = None
    clip_path: str | None = None
    error: str | None = None
    theme_override: str | None = Field(default=None, pattern=THEME_NAME_PATTERN)


class BackgroundMixin(BaseModel):
    """Background for title, summary, and flow scenes.

    background_path (image or video) wins over backdrop. backdrop is a partial override of the
    theme's procedural backdrop, for example {"style": "aurora", "animated": true}.
    """

    background_path: str | None = None
    background_dim: float = Field(default=0.55, ge=0, le=0.95)
    backdrop: dict[str, Any] | None = None

    @model_validator(mode="after")
    def valid_backdrop(self):
        check_partial(Backdrop, self.backdrop, "backdrop")
        return self


class TitleScene(SceneBase, BackgroundMixin):
    type: Literal["title"] = "title"
    subtitle: str | None = None
    badge_text: str | None = None
    badge_case: BadgeCase = "auto"
    style: Literal["intro", "section", "outro"] = "intro"
    layout: Literal["center", "left", "split"] | None = None
    requested_duration_sec: float | None = None


class SummaryScene(SceneBase, BackgroundMixin):
    type: Literal["summary"] = "summary"
    subtitle: str | None = None
    badge_text: str | None = None
    badge_case: BadgeCase = "auto"
    bullets: list[str] = Field(default_factory=list)
    layout: Literal["list", "cards"] = "list"
    requested_duration_sec: float | None = None


class FlowScene(SceneBase, BackgroundMixin):
    type: Literal["flow"] = "flow"
    flow_spec: FlowSpec


class ScreenshotScene(SceneBase):
    type: Literal["screenshot"] = "screenshot"
    image_path: str
    window_frame: Literal["macos", "browser", "none"] = "none"
    zoom_target: PixelRect | None = None
    highlights: list[PixelRect] = Field(default_factory=list)
    callouts: list[Callout] = Field(default_factory=list)
    ken_burns: KenBurns = Field(default_factory=KenBurns)
    requested_duration_sec: float | None = None


class VideoClipScene(SceneBase):
    type: Literal["video_clip"] = "video_clip"
    video_path: str
    start_sec: float = 0
    end_sec: float | None = None
    speed: float = Field(default=1.0, ge=0.25, le=4.0)
    speed_mode: Literal["fixed", "fit"] = "fixed"
    mute_original_audio: bool = True
    zoom_regions: list[ZoomRegion] = Field(default_factory=list)

    @model_validator(mode="after")
    def valid_zooms(self) -> "VideoClipScene":
        self.zoom_regions = check_zoom_regions(self.zoom_regions)
        if self.end_sec is not None and self.end_sec <= self.start_sec:
            raise ValueError("end_sec must be greater than start_sec")
        return self


class WebAction(BaseModel):
    type: Literal["goto", "click", "fill", "press", "scroll", "hover", "wait", "wait_for"]
    url: str | None = None
    selector: str | None = None
    text: str | None = None
    key: str | None = None
    dy: float | None = None
    ms: int | None = None
    timeout_ms: int = 10000


class WebRecordingScene(SceneBase):
    type: Literal["web_recording"] = "web_recording"
    url: str
    actions: list[WebAction] = Field(default_factory=list)
    viewport: tuple[int, int] = (1280, 720)
    recording_path: str | None = None


Scene = Annotated[
    Union[TitleScene, SummaryScene, FlowScene, ScreenshotScene, VideoClipScene, WebRecordingScene],
    Field(discriminator="type"),
]


class Project(BaseModel):
    schema_version: int = 1
    project_id: str
    name: str
    created_at: str
    updated_at: str
    settings: Settings
    scenes: list[Scene] = Field(default_factory=list)
    folder: str
    project_audio_path: str | None = None
    project_transcript_path: str | None = None


class RenderJob(BaseModel):
    job_id: str
    project_id: str
    state: Literal["queued", "running", "succeeded", "failed", "cancelled"] = "queued"
    stage: Literal["waiting_for_slot", "validating", "tts", "rendering_scenes", "composing", "captions", "done"] = "validating"
    queue_position: int | None = None
    owner_pid: int | None = None
    owner_host: str | None = None
    percent: float = 0
    current_scene_id: str | None = None
    scenes_cached: int = 0
    scenes_rendered: int = 0
    output_mp4: str | None = None
    output_srt: str | None = None
    output_vtt: str | None = None
    error: str | None = None
    log_path: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    cancel_requested: bool = False
    voice: str | None = None
    tts_provider: str = "edge"
    burn_subtitles: bool = False
    caption_style: Literal["lower_third", "word_highlight"] = "lower_third"
    transition_type: Literal["fade", "wipeleft", "slideup", "none"] | None = None
    bg_music_path: str | None = None
    write_vtt: bool = False
    overwrite: bool = False


def theme_css(name: str, brand: Brand | None = None) -> dict[str, str]:
    """CSS variables for any registered, generated, or custom theme, with brand overrides applied."""
    from demo_studio_mcp.themes import css_variables, resolve_theme

    return css_variables(resolve_theme(name), brand)


def parse_scene(data: dict[str, Any]) -> Scene:
    scene_type = data.get("type")
    model = {
        "title": TitleScene,
        "summary": SummaryScene,
        "flow": FlowScene,
        "screenshot": ScreenshotScene,
        "video_clip": VideoClipScene,
        "web_recording": WebRecordingScene,
    }.get(scene_type)
    if model is None:
        raise ValueError(f"unknown scene type {scene_type!r}")
    return model.model_validate(data)


def default_resolution(aspect_ratio: str) -> tuple[int, int]:
    return ALLOWED_RESOLUTIONS[aspect_ratio][0]
