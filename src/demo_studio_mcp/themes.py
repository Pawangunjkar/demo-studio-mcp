"""
Theme engine for Demo Studio MCP.

Author: Pawan Gunjkar (pawangunjkar@gmail.com)

A theme is a palette plus fonts, a procedural backdrop, and flow diagram styles
(node, edge, packet). Themes come from three places, resolved in this order:

1. Custom themes saved as JSON in DEMO_STUDIO_HOME/themes (and any folder listed in
   DEMO_STUDIO_THEMES_DIR), created with demo_create_theme.
2. Curated built-in presets.
3. Generated names, built on demand from a colour or a mood:
   gen-<rrggbb>[-dark|-light][-<harmony>][-<backdrop>]   e.g. gen-e6007e-dark-triadic-aurora
   mood-<mood>[-dark|-light]                              e.g. mood-futuristic-dark
"""

from __future__ import annotations

import colorsys
import difflib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from demo_studio_mcp.models import (
    BACKDROP_STYLES,
    COLOR_REF_PATTERN,
    COLOR_TOKENS,
    THEME_NAME_PATTERN,
    UNSAFE_FONT,
    Backdrop,
    Brand,
    Color,
    EdgeStyle,
    NodeStyle,
    PacketStyle,
)

FONT_STACKS = {
    "sans": "Inter, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif",
    "serif": "Georgia, Cambria, 'Times New Roman', serif",
    "mono": "'Cascadia Code', 'JetBrains Mono', Consolas, 'Courier New', monospace",
    "rounded": "Nunito, 'Segoe UI Variable Display', 'Segoe UI', Arial, sans-serif",
    "condensed": "Bahnschrift, 'Arial Narrow', 'Segoe UI', sans-serif",
    "display": "'Segoe UI Black', 'Arial Black', 'Segoe UI', sans-serif",
}
DEFAULT_FONT = FONT_STACKS["sans"]
_UNSAFE_FONT = re.compile(UNSAFE_FONT)
HARMONIES = ("analogous", "complementary", "triadic", "split", "mono")
_HARMONY_SHIFT = {"analogous": 35, "complementary": 180, "triadic": 120, "split": 150, "mono": 0}


class Palette(BaseModel):
    model_config = {"extra": "forbid"}

    bg: Color
    bg2: Color
    text: Color
    muted: Color
    primary: Color
    accent: Color
    card: Color
    line: Color
    caption_bg: Color
    secondary: Color | None = None
    success: Color | None = None
    warning: Color | None = None
    danger: Color | None = None


STATUS_DEFAULTS = (
    (("ADOPT", "LIVE", "DONE", "GA", "SHIPPED", "COMPLETE", "RELEASED"), "success"),
    (("PILOT", "BUILD", "PROGRESS", "BETA", "TRIAL", "TESTING", "WIP"), "warning"),
    (("BLOCK", "RISK", "LATE", "AT RISK"), "danger"),
    (("MARKET", "LAUNCH", "GO-LIVE", "ROLLOUT", "NEXT"), "secondary"),
)


class ThemeSpec(BaseModel):
    model_config = {"extra": "forbid"}

    name: str = Field(pattern=THEME_NAME_PATTERN)
    label: str = Field(max_length=60)
    description: str = Field(default="", max_length=240)
    mode: Literal["dark", "light"] = "dark"
    palette: Palette
    font_family: str | None = None
    heading_font: str | None = None
    corner_radius: float = Field(default=16, ge=0, le=40)
    title_layout: Literal["center", "left", "split"] = "center"
    backdrop: Backdrop = Field(default_factory=Backdrop)
    node: NodeStyle = Field(default_factory=NodeStyle)
    edge: EdgeStyle = Field(default_factory=EdgeStyle)
    packet: PacketStyle = Field(default_factory=PacketStyle)
    tags: list[str] = Field(default_factory=list, max_length=8)
    gradient: list[Color] | None = Field(default=None, min_length=2, max_length=3)
    chip_gradient: list[Color] | None = Field(default=None, min_length=2, max_length=3)
    status_colors: dict[str, str] = Field(default_factory=dict)
    card_style: Literal["glass", "solid", "outline"] = "glass"
    card_alpha: float = Field(default=0.62, ge=0, le=1)
    card_glow: bool = True
    font_files: dict[Literal["heading", "body"], str] = Field(default_factory=dict)
    kicker: str | None = Field(default=None, max_length=80)
    chapter_chip: bool = True

    @field_validator("status_colors")
    @classmethod
    def valid_status_colors(cls, value: dict[str, str]) -> dict[str, str]:
        if len(value) > 24:
            raise ValueError("status_colors holds at most 24 entries")
        for key, color in value.items():
            if not re.match(COLOR_REF_PATTERN, color):
                raise ValueError(f"status_colors[{key!r}] must be a colour or one of {', '.join(COLOR_TOKENS)}")
        return value

    @field_validator("font_files")
    @classmethod
    def valid_font_files(cls, value: dict[str, str]) -> dict[str, str]:
        for role, path in value.items():
            if not path or re.search(r"['\"()\n\r;{}<>]", path) or Path(path).suffix.lower() not in (".ttf", ".otf", ".woff", ".woff2"):
                raise ValueError(f"font_files.{role} must be a .ttf/.otf/.woff/.woff2 path without quotes or brackets")
        return value

    @field_validator("font_family", "heading_font")
    @classmethod
    def safe_font(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value or len(value) > 160 or _UNSAFE_FONT.search(value):
            raise ValueError("fonts must be a plain CSS font list or one of " + ", ".join(FONT_STACKS))
        return value


def _p(bg, bg2, text, muted, primary, accent, card, line, caption) -> dict[str, str]:
    return {
        "bg": bg, "bg2": bg2, "text": text, "muted": muted, "primary": primary,
        "accent": accent, "card": card, "line": line, "caption_bg": caption,
    }


def _preset(name: str, label: str, mode: str, palette: dict, description: str, tags: list[str], **extra) -> ThemeSpec:
    return ThemeSpec(name=name, label=label, mode=mode, palette=Palette(**palette), description=description, tags=tags, **extra)


BUILTIN: dict[str, ThemeSpec] = {
    spec.name: spec
    for spec in (
        _preset("saas-dark", "SaaS Dark", "dark",
                _p("#0B1020", "#141C36", "#F8FAFC", "#94A3B8", "#6366F1", "#22D3EE", "#151B2E", "#334155", "rgba(8, 12, 24, 0.82)"),
                "The original indigo and cyan product look.", ["product", "default"]),
        _preset("saas-light", "SaaS Light", "light",
                _p("#F8FAFC", "#EEF2FF", "#0F172A", "#475569", "#4F46E5", "#0891B2", "#FFFFFF", "#E2E8F0", "rgba(255, 255, 255, 0.9)"),
                "Clean light product look.", ["product", "light"]),
        _preset("terminal", "Terminal", "dark",
                _p("#0C0F0A", "#121A10", "#D1FAE5", "#6EE7B7", "#22C55E", "#A3E635", "#11180F", "#1F3A24", "rgba(6, 12, 8, 0.88)"),
                "Green-on-black console.", ["developer", "mono"], font_family="mono", node={"shape": "sharp"}),
        _preset("minimal", "Minimal", "dark",
                _p("#111111", "#1A1A1A", "#FAFAFA", "#A3A3A3", "#E5E5E5", "#F5F5F5", "#1C1C1C", "#2E2E2E", "rgba(0, 0, 0, 0.75)"),
                "Greyscale, nothing extra.", ["neutral"]),
        _preset("midnight-aurora", "Midnight Aurora", "dark",
                _p("#070B1A", "#101634", "#F5F7FF", "#A5B4FC", "#7C3AED", "#22D3EE", "#121A3A", "#2A3366", "rgba(7, 11, 26, 0.85)"),
                "Deep navy with drifting violet and cyan light.", ["animated", "premium"],
                backdrop={"style": "aurora", "animated": True, "intensity": 0.6},
                node={"fill": "glass"}, edge={"flow": True}),
        _preset("ocean", "Ocean", "dark",
                _p("#04172B", "#06243F", "#E6F6FF", "#7DD3FC", "#0EA5E9", "#2DD4BF", "#0A2540", "#164E73", "rgba(4, 23, 43, 0.85)"),
                "Deep blue with rolling waves.", ["animated", "calm"],
                backdrop={"style": "waves", "animated": True, "intensity": 0.55}, node={"shape": "pill"}),
        _preset("sunset", "Sunset", "dark",
                _p("#1A0B14", "#2A0F1F", "#FFF1F2", "#FDA4AF", "#F97316", "#F43F5E", "#2A1220", "#4C1D35", "rgba(26, 11, 20, 0.85)"),
                "Warm orange and rose gradient.", ["animated", "warm"],
                backdrop={"style": "gradient", "animated": True, "intensity": 0.6}, node={"shape": "pill"}, packet={"shape": "diamond"}),
        _preset("forest", "Forest", "dark",
                _p("#0B1A12", "#10261A", "#ECFDF5", "#86EFAC", "#22C55E", "#EAB308", "#11261A", "#1F4A30", "rgba(11, 26, 18, 0.85)"),
                "Green and gold mesh.", ["nature"], backdrop={"style": "mesh", "intensity": 0.5}),
        _preset("neon-cyber", "Neon Cyber", "dark",
                _p("#09001A", "#140033", "#F8F5FF", "#C4B5FD", "#FF2E97", "#00F0FF", "#12002B", "#3D1A6E", "rgba(9, 0, 26, 0.88)"),
                "Magenta and cyan on a moving grid.", ["animated", "bold"],
                backdrop={"style": "grid", "animated": True, "intensity": 0.6, "vignette": True},
                node={"fill": "outline", "border_width": 2}, edge={"dash": "dashed", "flow": True, "arrow": True},
                packet={"shape": "diamond"}),
        _preset("blueprint", "Blueprint", "dark",
                _p("#0A2540", "#0D2E50", "#E6F1FF", "#9CC3E6", "#4FC3F7", "#FFFFFF", "#0D2E50", "#2F5A85", "rgba(10, 37, 64, 0.88)"),
                "Engineering drawing: grid paper, square boxes, elbow arrows.", ["technical"],
                backdrop={"style": "blueprint", "intensity": 0.6},
                node={"shape": "sharp", "fill": "outline", "border_width": 2},
                edge={"curve": "elbow", "arrow": True, "width": 2}, packet={"shape": "square"}),
        _preset("paper", "Paper", "light",
                _p("#FAF7F0", "#F1EBDD", "#2B2B2B", "#6B6255", "#B45309", "#1D4ED8", "#FFFDF8", "#DDD3C0", "rgba(250, 247, 240, 0.92)"),
                "Warm paper with grain, serif type, straight arrows.", ["editorial", "light"],
                font_family="serif", backdrop={"style": "noise", "intensity": 0.35},
                node={"shape": "sharp"}, edge={"curve": "straight", "arrow": True, "width": 2}),
        _preset("nord", "Nord", "dark",
                _p("#2E3440", "#3B4252", "#ECEFF4", "#D8DEE9", "#88C0D0", "#A3BE8C", "#3B4252", "#4C566A", "rgba(46, 52, 64, 0.88)"),
                "Arctic, muted blues.", ["developer", "calm"], backdrop={"style": "dots", "intensity": 0.35}),
        _preset("dracula", "Dracula", "dark",
                _p("#282A36", "#343746", "#F8F8F2", "#BFBFD9", "#BD93F9", "#FF79C6", "#343746", "#44475A", "rgba(40, 42, 54, 0.88)"),
                "Purple and pink editor classic.", ["developer"], backdrop={"style": "radial", "intensity": 0.45}),
        _preset("solarized-dark", "Solarized Dark", "dark",
                _p("#002B36", "#073642", "#EEE8D5", "#93A1A1", "#268BD2", "#2AA198", "#073642", "#0E4B59", "rgba(0, 43, 54, 0.88)"),
                "Solarized dark.", ["developer"]),
        _preset("solarized-light", "Solarized Light", "light",
                _p("#FDF6E3", "#EEE8D5", "#073642", "#586E75", "#268BD2", "#CB4B16", "#EEE8D5", "#D9D2BA", "rgba(253, 246, 227, 0.92)"),
                "Solarized light.", ["developer", "light"]),
        _preset("github-dark", "GitHub Dark", "dark",
                _p("#0D1117", "#161B22", "#E6EDF3", "#8B949E", "#2F81F7", "#3FB950", "#161B22", "#30363D", "rgba(13, 17, 23, 0.88)"),
                "Familiar code-host dark.", ["developer"]),
        _preset("github-light", "GitHub Light", "light",
                _p("#FFFFFF", "#F6F8FA", "#1F2328", "#656D76", "#0969DA", "#1A7F37", "#F6F8FA", "#D0D7DE", "rgba(255, 255, 255, 0.92)"),
                "Familiar code-host light.", ["developer", "light"]),
        _preset("corporate", "Corporate", "light",
                _p("#F4F6FA", "#E6ECF5", "#0B1F3A", "#4A5B78", "#1F4E9D", "#00A3E0", "#FFFFFF", "#D5DCE8", "rgba(244, 246, 250, 0.92)"),
                "Boardroom-safe navy and sky, left-aligned titles, elbow arrows.", ["business", "light"],
                title_layout="left", backdrop={"style": "gradient", "intensity": 0.3},
                node={"shape": "sharp"}, edge={"curve": "elbow", "arrow": True}),
        _preset("glass", "Glass", "dark",
                _p("#0F172A", "#1E1B4B", "#F8FAFC", "#CBD5E1", "#38BDF8", "#F472B6", "#1E293B", "#334155", "rgba(15, 23, 42, 0.8)"),
                "Frosted cards over soft moving colour.", ["animated", "premium"],
                backdrop={"style": "mesh", "animated": True, "intensity": 0.65}, node={"fill": "glass", "shape": "pill"},
                packet={"shape": "ring"}),
        _preset("mono-light", "Mono Light", "light",
                _p("#FFFFFF", "#F4F4F5", "#111111", "#666666", "#111111", "#555555", "#F5F5F5", "#DDDDDD", "rgba(255, 255, 255, 0.92)"),
                "Black ink on white.", ["neutral", "light"],
                node={"fill": "outline", "shape": "sharp"}, edge={"curve": "straight", "arrow": True, "width": 2}),
        _preset("high-contrast", "High Contrast", "dark",
                _p("#000000", "#0A0A0A", "#FFFFFF", "#E5E5E5", "#FFD400", "#00E5FF", "#111111", "#FFFFFF", "rgba(0, 0, 0, 0.9)"),
                "Maximum legibility for accessibility.", ["accessible"],
                node={"border_width": 3}, edge={"width": 4, "arrow": True}),
        _preset("pastel", "Pastel", "light",
                _p("#FDF8FF", "#F3E8FF", "#3B3355", "#7A6F99", "#A78BFA", "#F472B6", "#FFFFFF", "#E9DFF7", "rgba(253, 248, 255, 0.92)"),
                "Soft lilac and pink with floating bokeh.", ["animated", "playful", "light"],
                font_family="rounded", backdrop={"style": "bokeh", "animated": True, "intensity": 0.45},
                node={"shape": "pill"}, packet={"shape": "ring"}),
        _preset("royal", "Royal", "dark",
                _p("#120A2A", "#1E1442", "#F5F3FF", "#C4B5FD", "#8B5CF6", "#FBBF24", "#1E1442", "#3B2A6B", "rgba(18, 10, 42, 0.86)"),
                "Violet and gold spotlight, split title cards.", ["premium"],
                title_layout="split", heading_font="serif", backdrop={"style": "radial", "animated": True, "intensity": 0.55},
                node={"fill": "gradient"}),
        _preset("ember", "Ember", "dark",
                _p("#140A05", "#22130A", "#FFF7ED", "#FDBA74", "#EA580C", "#FACC15", "#22130A", "#4A2A12", "rgba(20, 10, 5, 0.86)"),
                "Glowing sparks rising.", ["animated", "warm"],
                backdrop={"style": "particles", "animated": True, "intensity": 0.6}, node={"fill": "tinted"}),
        _preset("matrix", "Matrix", "dark",
                _p("#000800", "#021204", "#B7FFB7", "#4ADE80", "#22C55E", "#86EFAC", "#031A06", "#0F3D17", "rgba(0, 8, 0, 0.9)"),
                "Phosphor green with scan stripes.", ["developer", "animated"],
                font_family="mono", backdrop={"style": "stripes", "animated": True, "intensity": 0.4},
                node={"shape": "sharp", "fill": "outline"}, edge={"dash": "dotted", "flow": True}, packet={"shape": "square"}),
        _preset("telecom-ai", "Telecom AI", "dark",
                {**_p("#07070E", "#12121F", "#F6F7FB", "#A0A4B8", "#EC008C", "#00C2FF", "#12121F", "#2A2A40", "rgba(7, 7, 14, 0.86)"),
                 "secondary": "#8040FF", "success": "#2ECC71", "warning": "#FDB515", "danger": "#F2665F"},
                "Near-black with drifting magenta and violet orbs, glass cards, geometric titles.", ["brand", "animated", "premium"],
                font_family="'Segoe UI', 'Segoe UI Variable Text', Arial, sans-serif",
                heading_font="'Century Gothic', Futura, 'Segoe UI', sans-serif", corner_radius=22, title_layout="left",
                backdrop={"style": "orbs", "animated": True, "intensity": 0.6, "colors": ["#EC008C", "#8040FF", "#F2665F"],
                          "dot_grid": True, "vignette": True},
                node={"fill": "glass"}, edge={"flow": True},
                gradient=["#EC008C", "#FF5CAA"], chip_gradient=["#EC008C", "#8040FF"],
                status_colors={"ADOPTED": "success", "PILOT": "warning", "JANUARY": "primary", "MARKET": "secondary"}),
        _preset("executive-light", "Executive Light", "light",
                {**_p("#F7F8FB", "#EEF1F7", "#101828", "#475467", "#1D4ED8", "#0E7490", "#FFFFFF", "#E4E7EC", "rgba(255, 255, 255, 0.92)"),
                 "secondary": "#7C3AED", "success": "#039855", "warning": "#B54708", "danger": "#D92D20"},
                "Calm white boardroom slides, solid cards, soft orbs.", ["business", "light"],
                heading_font="'Segoe UI Semibold', 'Segoe UI', Arial, sans-serif", corner_radius=14, title_layout="left",
                backdrop={"style": "orbs", "intensity": 0.25, "dot_grid": True},
                card_style="solid", card_alpha=1, card_glow=False, gradient=["#1D4ED8", "#7C3AED"]),
        _preset("telco-blue", "Telco Blue", "dark",
                {**_p("#031027", "#06204A", "#EAF2FF", "#93A9CC", "#0066FF", "#00D1FF", "#0A1E40", "#1B3A6B", "rgba(3, 16, 39, 0.86)"),
                 "secondary": "#6B5BFF", "success": "#22C55E", "warning": "#FBBF24", "danger": "#F87171"},
                "Deep network blue with cyan light.", ["business", "animated"],
                corner_radius=18, backdrop={"style": "orbs", "animated": True, "intensity": 0.5,
                                            "colors": ["#0066FF", "#00D1FF", "#6B5BFF"], "dot_grid": True, "vignette": True},
                node={"fill": "glass"}, gradient=["#00D1FF", "#0066FF"], chip_gradient=["#0066FF", "#6B5BFF"]),
        _preset("neon-dark", "Neon Dark", "dark",
                {**_p("#05010F", "#0E0526", "#F7F3FF", "#B4A7D6", "#FF00C8", "#00F5FF", "#120A2A", "#33215E", "rgba(5, 1, 15, 0.88)"),
                 "secondary": "#9D4DFF", "success": "#39FF88", "warning": "#FFE14D", "danger": "#FF4D6D"},
                "Hot magenta and cyan glow on black.", ["bold", "animated"],
                corner_radius=20, backdrop={"style": "orbs", "animated": True, "intensity": 0.75, "dot_grid": True, "vignette": True},
                node={"fill": "outline", "border_width": 2}, edge={"flow": True}, gradient=["#FF00C8", "#00F5FF"]),
        _preset("minimal-mono", "Minimal Mono", "dark",
                {**_p("#0E0E10", "#18181B", "#FAFAFA", "#A1A1AA", "#FAFAFA", "#D4D4D8", "#18181B", "#3F3F46", "rgba(14, 14, 16, 0.88)"),
                 "secondary": "#A1A1AA", "success": "#86EFAC", "warning": "#FCD34D", "danger": "#FCA5A5"},
                "Black and white, outlined cards, no glow.", ["neutral"],
                corner_radius=12, backdrop={"style": "dots", "intensity": 0.2},
                node={"fill": "outline"}, card_style="outline", card_glow=False, gradient=["#FFFFFF", "#A1A1AA"]),
        _preset("corporate-gradient", "Corporate Gradient", "dark",
                {**_p("#0B1437", "#1B1F5E", "#F5F7FF", "#AEB8E0", "#4F7CFF", "#22D3EE", "#141B4A", "#2B3578", "rgba(11, 20, 55, 0.86)"),
                 "secondary": "#A855F7", "success": "#34D399", "warning": "#FBBF24", "danger": "#F87171"},
                "Navy to purple sweep, left-aligned titles.", ["business", "animated"],
                corner_radius=18, title_layout="left",
                backdrop={"style": "gradient", "animated": True, "intensity": 0.55, "angle": 120, "vignette": True},
                gradient=["#4F7CFF", "#A855F7"], chip_gradient=["#4F7CFF", "#22D3EE"]),
    )
}

MOODS: dict[str, dict[str, Any]] = {
    "corporate": {"hue": 215, "sat": 0.62, "harmony": "analogous", "backdrop": {"style": "gradient", "intensity": 0.3},
                  "node": {"shape": "sharp"}, "edge": {"curve": "elbow", "arrow": True}, "title_layout": "left"},
    "tech": {"hue": 245, "sat": 0.78, "harmony": "complementary", "backdrop": {"style": "grid", "animated": True, "intensity": 0.5},
             "node": {"fill": "glass"}, "edge": {"flow": True}},
    "futuristic": {"hue": 285, "sat": 0.85, "harmony": "split", "backdrop": {"style": "aurora", "animated": True, "intensity": 0.65},
                   "node": {"fill": "outline", "border_width": 2}, "edge": {"dash": "dashed", "flow": True}, "packet": {"shape": "diamond"}},
    "calm": {"hue": 190, "sat": 0.45, "harmony": "analogous", "backdrop": {"style": "waves", "animated": True, "intensity": 0.45},
             "node": {"shape": "pill"}},
    "energetic": {"hue": 14, "sat": 0.9, "harmony": "analogous", "backdrop": {"style": "gradient", "animated": True, "intensity": 0.6},
                  "packet": {"shape": "diamond"}},
    "playful": {"hue": 300, "sat": 0.75, "harmony": "triadic", "backdrop": {"style": "bokeh", "animated": True, "intensity": 0.5},
                "node": {"shape": "pill"}, "packet": {"shape": "ring"}, "font": "rounded"},
    "elegant": {"hue": 42, "sat": 0.5, "harmony": "complementary", "backdrop": {"style": "radial", "intensity": 0.4},
                "node": {"shape": "sharp"}, "edge": {"curve": "straight", "arrow": True, "width": 2}, "heading_font": "serif",
                "title_layout": "split"},
    "nature": {"hue": 135, "sat": 0.55, "harmony": "analogous", "backdrop": {"style": "mesh", "intensity": 0.5}},
    "warm": {"hue": 24, "sat": 0.8, "harmony": "analogous", "backdrop": {"style": "particles", "animated": True, "intensity": 0.5}},
    "cool": {"hue": 205, "sat": 0.7, "harmony": "analogous", "backdrop": {"style": "dots", "intensity": 0.4}},
    "minimal": {"hue": 220, "sat": 0.08, "harmony": "mono", "backdrop": {"style": "solid"},
                "node": {"fill": "outline"}, "edge": {"curve": "straight", "arrow": True, "width": 2}},
    "luxury": {"hue": 45, "sat": 0.72, "harmony": "split", "backdrop": {"style": "radial", "animated": True, "intensity": 0.5},
               "node": {"fill": "gradient"}, "heading_font": "serif", "title_layout": "split"},
    "technical": {"hue": 205, "sat": 0.7, "harmony": "complementary", "backdrop": {"style": "blueprint", "intensity": 0.55},
                  "node": {"shape": "sharp", "fill": "outline"}, "edge": {"curve": "elbow", "arrow": True}},
}

_GEN = re.compile(
    r"^gen-([0-9a-f]{6})(?:-(dark|light))?(?:-(" + "|".join(HARMONIES) + r"))?(?:-(" + "|".join(BACKDROP_STYLES) + r"))?$"
)
_MOOD = re.compile(r"^mood-(" + "|".join(MOODS) + r")(?:-(dark|light))?$")


# ------------------------------------------------------------------ colour helpers


def _rgb(color: str) -> tuple[float, float, float]:
    value = color.strip()
    if value.startswith("rgb"):
        parts = re.findall(r"[\d.]+", value)[:3]
        return tuple(int(float(part)) / 255 for part in parts)  # type: ignore[return-value]
    hexa = value.lstrip("#")
    if len(hexa) in (3, 4):
        hexa = "".join(char * 2 for char in hexa[:3])
    return tuple(int(hexa[index : index + 2], 16) / 255 for index in (0, 2, 4))  # type: ignore[return-value]


def _hex(rgb: tuple[float, float, float]) -> str:
    return "#" + "".join(f"{max(0, min(255, round(channel * 255))):02X}" for channel in rgb)


def _hls(hue: float, light: float, sat: float) -> str:
    return _hex(colorsys.hls_to_rgb((hue % 360) / 360, max(0.0, min(1.0, light)), max(0.0, min(1.0, sat))))


def _luminance(color: str) -> float:
    def channel(value: float) -> float:
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    r, g, b = _rgb(color)
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(first: str, second: str) -> float:
    """WCAG contrast ratio between two colours."""
    high, low = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _readable(hue: float, light: float, sat: float, against: str, minimum: float, dark: bool) -> str:
    """Move lightness away from the background until the colour reaches the contrast minimum."""
    step = 0.03 if dark else -0.03
    color = _hls(hue, light, sat)
    for _ in range(30):
        if contrast(color, against) >= minimum:
            return color
        light = max(0.0, min(1.0, light + step))
        color = _hls(hue, light, sat)
    return color


def _rgba(color: str, alpha: float) -> str:
    r, g, b = (round(channel * 255) for channel in _rgb(color))
    return f"rgba({r}, {g}, {b}, {alpha})"


# ------------------------------------------------------------------ generation


def generate_theme(
    name: str,
    base_color: str | None = None,
    mode: str = "dark",
    harmony: str | None = None,
    backdrop_style: str | None = None,
    mood: str | None = None,
) -> ThemeSpec:
    """Build a complete, readable theme from one colour and/or a mood."""
    preset = MOODS.get(mood or "", {})
    if base_color:
        h, light, s = colorsys.rgb_to_hls(*_rgb(base_color))
        hue, sat = h * 360, max(s, 0.35 if mood != "minimal" else s)
    else:
        hue, sat = float(preset.get("hue", 230)), float(preset.get("sat", 0.7))
    harmony = harmony or preset.get("harmony", "analogous")
    second = hue + _HARMONY_SHIFT[harmony]
    dark = mode != "light"
    if dark:
        bg = _hls(hue, 0.07, min(sat, 0.55))
        palette = _p(
            bg,
            _hls(hue + 18, 0.12, min(sat, 0.6) * 0.8),
            _readable(hue, 0.96, 0.25, bg, 12, True),
            _readable(hue, 0.70, 0.18, bg, 5, True),
            base_color.upper() if base_color and contrast(base_color, bg) >= 3 else _readable(hue, 0.60, sat, bg, 3.2, True),
            _readable(second, 0.62, max(sat, 0.6), bg, 4, True),
            _hls(hue, 0.12, min(sat, 0.5) * 0.7),
            _hls(hue, 0.25, min(sat, 0.5) * 0.6),
            _rgba(bg, 0.86),
        )
    else:
        bg = _hls(hue, 0.975, min(sat, 0.6) * 0.5)
        palette = _p(
            bg,
            _hls(hue + 18, 0.93, min(sat, 0.6) * 0.6),
            _readable(hue, 0.13, 0.35, bg, 12, False),
            _readable(hue, 0.38, 0.18, bg, 5, False),
            base_color.upper() if base_color and contrast(base_color, bg) >= 3 else _readable(hue, 0.45, sat, bg, 3.2, False),
            _readable(second, 0.42, max(sat, 0.6), bg, 3.2, False),
            "#FFFFFF",
            _hls(hue, 0.86, min(sat, 0.5) * 0.5),
            "rgba(255, 255, 255, 0.92)",
        )
    backdrop = dict(preset.get("backdrop", {"style": "radial", "intensity": 0.45}))
    if backdrop_style:
        backdrop = {**backdrop, "style": backdrop_style}
    label = f"{(mood or 'Custom').title()} {_hex(_rgb(palette['primary']))} {'Dark' if dark else 'Light'}"
    return ThemeSpec(
        name=name,
        label=label[:60],
        description=f"Generated ({harmony} harmony{', ' + mood + ' mood' if mood else ''}).",
        mode="dark" if dark else "light",
        palette=Palette(**palette),
        font_family=preset.get("font"),
        heading_font=preset.get("heading_font"),
        title_layout=preset.get("title_layout", "center"),
        backdrop=Backdrop.model_validate(backdrop),
        node=NodeStyle.model_validate(preset.get("node", {})),
        edge=EdgeStyle.model_validate(preset.get("edge", {})),
        packet=PacketStyle.model_validate(preset.get("packet", {})),
        tags=["generated"] + ([mood] if mood else []),
    )


def _generated(name: str) -> ThemeSpec | None:
    match = _GEN.match(name)
    if match:
        color, mode, harmony, backdrop = match.groups()
        return generate_theme(name, "#" + color, mode or "dark", harmony, backdrop)
    match = _MOOD.match(name)
    if match:
        mood, mode = match.groups()
        return generate_theme(name, None, mode or "dark", None, None, mood)
    return None


# ------------------------------------------------------------------ custom library


def themes_dir() -> Path:
    from demo_studio_mcp.project_store import data_root

    folder = data_root() / "themes"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


_PLUGIN_THEME_DIRS: list[Path] = []
_THEME_ALIASES: dict[str, str] = {"amdocs-aos": "telecom-ai"}


def _library_dirs() -> list[Path]:
    extra = [Path(part).expanduser() for part in os.environ.get("DEMO_STUDIO_THEMES_DIR", "").split(os.pathsep) if part.strip()]
    return (
        [themes_dir()]
        + [folder for folder in extra if folder.is_dir()]
        + [folder for folder in _PLUGIN_THEME_DIRS if folder.is_dir()]
    )


def register_theme_dir(path: str | Path) -> Path:
    """Register a directory of plugin JSON themes, refusing built-in or alias name clashes."""
    folder = Path(path).expanduser().resolve()
    if not folder.is_dir():
        raise ValueError(f"theme directory does not exist: {folder}")
    existing_custom = set(custom_themes())
    for json_path in sorted(folder.glob("*.json")):
        stem = json_path.stem
        if stem in BUILTIN or stem in _THEME_ALIASES or stem.startswith(("gen-", "mood-")):
            raise ValueError(f"plugin theme {stem!r} clashes with a built-in or reserved theme name")
        if stem in existing_custom and folder not in _PLUGIN_THEME_DIRS:
            raise ValueError(f"plugin theme {stem!r} clashes with an existing custom/plugin theme")
    if folder not in _PLUGIN_THEME_DIRS:
        _PLUGIN_THEME_DIRS.append(folder)
    _CUSTOM_CACHE.clear()
    return folder


def unregister_theme_dir(path: str | Path) -> None:
    """Remove a plugin theme directory (for tests)."""
    folder = Path(path).expanduser().resolve()
    while folder in _PLUGIN_THEME_DIRS:
        _PLUGIN_THEME_DIRS.remove(folder)
    _CUSTOM_CACHE.clear()


_CUSTOM_CACHE: dict[str, tuple[int, ThemeSpec]] = {}


def _load_custom(path: Path) -> ThemeSpec | None:
    try:
        stamp = path.stat().st_mtime_ns
        cached = _CUSTOM_CACHE.get(str(path))
        if cached and cached[0] == stamp:
            return cached[1]
        spec = ThemeSpec.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None
    _CUSTOM_CACHE[str(path)] = (stamp, spec)
    return spec


def custom_themes() -> dict[str, ThemeSpec]:
    found: dict[str, ThemeSpec] = {}
    for folder in reversed(_library_dirs()):
        for path in sorted(folder.glob("*.json")):
            spec = _load_custom(path)
            if spec is not None and spec.name == path.stem:
                found[spec.name] = spec
    return found


def custom_theme_path(name: str) -> Path:
    return themes_dir() / f"{name}.json"


def check_new_name(name: str) -> None:
    if not re.match(THEME_NAME_PATTERN, name or ""):
        raise ValueError("theme name must be lowercase letters, digits, and hyphens (for example acme-dark)")
    if name in BUILTIN or name in _THEME_ALIASES:
        raise ValueError(f"{name} is a built-in theme; pick another name or pass extends=\"{name}\"")
    if _GEN.match(name) or _MOOD.match(name) or name.startswith(("gen-", "mood-")):
        raise ValueError("names starting with gen- or mood- are reserved for generated themes")


def save_theme(spec: ThemeSpec, overwrite: bool = False) -> Path:
    check_new_name(spec.name)
    path = custom_theme_path(spec.name)
    if path.exists() and not overwrite:
        raise ValueError(f"theme {spec.name} already exists; pass overwrite=true to replace it")
    path.write_text(json.dumps(spec.model_dump(mode="json", exclude_none=True), indent=2), encoding="utf-8")
    _CUSTOM_CACHE.pop(str(path), None)
    return path


# ------------------------------------------------------------------ resolution


def resolve_theme(name: str) -> ThemeSpec:
    resolved_name = _THEME_ALIASES.get(name, name)
    custom = custom_themes()
    if resolved_name in custom:
        return custom[resolved_name]
    if resolved_name in BUILTIN:
        return BUILTIN[resolved_name]
    generated = _generated(resolved_name or "")
    if generated is not None:
        return generated
    choices = list(custom) + list(BUILTIN)
    close = difflib.get_close_matches(name or "", choices, n=3)
    hint = f" Did you mean {', '.join(close)}?" if close else ""
    raise ValueError(
        f"unknown theme {name!r}.{hint} Use demo_list_themes, a generated name such as gen-e6007e-dark, "
        f"mood-tech-dark, or create one with demo_create_theme."
    )


def theme_exists(name: str) -> bool:
    try:
        resolve_theme(name)
    except ValueError:
        return False
    return True


def deep_merge(base: dict, patch: dict) -> dict:
    merged = dict(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def expand_font(value: str | None) -> str | None:
    if value is None:
        return None
    return FONT_STACKS.get(value.strip().lower(), value)


def css_variables(spec: ThemeSpec, brand: Brand | None = None) -> dict[str, str]:
    palette = spec.palette.model_dump()
    if brand is not None:
        for key, target in (("primary", "primary"), ("accent", "accent"), ("text", "text"), ("background", "bg")):
            value = getattr(brand, key)
            if value:
                palette[target] = value
    dark = spec.mode == "dark"
    primary = palette["primary"]
    on_primary = "#FFFFFF" if contrast("#FFFFFF", primary) >= contrast("#0B1020", primary) else "#0B1020"
    secondary = palette.get("secondary") or _shift_hue(primary, 40)
    gradient = spec.gradient or [primary, palette["accent"]]
    chip = spec.chip_gradient or [primary, secondary]
    alpha = spec.card_alpha if spec.card_style != "outline" else 0.0
    return {
        "--bg": palette["bg"],
        "--bg2": palette["bg2"],
        "--text": palette["text"],
        "--muted": palette["muted"],
        "--primary": palette["primary"],
        "--accent": palette["accent"],
        "--secondary": secondary,
        "--success": palette.get("success") or ("#22C55E" if dark else "#15803D"),
        "--warning": palette.get("warning") or ("#F59E0B" if dark else "#B45309"),
        "--danger": palette.get("danger") or ("#EF4444" if dark else "#B91C1C"),
        "--card": palette["card"],
        "--line": palette["line"],
        "--caption-bg": palette["caption_bg"],
        "--on-primary": on_primary,
        "--radius": f"{spec.corner_radius:g}px",
        "--glass-stroke": "rgba(255, 255, 255, 0.18)" if dark else "rgba(15, 23, 42, 0.14)",
        "--shadow": "rgba(0, 0, 0, 0.45)" if dark else "rgba(15, 23, 42, 0.16)",
        "--grad-a": gradient[0],
        "--grad-b": gradient[-1],
        "--chip-a": chip[0],
        "--chip-b": chip[-1],
        "--card-fill": _rgba(palette["card"], alpha),
        "--card-border": ("rgba(255, 255, 255, 0.16)" if dark else "rgba(15, 23, 42, 0.12)") if spec.card_style != "outline" else palette["line"],
        "--card-glow": "1" if spec.card_glow else "0",
        "--card-blur": "14px" if spec.card_style == "glass" else "0px",
    }


def _shift_hue(color: str, degrees: float) -> str:
    h, light, s = colorsys.rgb_to_hls(*_rgb(color))
    return _hls(h * 360 + degrees, light, s)


def status_color(spec: ThemeSpec, status: str | None) -> str | None:
    """Theme token or colour for a status label: the theme's status_colors first, then common words."""
    text = (status or "").upper()
    if not text:
        return None
    for key, value in spec.status_colors.items():
        if key.upper() in text:
            return value
    for words, token in STATUS_DEFAULTS:
        if any(word in text for word in words):
            return token
    return None


def font_faces(spec: ThemeSpec) -> tuple[str, str | None, str | None]:
    """@font-face rules for the theme's font files, and the family names to put first for headings and body."""
    rules, heading, body = [], None, None
    for role, path in spec.font_files.items():
        file = Path(path).expanduser()
        if not file.is_file():
            continue
        family = f"ds-{role}"
        rules.append(f"@font-face {{ font-family: '{family}'; src: url('{file.resolve().as_uri()}'); font-display: block; }}")
        if role == "heading":
            heading = f"'{family}'"
        else:
            body = f"'{family}'"
    return "\n".join(rules), heading, body


@dataclass
class SceneTheme:
    spec: ThemeSpec
    css: dict[str, str]
    font: str
    heading_font: str
    backdrop: dict[str, Any]
    flow_style: dict[str, Any]
    title_layout: str
    font_faces: str = ""
    kicker: str | None = None

    def fingerprint(self) -> dict[str, Any]:
        return {
            "css": self.css,
            "font": self.font,
            "heading_font": self.heading_font,
            "backdrop": self.backdrop,
            "flow_style": self.flow_style,
            "title_layout": self.title_layout,
            "font_faces": self.font_faces,
            "kicker": self.kicker,
            "status": self.spec.status_colors,
            "chapter_chip": self.spec.chapter_chip,
        }


def scene_theme(project, scene=None) -> SceneTheme:
    """Resolve the look of one scene.

    A scene's theme_override uses that theme exactly as designed. Without it the project theme is
    used with the project's brand colours, backdrop, and flow_style overrides. Scene backdrop and
    flow_spec.style overrides are merged on top in both cases.
    """
    settings = project.settings
    override = getattr(scene, "theme_override", None) if scene is not None else None
    spec = resolve_theme(override or settings.theme)
    css = css_variables(spec, None if override else settings.brand)
    faces, heading_face, body_face = font_faces(spec)
    font = expand_font(settings.font_family) or expand_font(spec.font_family) or DEFAULT_FONT
    heading = expand_font(spec.heading_font) or font
    if body_face and not settings.font_family:
        font = f"{body_face}, {font}"
    if heading_face:
        heading = f"{heading_face}, {heading}"
    backdrop = spec.backdrop.model_dump()
    flow_style = {"node": spec.node.model_dump(), "edge": spec.edge.model_dump(), "packet": spec.packet.model_dump()}
    if not override:
        backdrop = deep_merge(backdrop, settings.backdrop or {})
        flow_style = deep_merge(flow_style, settings.flow_style or {})
    scene_backdrop = getattr(scene, "backdrop", None) if scene is not None else None
    backdrop = Backdrop.model_validate(deep_merge(backdrop, scene_backdrop or {})).model_dump()
    override_style = getattr(getattr(scene, "flow_spec", None), "style", None) if scene is not None else None
    if override_style:
        flow_style = deep_merge(flow_style, override_style)
    layout = getattr(scene, "layout", None) if getattr(scene, "type", "") == "title" else None
    return SceneTheme(
        spec=spec,
        css=css,
        font=font,
        heading_font=heading,
        backdrop=backdrop,
        flow_style=flow_style,
        title_layout=layout or spec.title_layout,
        font_faces=faces,
        kicker=settings.kicker or spec.kicker,
    )


def backdrop_payload(theme: SceneTheme, width: int, height: int) -> dict[str, Any]:
    """Backdrop settings for the templates, with default colours filled in from the palette."""
    payload = dict(theme.backdrop)
    if not payload.get("colors"):
        if payload.get("style") == "orbs":
            payload["colors"] = [theme.css["--primary"], theme.css["--secondary"], theme.css["--accent"]]
        else:
            payload["colors"] = [theme.css["--primary"], theme.css["--accent"], theme.css["--bg2"]]
    payload["colors"] = (payload["colors"] * 3)[:3]
    payload["bg"] = theme.css["--bg"]
    payload["mode"] = theme.spec.mode
    payload["width"] = width
    payload["height"] = height
    return payload


def is_animated(payload: dict[str, Any]) -> bool:
    return bool(payload.get("animated")) and payload.get("style") not in ("solid", "noise")


FONT_FILE_EXTS = (".ttf", ".otf", ".woff", ".woff2")


def theme_from_brand_json(data: dict[str, Any], name: str | None = None) -> ThemeSpec:
    """Build a theme from either the full ThemeSpec format or the simple brand format.

    Simple format keys: colors {bg, text, muted, primary, secondary, accent, success, warning, danger, ...},
    gradients {title: [a, b], chip: [a, b]}, fonts {title, body} as TTF paths or CSS families,
    card {style, radius, fill_alpha, glow}, background {type, orbs/colors, dot_grid, vignette, animated, intensity},
    header {chapter_chip, kicker}, status_colors {"ADOPTED": "success"}, mode, label, description.
    """
    if not isinstance(data, dict):
        raise ValueError("a theme file must hold a JSON object")
    theme_name = name or data.get("name")
    if not theme_name:
        raise ValueError("the theme needs a name (in the file or as the name argument)")
    if "palette" in data:
        return ThemeSpec.model_validate({**data, "name": theme_name, "label": data.get("label") or theme_name.replace("-", " ").title()})
    colors = dict(data.get("colors") or {})
    if not colors.get("primary"):
        raise ValueError("colors.primary is required")
    bg = colors.get("bg") or colors.get("background")
    mode = data.get("mode") or ("light" if bg and contrast(bg, "#000000") > contrast(bg, "#FFFFFF") else "dark")
    base = generate_theme(theme_name, colors["primary"], mode)
    palette = base.palette.model_dump()
    if bg:
        colors["bg"] = bg
    palette.update({key: value for key, value in colors.items() if key in Palette.model_fields and value})
    if bg and "bg2" not in colors:
        palette["bg2"] = _shift_light(bg, 0.05 if mode == "dark" else -0.04)
    if bg and "card" not in colors:
        palette["card"] = _shift_light(bg, 0.06 if mode == "dark" else 0.02)
    if bg and "caption_bg" not in colors:
        palette["caption_bg"] = _rgba(bg, 0.86)
    gradients = data.get("gradients") or {}
    fonts = data.get("fonts") or {}
    font_files: dict[str, str] = {}
    families: dict[str, str] = {}
    for role, key in (("heading", "title"), ("body", "body")):
        value = fonts.get(key) or fonts.get(role)
        if not value:
            continue
        if Path(str(value)).suffix.lower() in FONT_FILE_EXTS:
            font_files[role] = str(value)
        else:
            families[role] = str(value)
    card = data.get("card") or {}
    alpha = float(card.get("fill_alpha", 0.62))
    background = data.get("background") or {}
    backdrop = {
        "style": background.get("type") or background.get("style") or "orbs",
        "colors": background.get("orbs") or background.get("colors") or [],
        "dot_grid": bool(background.get("dot_grid", False)),
        "vignette": bool(background.get("vignette", False)),
        "animated": bool(background.get("animated", True)),
        "intensity": float(background.get("intensity", 0.6)),
    }
    header = data.get("header") or {}
    return ThemeSpec(
        name=theme_name,
        label=str(data.get("label") or theme_name.replace("-", " ").title())[:60],
        description=str(data.get("description") or "Imported brand theme.")[:240],
        mode=mode,
        palette=Palette(**palette),
        font_family=families.get("body"),
        heading_font=families.get("heading"),
        corner_radius=float(card.get("radius", 18)),
        title_layout=data.get("title_layout", "left"),
        backdrop=Backdrop.model_validate(backdrop),
        gradient=gradients.get("title"),
        chip_gradient=gradients.get("chip"),
        status_colors=data.get("status_colors") or {},
        card_style=card.get("style", "glass"),
        card_alpha=alpha / 255 if alpha > 1 else alpha,
        card_glow=bool(card.get("glow", True)),
        font_files=font_files,
        kicker=header.get("kicker"),
        chapter_chip=bool(header.get("chapter_chip", True)),
        tags=["custom", "brand"],
    )


def _shift_light(color: str, amount: float) -> str:
    h, light, s = colorsys.rgb_to_hls(*_rgb(color))
    return _hls(h * 360, light + amount, s)


def catalog() -> list[dict[str, Any]]:
    rows = []
    for source, specs in (("custom", custom_themes()), ("built-in", BUILTIN)):
        for spec in specs.values():
            rows.append(
                {
                    "name": spec.name,
                    "label": spec.label,
                    "source": source,
                    "mode": spec.mode,
                    "backdrop": spec.backdrop.style + (" (animated)" if spec.backdrop.animated else ""),
                    "primary": spec.palette.primary,
                    "accent": spec.palette.accent,
                    "tags": spec.tags,
                    "description": spec.description,
                }
            )
    return rows


GENERATOR_HELP = (
    "Generated themes need no setup. gen-<rrggbb>[-dark|-light][-"
    + "|".join(HARMONIES)
    + "][-<backdrop>] builds a readable palette from any colour, e.g. gen-e6007e-dark-triadic-aurora. "
    + "mood-<mood>[-dark|-light] picks colours and styles from a mood: "
    + ", ".join(MOODS)
    + ". Backdrops: "
    + ", ".join(BACKDROP_STYLES)
    + "."
)
