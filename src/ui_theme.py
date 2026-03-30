"""界面统一配色、字体与组件样式（CustomTkinter）。"""

from __future__ import annotations

from typing import Any

# 主色：靛蓝
ACCENT = "#4f46e5"
ACCENT_HOVER = "#4338ca"
ACCENT_LIGHT = "#818cf8"

DANGER = "#dc2626"
DANGER_HOVER = "#b91c1c"

FONT_FAMILY = "Microsoft YaHei UI"
FONT_TITLE = (FONT_FAMILY, 20, "bold")
FONT_HEAD = (FONT_FAMILY, 15, "bold")
FONT_SUB = (FONT_FAMILY, 13)
FONT_BODY = (FONT_FAMILY, 13)
FONT_SMALL = (FONT_FAMILY, 11)
FONT_CAPTION = (FONT_FAMILY, 10)
FONT_MONO = ("Consolas", 12)


def mono_font() -> tuple[Any, ...]:
    return FONT_MONO


def tabview_kwargs() -> dict[str, Any]:
    """主内容区 Tabview 样式。"""
    return {
        "corner_radius": 12,
        "border_width": 1,
        "border_color": ("gray80", "gray28"),
        "fg_color": ("gray96", "gray16"),
        "segmented_button_fg_color": ("gray90", "gray22"),
        "segmented_button_selected_color": ACCENT,
        "segmented_button_selected_hover_color": ACCENT_HOVER,
        "segmented_button_unselected_color": ("gray88", "gray24"),
        "segmented_button_unselected_hover_color": ("gray82", "gray30"),
    }


def card_fg() -> tuple[str, str]:
    """卡片背景（浅/深）。"""
    return ("gray98", "gray18")


def toolbar_card_fg() -> tuple[str, str]:
    """顶栏工具区背景。"""
    return ("gray96", "gray19")


def style_primary_button(widget: Any) -> None:
    widget.configure(
        fg_color=ACCENT,
        hover_color=ACCENT_HOVER,
        corner_radius=8,
        font=FONT_SUB,
    )


def style_secondary_button(widget: Any) -> None:
    widget.configure(
        fg_color=("gray85", "gray32"),
        hover_color=("gray78", "gray38"),
        text_color=("gray15", "gray95"),
        corner_radius=8,
        font=FONT_SUB,
    )


def style_danger_button(widget: Any) -> None:
    widget.configure(
        fg_color=DANGER,
        hover_color=DANGER_HOVER,
        corner_radius=8,
        font=FONT_SUB,
    )


def style_entry(widget: Any) -> None:
    widget.configure(corner_radius=8, font=FONT_BODY)

