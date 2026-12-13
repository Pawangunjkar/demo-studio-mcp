"""
Data models for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

Pydantic models for projects, scenes, flow specs, and render jobs.
Themes live in themes.py. Resolution must match the aspect ratio.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal, Union

from pydantic import AliasChoices, BaseModel, BeforeValidator, Field, model_validator

RENDERER_VERSION = "11"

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
    "blueprint", "waves", "particles", "bokeh", "noise", "stripes", "orbs",
)
COLOR_TOKENS = ("primary", "secondary", "accent", "success", "warning", "danger", "text", "muted")
COLOR_REF_PATTERN = COLOR_PATTERN[:-2] + "|" + "|".join(COLOR_TOKENS) + ")$"
ColorRef = Annotated[str, Field(pattern=COLOR_REF_PATTERN)]
RATE_PATTERN = r"^[+-]\d{1,3}%$"
PITCH_PATTERN = r"^[+-]\d{1,3}Hz$"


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
    dot_grid: bool = False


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


TRANSITIONS = (
    "fade", "fadeblack", "fadewhite", "fadegrays", "dissolve", "distance", "hblur", "pixelize", "zoomin", "radial",
    "wipeleft", "wiperight", "wipeup", "wipedown", "wipetl", "wipetr", "wipebl", "wipebr",
    "slideleft", "slideright", "slideup", "slidedown", "smoothleft", "smoothright", "smoothup", "smoothdown",
    "circleopen", "circleclose", "circlecrop", "rectcrop", "vertopen", "vertclose", "horzopen", "horzclose",
    "diagtl", "diagtr", "diagbl", "diagbr", "hlslice", "hrslice", "vuslice", "vdslice", "squeezeh", "squeezev",
    "none",
)
TRANSITION_ALIASES = {
    "cut": "none", "crossfade": "fade", "black": "fadeblack", "white": "fadewhite", "blur": "hblur", "zoom": "zoomin",
    "push": "smoothleft", "slide": "slideleft", "wipe": "wipeleft", "iris": "circleopen", "circle": "circleopen",
}
def transition_name(value: str) -> str:
    """Canonical transition name for a name or alias; raises ValueError for unknown names."""
    name = TRANSITION_ALIASES.get(value.strip().lower(), value.strip().lower())
    if name not in TRANSITIONS:
        raise ValueError(f"unknown transition {value!r}; use one of {', '.join(TRANSITIONS)} (or cut, zoom, blur, push, iris)")
    return name


def _transition_alias(value: object) -> object:
    return TRANSITION_ALIASES.get(value.strip().lower(), value.strip().lower()) if isinstance(value, str) else value


TransitionName = Annotated[Literal[TRANSITIONS], BeforeValidator(_transition_alias)]  # type: ignore[valid-type]


class Transition(BaseModel):
    type: TransitionName = "fade"
    duration_sec: float = 0.5


LOGO_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")


class Logo(BaseModel):
    """Brand logo drawn in a corner of the whole video (except hero cards, which show it large).

    size is the logo height as a fraction of the video height; margin is a fraction of the shorter side.
    corner=false keeps it out of the corner, so it only appears on hero cards.
    """

    model_config = {"extra": "forbid"}

    path: str
    position: Literal["top-left", "top-right", "bottom-left", "bottom-right"] = "bottom-right"
    size: float = Field(default=0.06, ge=0.02, le=0.25)
    opacity: float = Field(default=0.9, ge=0.1, le=1.0)
    margin: float = Field(default=0.035, ge=0.0, le=0.15)
    corner: bool = True

    @model_validator(mode="after")
    def raster(self) -> "Logo":
        if not self.path.lower().endswith(LOGO_SUFFIXES):
            raise ValueError(f"logo must be {', '.join(LOGO_SUFFIXES)} (convert SVG logos to PNG)")
        return self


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
    narration_mode: Literal["scene", "lines"] = "scene"
    line_gap_sec: float = Field(default=0.35, ge=0, le=5)
    pronunciations: dict[str, str] = Field(default_factory=dict)
    voice_rate: str = Field(default="+0%", pattern=RATE_PATTERN)
    voice_pitch: str = Field(default="+0Hz", pattern=PITCH_PATTERN)
    voice_volume: str = Field(default="+0%", pattern=RATE_PATTERN)
    kicker: str | None = Field(default=None, max_length=80)
    logo: Logo | None = None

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
        if len(self.pronunciations) > 200:
            raise ValueError("pronunciations holds at most 200 entries")
        for word, spoken in self.pronunciations.items():
            if not word.strip() or len(word) > 60 or len(spoken) > 120:
                raise ValueError(f"pronunciation {word!r}: the word must be 1-60 characters and the spoken form at most 120")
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
    """auto uppercases a badge unless a word mixes cases on purpose (for example "cloudOS" or "iPhone")."""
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
    """When something happens: a narration line ("sentence" or "line", 0-based) plus a fraction of it, or a time.

    {"sentence": 2, "frac": 0.5} is halfway through the third line; offset_sec nudges either clock.
    """

    model_config = {"extra": "forbid", "populate_by_name": True}

    sentence: int | None = Field(default=None, validation_alias=AliasChoices("sentence", "line"))
    time_sec: float | None = None
    frac: float = Field(default=0, ge=0, le=1)
    offset_sec: float = Field(default=0, ge=-30, le=30)

    @model_validator(mode="after")
    def one_clock(self) -> "StepAt":
        if (self.sentence is None) == (self.time_sec is None):
            raise ValueError("at needs exactly one of sentence (or line) or time_sec")
        return self


Anchor = StepAt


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
    narration_lines: list[str] | None = Field(default=None, max_length=40)
    voice: str | None = None
    voice_rate: str | None = Field(default=None, pattern=RATE_PATTERN)
    voice_pitch: str | None = Field(default=None, pattern=PITCH_PATTERN)
    voice_volume: str | None = Field(default=None, pattern=RATE_PATTERN)
    lead_sec: float | None = Field(default=None, ge=0, le=10)
    gap_sec: float | None = Field(default=None, ge=0, le=5)
    tail_sec: float | None = Field(default=None, ge=0, le=10)
    line_starts: list[float] = Field(default_factory=list)
    line_durations: list[float] = Field(default_factory=list)
    transition_in: TransitionName | None = None
    transition_sec: float | None = Field(default=None, ge=0.1, le=2.0)
    corner_logo: bool | None = None

    @model_validator(mode="after")
    def lines_match_script(self):
        if self.narration_lines is not None:
            lines = [line.strip() for line in self.narration_lines if line and line.strip()]
            self.narration_lines = lines or None
            if lines:
                self.narration_script = " ".join(lines)
        return self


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
    original_audio_volume: float = Field(default=1.0, ge=0, le=2)
    audio_fade_out_sec: float = Field(default=0.0, ge=0, le=5)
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


ID_PATTERN = r"^[A-Za-z][A-Za-z0-9_-]{0,31}$"


class Chip(BaseModel):
    """A short coloured label. color is a theme token (primary, accent, success, ...) or a CSS colour."""

    model_config = {"extra": "forbid"}

    text: str = Field(min_length=1, max_length=48)
    color: ColorRef | None = None
    icon: str | None = None
    filled: bool = False
    at: StepAt | None = None


class SlideHeader(BaseModel):
    """Chapter chip, title and subtitle at the top of a slide scene, with the project kicker at the right."""

    subtitle: str | None = Field(default=None, max_length=120)
    chapter: str | None = Field(default="auto", max_length=4)
    requested_duration_sec: float | None = Field(default=None, gt=0, le=600)


class ClipFocus(BaseModel):
    """Freeze the segment at at_frac of its time on screen, zoom into box (source pixels), and outline it."""

    model_config = {"extra": "forbid"}

    box: PixelRect
    at_frac: float = Field(default=0.5, ge=0.1, le=0.95)
    zoom_max: float = Field(default=1.55, ge=1.0, le=3.0)
    zoom_sec: float = Field(default=0.9, ge=0.2, le=3.0)
    color: ColorRef | None = None


class ClipSegment(BaseModel):
    """A piece of source video. crop is in source pixels and is grown to the window's aspect ratio.

    at sets when the segment starts on screen (default: the start of narration line k for segment k, 0.3 s early).
    The segment is retimed to fill the time until the next segment starts (fit=true), or plays at 1x and holds.
    With focus, the footage is retimed to end at focus.at_frac of that time, then the last frame zooms into the box.
    """

    model_config = {"extra": "forbid"}

    start_sec: float = Field(ge=0)
    end_sec: float
    crop: PixelRect | None = None
    video_path: str | None = None
    at: StepAt | None = None
    fit: bool = True
    focus: ClipFocus | None = None

    @model_validator(mode="after")
    def ordered(self) -> "ClipSegment":
        if self.end_sec <= self.start_sec:
            raise ValueError("segment end_sec must be greater than start_sec")
        return self


class HeroScene(SceneBase, BackgroundMixin):
    """Opening or closing card: kicker, two-line title (second line in the theme gradient), subtitle, chips, badge."""

    type: Literal["hero"] = "hero"
    kicker: str | None = Field(default=None, max_length=80)
    title_line2: str | None = Field(default=None, max_length=80)
    subtitle: str | None = Field(default=None, max_length=160)
    chips: list[Chip] = Field(default_factory=list, max_length=6)
    badge: Chip | None = None
    footer: str | None = Field(default=None, max_length=60)
    align: Literal["left", "center"] = "left"
    overlay: Literal["left", "center", "none"] | None = None
    video_start_sec: float = Field(default=0, ge=0)
    video_end_sec: float | None = None
    fade_out_sec: float = Field(default=0, ge=0, le=3)
    title_at: StepAt | None = None
    title2_at: StepAt | None = None
    subtitle_at: StepAt | None = None
    footer_at: StepAt | None = None
    requested_duration_sec: float | None = None
    logo_path: str | None = None
    show_logo: bool = True


class KeyCard(BaseModel):
    """A key-message card. value replaces text with a bold coloured line, for example "▼ $80.27 lower"."""

    model_config = {"extra": "forbid"}

    title: str = Field(min_length=1, max_length=60)
    text: str | None = Field(default=None, max_length=90)
    value: str | None = Field(default=None, max_length=40)
    value_color: ColorRef | None = None
    icon: str = "spark"
    color: ColorRef | None = None
    at: StepAt | None = None


class DemoSplitScene(SceneBase, SlideHeader):
    """App window playing cropped clip segments on one side, key-message cards lighting up on the other."""

    type: Literal["demo_split"] = "demo_split"
    video_path: str
    segments: list[ClipSegment] = Field(min_length=1, max_length=12)
    cards: list[KeyCard] = Field(default_factory=list, max_length=4)
    window_label: str | None = Field(default=None, max_length=48)
    window_status: str | None = Field(default="LIVE", max_length=32)
    window_side: Literal["left", "right"] = "left"
    crossfade_sec: float = Field(default=0.35, ge=0, le=1.5)
    backdrop: dict[str, Any] | None = None

    @model_validator(mode="after")
    def valid_backdrop(self):
        check_partial(Backdrop, self.backdrop, "backdrop")
        return self


class MultiClipScene(SceneBase):
    """Several source segments, each with its own crop, retimed to its narration line and crossfaded, full frame."""

    type: Literal["multi_clip"] = "multi_clip"
    video_path: str
    segments: list[ClipSegment] = Field(min_length=1, max_length=20)
    crossfade_sec: float = Field(default=0.35, ge=0, le=1.5)
    requested_duration_sec: float | None = Field(default=None, gt=0, le=600)

    @model_validator(mode="after")
    def no_focus(self) -> "MultiClipScene":
        if any(segment.focus for segment in self.segments):
            raise ValueError("segment focus is only available in demo_split scenes")
        return self


class StoryItem(BaseModel):
    model_config = {"extra": "forbid"}

    text: str = Field(min_length=1, max_length=48)
    icon: str | None = None
    color: ColorRef | None = None
    tag: str | None = Field(default=None, max_length=12)
    muted: bool = False


class StoryCard(BaseModel):
    """A card in a story diagram. Cards with items are drawn larger; badge sits at the bottom (for example a lock)."""

    model_config = {"extra": "forbid"}

    id: str = Field(pattern=ID_PATTERN)
    title: str = Field(min_length=1, max_length=40)
    subtitle: str | None = Field(default=None, max_length=60)
    icon: str | None = None
    color: ColorRef | None = None
    items: list[StoryItem] = Field(default_factory=list, max_length=5)
    badge: Chip | None = None
    at: StepAt | None = None


class StoryLink(BaseModel):
    """Request lane (left to right) and response lane (right to left) between two neighbouring cards."""

    model_config = {"extra": "forbid", "populate_by_name": True}

    id: str = Field(pattern=ID_PATTERN)
    from_card: str = Field(alias="from")
    to: str
    response: bool = True


class Burst(BaseModel):
    """count glowing dots travelling along a link lane, interval_sec apart."""

    model_config = {"extra": "forbid"}

    link: str
    direction: Literal["request", "response"] = "request"
    count: int = Field(default=1, ge=1, le=16)
    color: ColorRef | None = None
    interval_sec: float = Field(default=0.32, ge=0.05, le=3)
    travel_sec: float = Field(default=0.6, ge=0.1, le=4)
    delay_sec: float = Field(default=0, ge=0, le=10)
    counter: str | None = None


class Bubble(BaseModel):
    """Speech bubble next to a card."""

    model_config = {"extra": "forbid"}

    id: str = Field(pattern=ID_PATTERN)
    text: str = Field(min_length=1, max_length=60)
    card: str
    position: Literal["above", "below"] = "above"
    color: ColorRef | None = None


class Counter(BaseModel):
    """A pill above a link counting the dots of bursts that name it, e.g. "{n} Classic calls"; final_text replaces it at the end."""

    model_config = {"extra": "forbid"}

    id: str = Field(pattern=ID_PATTERN)
    template: str = Field(default="{n}", max_length=40)
    final_text: str | None = Field(default=None, max_length=40)
    link: str
    color: ColorRef | None = None


class StoryStep(BaseModel):
    """At at: glow the focus cards (until the next step that sets focus), send bursts, show or hide elements."""

    model_config = {"extra": "forbid"}

    at: StepAt
    focus: list[str] | None = None
    send: list[Burst] = Field(default_factory=list)
    show: list[str] = Field(default_factory=list)
    hide: list[str] = Field(default_factory=list)
    thinking: str | None = None


class DetailItem(BaseModel):
    model_config = {"extra": "forbid"}

    title: str = Field(min_length=1, max_length=48)
    text: str | None = Field(default=None, max_length=90)
    icon: str | None = None
    color: ColorRef | None = None
    at: StepAt | None = None


class StoryZoom(BaseModel):
    """Camera move into one card, with a detail panel beside it: a tag pill, a heading, and items lighting up in turn.

    The rest of the diagram dims behind the panel. out_at zooms back out; without it the zoom holds to the end.
    """

    model_config = {"extra": "forbid"}

    card: str
    at: StepAt | None = None
    out_at: StepAt | None = None
    scale: float = Field(default=1.6, ge=1.1, le=2.5)
    side: Literal["auto", "left", "right"] = "auto"
    tag: str | None = Field(default=None, max_length=24)
    heading: str | None = Field(default=None, max_length=60)
    items: list[DetailItem] = Field(default_factory=list, max_length=4)


class StoryScene(SceneBase, SlideHeader):
    """Cards in a row joined by request/response lanes, with dot bursts, counters, speech bubbles and a takeaway banner.

    zoom moves the camera into one card and opens a detail panel beside it.
    """

    type: Literal["story"] = "story"
    cards: list[StoryCard] = Field(min_length=1, max_length=5)
    links: list[StoryLink] = Field(default_factory=list, max_length=4)
    bubbles: list[Bubble] = Field(default_factory=list, max_length=6)
    counters: list[Counter] = Field(default_factory=list, max_length=3)
    banner: list[Chip] = Field(default_factory=list, max_length=5)
    steps: list[StoryStep] = Field(default_factory=list, max_length=40)
    zoom: StoryZoom | None = None
    backdrop: dict[str, Any] | None = None

    @model_validator(mode="after")
    def valid_refs(self) -> "StoryScene":
        check_partial(Backdrop, self.backdrop, "backdrop")
        cards = [card.id for card in self.cards]
        if len(set(cards)) != len(cards):
            raise ValueError("card ids must be unique")
        if self.zoom is not None and self.zoom.card not in cards:
            raise ValueError(f"zoom: unknown card {self.zoom.card!r}")
        links = {link.id for link in self.links}
        for link in self.links:
            for end in (link.from_card, link.to):
                if end not in cards:
                    raise ValueError(f"link {link.id}: unknown card {end!r}")
            if abs(cards.index(link.from_card) - cards.index(link.to)) != 1:
                raise ValueError(f"link {link.id}: cards {link.from_card} and {link.to} must be next to each other")
        elements = {bubble.id for bubble in self.bubbles} | {counter.id for counter in self.counters} | {"banner"}
        for bubble in self.bubbles:
            if bubble.card not in cards:
                raise ValueError(f"bubble {bubble.id}: unknown card {bubble.card!r}")
        for counter in self.counters:
            if counter.link not in links:
                raise ValueError(f"counter {counter.id}: unknown link {counter.link!r}")
        for index, step in enumerate(self.steps):
            for card in (step.focus or []) + ([step.thinking] if step.thinking else []):
                if card not in cards:
                    raise ValueError(f"steps[{index}]: unknown card {card!r}")
            for burst in step.send:
                if burst.link not in links:
                    raise ValueError(f"steps[{index}]: unknown link {burst.link!r}")
                if burst.counter and burst.counter not in {counter.id for counter in self.counters}:
                    raise ValueError(f"steps[{index}]: unknown counter {burst.counter!r}")
            for element in step.show + step.hide:
                if element not in elements:
                    raise ValueError(f"steps[{index}]: unknown element {element!r} (bubble ids, counter ids, or banner)")
        return self


class Milestone(BaseModel):
    model_config = {"extra": "forbid"}

    title: str = Field(min_length=1, max_length=40)
    text: str | None = Field(default=None, max_length=70)
    status: str | None = Field(default=None, max_length=28)
    color: ColorRef | None = None
    at: StepAt | None = None


class TimelineScene(SceneBase, SlideHeader):
    """Milestones alternating above and below a line; solid progress up to today, dashed after."""

    type: Literal["timeline"] = "timeline"
    milestones: list[Milestone] = Field(min_length=2, max_length=7)
    today: float | None = Field(default=None, ge=0)
    today_label: str = Field(default="TODAY", max_length=16)
    today_at: StepAt | None = None
    backdrop: dict[str, Any] | None = None

    @model_validator(mode="after")
    def valid_today(self) -> "TimelineScene":
        check_partial(Backdrop, self.backdrop, "backdrop")
        if self.today is not None and self.today > len(self.milestones) - 1:
            raise ValueError("today is a milestone position from 0 to len(milestones) - 1, e.g. 1.5")
        return self


class ProcessStep(BaseModel):
    model_config = {"extra": "forbid"}

    title: str = Field(min_length=1, max_length=40)
    text: str | None = Field(default=None, max_length=60)
    icon: str = "spark"
    color: ColorRef | None = None
    highlight: bool = False
    at: StepAt | None = None


class StatTile(BaseModel):
    """A big number tile. blocks draws small labelled boxes (the last blocks_optional dimmed), e.g. 5 APIs."""

    model_config = {"extra": "forbid"}

    value: str = Field(min_length=1, max_length=20)
    label: str = Field(min_length=1, max_length=60)
    color: ColorRef | None = None
    blocks: int = Field(default=0, ge=0, le=8)
    blocks_optional: int = Field(default=0, ge=0, le=8)
    block_label: str = Field(default="", max_length=6)
    count_up: bool = False
    at: StepAt | None = None


class ProcessKpiScene(SceneBase, SlideHeader):
    """A strip of up to 4 steps with moving dots, then up to 3 stat tiles with gradient numbers."""

    type: Literal["process_kpi"] = "process_kpi"
    steps: list[ProcessStep] = Field(default_factory=list, max_length=4)
    stats: list[StatTile] = Field(default_factory=list, max_length=3)
    footnote: str | None = Field(default=None, max_length=48)
    footnote_at: StepAt | None = None
    backdrop: dict[str, Any] | None = None

    @model_validator(mode="after")
    def not_empty(self) -> "ProcessKpiScene":
        check_partial(Backdrop, self.backdrop, "backdrop")
        if not self.steps and not self.stats:
            raise ValueError("process_kpi needs steps, stats, or both")
        return self


class Tile(BaseModel):
    model_config = {"extra": "forbid"}

    title: str = Field(min_length=1, max_length=48)
    text: str | None = Field(default=None, max_length=90)
    icon: str = "spark"
    color: ColorRef | None = None
    at: StepAt | None = None


class TilesScene(SceneBase, SlideHeader):
    """A grid of 2 to 6 icon tiles; each lights up (glow and top bar) on its narration line, the rest stay dimmed.

    By default the last len(tiles) lines light the tiles in order, so earlier lines can introduce the slide.
    """

    type: Literal["tiles"] = "tiles"
    tiles: list[Tile] = Field(min_length=2, max_length=6)
    columns: int | None = Field(default=None, ge=1, le=3)
    backdrop: dict[str, Any] | None = None

    @model_validator(mode="after")
    def valid_backdrop(self):
        check_partial(Backdrop, self.backdrop, "backdrop")
        return self


class Bullet(BaseModel):
    model_config = {"extra": "forbid"}

    text: str = Field(min_length=1, max_length=90)
    sub: str | None = Field(default=None, max_length=120)
    icon: str | None = None
    color: ColorRef | None = None
    at: StepAt | None = None


class BulletsScene(SceneBase, SlideHeader):
    """Key points revealed one by one as they are narrated: a numbered or icon list, or a grid of cards.

    image_path puts a picture (screenshot, product shot, photo) beside the list.
    """

    type: Literal["bullets"] = "bullets"
    items: list[Bullet] = Field(min_length=1, max_length=8)
    style: Literal["list", "numbered", "cards"] = "list"
    image_path: str | None = None
    image_side: Literal["left", "right"] = "right"
    dim_previous: bool = False
    backdrop: dict[str, Any] | None = None

    @model_validator(mode="after")
    def valid_backdrop(self):
        check_partial(Backdrop, self.backdrop, "backdrop")
        return self


class CompareRow(BaseModel):
    """One row of a comparison. Each cell is text, or "yes"/"no"/"partial" for a check, cross, or half mark."""

    model_config = {"extra": "forbid"}

    label: str = Field(min_length=1, max_length=48)
    cells: list[str] = Field(min_length=1, max_length=3)
    at: StepAt | None = None


class CompareColumn(BaseModel):
    model_config = {"extra": "forbid"}

    title: str = Field(min_length=1, max_length=36)
    subtitle: str | None = Field(default=None, max_length=60)
    icon: str | None = None
    color: ColorRef | None = None


class CompareScene(SceneBase, SlideHeader):
    """Side-by-side comparison (before/after, us vs them, plan A/B/C): 2-3 columns, rows revealed per sentence.

    highlight is the winning column index; it glows once all rows are in.
    """

    type: Literal["compare"] = "compare"
    columns: list[CompareColumn] = Field(min_length=2, max_length=3)
    rows: list[CompareRow] = Field(min_length=1, max_length=7)
    highlight: int | None = Field(default=None, ge=0, le=2)
    backdrop: dict[str, Any] | None = None

    @model_validator(mode="after")
    def cells_match_columns(self):
        check_partial(Backdrop, self.backdrop, "backdrop")
        for row in self.rows:
            if len(row.cells) != len(self.columns):
                raise ValueError(f"row {row.label!r} has {len(row.cells)} cells but there are {len(self.columns)} columns")
        if self.highlight is not None and self.highlight >= len(self.columns):
            raise ValueError("highlight is a column index")
        return self


class ChartPoint(BaseModel):
    model_config = {"extra": "forbid"}

    label: str = Field(min_length=1, max_length=24)
    value: float
    color: ColorRef | None = None
    at: StepAt | None = None


class ChartScene(SceneBase, SlideHeader):
    """An animated chart: bars or columns grow, a line draws, or a donut fills, point by point with the narration.

    highlight is the index of the point to emphasise (the others dim once it lights).
    """

    type: Literal["chart"] = "chart"
    kind: Literal["bar", "column", "line", "donut"] = "column"
    points: list[ChartPoint] = Field(min_length=1, max_length=12)
    unit: str = Field(default="", max_length=8)
    unit_position: Literal["prefix", "suffix"] = "suffix"
    decimals: int = Field(default=0, ge=0, le=2)
    highlight: int | None = Field(default=None, ge=0, le=11)
    caption: str | None = Field(default=None, max_length=90)
    max_value: float | None = Field(default=None, gt=0)
    backdrop: dict[str, Any] | None = None

    @model_validator(mode="after")
    def valid_chart(self):
        check_partial(Backdrop, self.backdrop, "backdrop")
        if self.highlight is not None and self.highlight >= len(self.points):
            raise ValueError("highlight is a point index")
        if self.kind == "donut" and any(point.value < 0 for point in self.points):
            raise ValueError("donut values must not be negative")
        if self.kind == "donut" and len(self.points) > 8:
            raise ValueError("a donut takes at most 8 points")
        return self


class QuoteScene(SceneBase, SlideHeader):
    """A large quote or testimonial with author, role, and an optional avatar or logo (image_path)."""

    type: Literal["quote"] = "quote"
    quote: str = Field(min_length=1, max_length=280)
    author: str | None = Field(default=None, max_length=60)
    role: str | None = Field(default=None, max_length=80)
    image_path: str | None = None
    emphasis: list[str] = Field(default_factory=list, max_length=6)
    backdrop: dict[str, Any] | None = None

    @model_validator(mode="after")
    def valid_backdrop(self):
        check_partial(Backdrop, self.backdrop, "backdrop")
        return self


class CodeStep(BaseModel):
    """Highlight lines (1-based, e.g. [3, 4]) from an anchor, with an optional note beside the code."""

    model_config = {"extra": "forbid"}

    lines: list[int] = Field(min_length=1, max_length=40)
    note: str | None = Field(default=None, max_length=90)
    at: StepAt | None = None


class CodeScene(SceneBase, SlideHeader):
    """A code editor window: the code types in (or appears), then lines are highlighted with notes per step."""

    type: Literal["code"] = "code"
    code: str = Field(min_length=1, max_length=4000)
    language: str = Field(default="", max_length=20)
    file_name: str | None = Field(default=None, max_length=60)
    typing: bool = True
    typing_sec: float | None = Field(default=None, gt=0, le=60)
    steps: list[CodeStep] = Field(default_factory=list, max_length=10)
    backdrop: dict[str, Any] | None = None

    @model_validator(mode="after")
    def valid_code(self):
        check_partial(Backdrop, self.backdrop, "backdrop")
        count = len(self.code.splitlines())
        if count > 22:
            raise ValueError(f"the code has {count} lines; at most 22 fit on a slide, so split it into two scenes")
        for step in self.steps:
            bad = [line for line in step.lines if line < 1 or line > count]
            if bad:
                raise ValueError(f"code step lines {bad} are outside 1-{count}")
        return self


SLIDE_TYPES = ("demo_split", "story", "timeline", "process_kpi", "tiles", "bullets", "compare", "chart", "quote", "code")
PAGE_TYPES = ("hero", *SLIDE_TYPES)

Scene = Annotated[
    Union[
        TitleScene, SummaryScene, FlowScene, ScreenshotScene, VideoClipScene, WebRecordingScene,
        HeroScene, DemoSplitScene, MultiClipScene, StoryScene, TimelineScene, ProcessKpiScene, TilesScene,
        BulletsScene, CompareScene, ChartScene, QuoteScene, CodeScene,
    ],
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
    transition_type: TransitionName | None = None
    bg_music_path: str | None = None
    music_volume: float = 0.15
    music_start_sec: float | None = None
    music_fade_in_sec: float = 2.5
    music_fade_out_sec: float = 3.0
    write_vtt: bool = False
    overwrite: bool = False
    draft: bool = False
    output_timeline: str | None = None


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
        "hero": HeroScene,
        "demo_split": DemoSplitScene,
        "multi_clip": MultiClipScene,
        "story": StoryScene,
        "timeline": TimelineScene,
        "process_kpi": ProcessKpiScene,
        "tiles": TilesScene,
        "bullets": BulletsScene,
        "compare": CompareScene,
        "chart": ChartScene,
        "quote": QuoteScene,
        "code": CodeScene,
    }.get(scene_type)
    if model is None:
        raise ValueError(f"unknown scene type {scene_type!r}")
    return model.model_validate(data)


def default_resolution(aspect_ratio: str) -> tuple[int, int]:
    return ALLOWED_RESOLUTIONS[aspect_ratio][0]
