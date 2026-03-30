"""仿 Word 审阅：右侧边距批注气泡 + 接受/拒绝（与「总结」并排）。"""

from __future__ import annotations

import datetime
from typing import Callable

import customtkinter as ctk

from . import ui_theme as theme
from .proofread_doc_view import REVISION_ACCENT_COLORS

# 窄边距下的换行宽度（近似 Word 批注栏）
_MARGIN_WRAP = 248


class RevisionReviewFrame(ctk.CTkScrollableFrame):
    """
    Word 批注模式：每条修订自上而下为
    ① 文档中被标出的原文（浅红底，模拟高亮）
    ② 灰色批注气泡（作者、时间、应改为、接受/拒绝）
    """

    def __init__(
        self,
        master: ctk.CTkFrame,
        revisions: list[dict[str, str]],
        *,
        reviewer_name: str = "校对",
        on_state_change: Callable[[], None] | None = None,
        accent_colors: list[str] | None = None,
    ) -> None:
        super().__init__(master, fg_color="transparent")
        self._on_state_change = on_state_change
        self._rows: list[dict[str, object]] = []

        ctk.CTkLabel(
            self,
            text="汇总模型生成的修订项。请逐条「接受」或「拒绝」；仅已接受项参与导出替换。",
            font=theme.FONT_SMALL,
            text_color=("gray35", "gray60"),
            wraplength=_MARGIN_WRAP + 40,
            anchor="w",
        ).pack(anchor="w", pady=(0, 8))

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", pady=(0, 6))
        b_all = ctk.CTkButton(bar, text="全部接受", width=88, height=28, command=self._accept_all)
        theme.style_secondary_button(b_all)
        b_all.pack(side="left", padx=(0, 6))
        b_none = ctk.CTkButton(bar, text="全部拒绝", width=88, height=28, command=self._reject_all)
        theme.style_secondary_button(b_none)
        b_none.pack(side="left")

        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

        for i, item in enumerate(revisions):
            orig = item.get("original", "")
            rep = item.get("replacement", "")
            row_state: dict[str, object] = {}
            row_state["original"] = orig
            row_state["replacement"] = rep
            row_state["state"] = "pending"

            accent = (
                accent_colors[i]
                if accent_colors and i < len(accent_colors)
                else REVISION_ACCENT_COLORS[i % len(REVISION_ACCENT_COLORS)]
            )

            # 整条批注块（与 Word 边距气球一致：竖向堆叠）
            block = ctk.CTkFrame(self, fg_color="transparent")
            block.pack(fill="x", pady=(0, 10))

            # ① 正文中被标出的片段（与左侧高亮同色边框，便于对应）
            hl = ctk.CTkFrame(
                block,
                fg_color="#fde2e2",
                corner_radius=4,
                border_width=2,
                border_color=(accent, accent),
            )
            hl.pack(fill="x", pady=(0, 0))
            ctk.CTkLabel(
                hl,
                text=orig or "（空）",
                font=theme.FONT_BODY,
                text_color=("#1a1a1a", "#f0f0f0"),
                wraplength=_MARGIN_WRAP,
                justify="left",
                anchor="w",
            ).pack(anchor="w", padx=8, pady=6)

            # 细线（类似 Word 从正文连到批注）
            connector = ctk.CTkFrame(block, height=1, fg_color=("gray80", "gray50"))
            connector.pack(fill="x", pady=0)

            # ② 批注气泡（左边线与正文高亮同色）
            bubble = ctk.CTkFrame(
                block,
                fg_color=("white", "gray26"),
                corner_radius=8,
                border_width=1,
                border_color=(accent, accent),
            )
            bubble.pack(fill="x", pady=(0, 0))
            head = ctk.CTkFrame(bubble, fg_color="transparent")
            head.pack(fill="x", padx=8, pady=(8, 4))
            ctk.CTkLabel(
                head,
                text=f"{reviewer_name}  {ts}",
                font=theme.FONT_CAPTION,
                text_color=("gray35", "gray60"),
            ).pack(side="left")
            status_lbl = ctk.CTkLabel(
                head,
                text="待处理",
                font=theme.FONT_CAPTION,
                text_color=("gray40", "gray65"),
            )
            status_lbl.pack(side="right")

            ctk.CTkLabel(
                bubble,
                text=f"应改为：{rep if rep else '（删除或留空）'}",
                font=theme.FONT_BODY,
                text_color=("gray12", "gray95"),
                wraplength=_MARGIN_WRAP,
                justify="left",
                anchor="w",
            ).pack(anchor="w", padx=8, pady=(0, 6))

            btn_row = ctk.CTkFrame(bubble, fg_color="transparent")
            btn_row.pack(fill="x", padx=8, pady=(0, 8))
            ba = ctk.CTkButton(
                btn_row,
                text="接受",
                width=64,
                height=26,
                command=lambda r=row_state, sl=status_lbl: self._set_state(r, "accepted", sl),
            )
            theme.style_primary_button(ba)
            ba.pack(side="left", padx=(0, 6))
            br = ctk.CTkButton(
                btn_row,
                text="拒绝",
                width=64,
                height=26,
                command=lambda r=row_state, sl=status_lbl: self._set_state(r, "rejected", sl),
            )
            theme.style_secondary_button(br)
            br.pack(side="left")

            row_state["status_lbl"] = status_lbl
            self._rows.append(row_state)

    def _set_state(self, row: dict[str, object], state: str, status_lbl: ctk.CTkLabel) -> None:
        row["state"] = state
        if state == "accepted":
            status_lbl.configure(text="√ 已接受", text_color=theme.ACCENT)
        elif state == "rejected":
            status_lbl.configure(text="× 已拒绝", text_color=("gray50", "gray55"))
        else:
            status_lbl.configure(text="待处理", text_color=("gray40", "gray65"))
        if self._on_state_change:
            self._on_state_change()

    def _accept_all(self) -> None:
        for row in self._rows:
            sl = row.get("status_lbl")
            if isinstance(sl, ctk.CTkLabel):
                self._set_state(row, "accepted", sl)

    def _reject_all(self) -> None:
        for row in self._rows:
            sl = row.get("status_lbl")
            if isinstance(sl, ctk.CTkLabel):
                self._set_state(row, "rejected", sl)

    def get_revisions_with_state(self) -> list[dict[str, object]]:
        return list(self._rows)
