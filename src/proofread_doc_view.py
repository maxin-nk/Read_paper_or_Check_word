"""文档校对：左侧原文 + 修订高亮 + 与 Word 类似的连接线（中间竖条画布）。"""

from __future__ import annotations

import tkinter as tk
from typing import Callable

import customtkinter as ctk

from .markdown_view import THEME

# 与右侧批注卡片边框同色轮询（深色正文底上的高亮）
REVISION_ACCENT_COLORS: list[str] = [
    "#c9a227",
    "#5b9bd5",
    "#70ad47",
    "#ed7d31",
    "#9e480e",
    "#7030a0",
    "#ffc000",
    "#00b0f0",
]

# 对应在深色背景上的高亮底色（略透明感）
REVISION_HIGHLIGHT_BG: list[str] = [
    "#4a3d22",
    "#2a3548",
    "#2a4035",
    "#4a3528",
    "#3d3020",
    "#3d2a48",
    "#4a4420",
    "#2a4048",
]


def revision_colors(n: int) -> tuple[list[str], list[str]]:
    """返回 (边框/连接线颜色, 正文高亮底色)。"""
    accents: list[str] = []
    bgs: list[str] = []
    for i in range(n):
        accents.append(REVISION_ACCENT_COLORS[i % len(REVISION_ACCENT_COLORS)])
        bgs.append(REVISION_HIGHLIGHT_BG[i % len(REVISION_HIGHLIGHT_BG)])
    return accents, bgs


class ProofreadSourceView(ctk.CTkFrame):
    """
    只读原文档：左侧 tk.Text + 右侧窄 Canvas 画 Office 式连接线。
    滚动时重绘连接线。
    """

    def __init__(
        self,
        master: ctk.CTkFrame,
        *,
        on_gutter_resize: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(master, fg_color="transparent")
        self._on_gutter_resize = on_gutter_resize
        self._accent_colors: list[str] = []
        self._rev_count = 0

        inner = tk.Frame(self, bg=THEME["bg"])
        inner.pack(fill="both", expand=True)

        self._sb = tk.Scrollbar(inner, orient="vertical", bg="#2d2d2d", troughcolor="#1a1a1a")
        self._text = tk.Text(
            inner,
            wrap=tk.WORD,
            font=("Microsoft YaHei UI", 12),
            bg=THEME["bg"],
            fg=THEME["fg"],
            insertbackground=THEME["fg"],
            relief="flat",
            padx=18,
            pady=18,
            spacing1=2,
            spacing2=4,
            spacing3=2,
            highlightthickness=0,
            borderwidth=0,
            state=tk.DISABLED,
            yscrollcommand=self._yscroll_cmd,
        )
        self._sb.config(command=self._text.yview)

        gutter_wrap = tk.Frame(inner, bg=THEME["bg"], width=48)
        gutter_wrap.pack_propagate(False)

        self._gutter = tk.Canvas(
            gutter_wrap,
            width=46,
            bg=THEME["bg"],
            highlightthickness=0,
            bd=0,
        )
        self._gutter.pack(fill="both", expand=True)

        # 左：正文 | 中：连接线画布 | 右：滚动条
        self._text.pack(side="left", fill="both", expand=True)
        gutter_wrap.pack(side="left", fill="y")
        self._sb.pack(side="right", fill="y")

        self._text.bind("<Configure>", self._schedule_redraw)
        for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self._text.bind(ev, self._schedule_redraw)

    def _yscroll_cmd(self, *args: object) -> None:
        self._sb.set(*args)
        self._schedule_redraw()

    def _schedule_redraw(self, event: object | None = None) -> None:
        self.after_idle(self.redraw_gutter)

    def clear(self) -> None:
        self._text.configure(state=tk.NORMAL)
        self._text.delete("1.0", "end")
        for i in range(self._rev_count + 8):
            try:
                self._text.tag_delete(f"rev_{i}")
            except tk.TclError:
                pass
        self._text.configure(state=tk.DISABLED)
        self._rev_count = 0
        self._accent_colors = []
        self._gutter.delete("all")

    def set_document(self, text: str) -> None:
        self.clear()
        self._text.configure(state=tk.NORMAL)
        self._text.insert("1.0", text or "")
        self._text.configure(state=tk.DISABLED)
        self._schedule_redraw()

    def apply_revision_highlights(
        self,
        revisions: list[dict[str, str]],
        accents: list[str],
        bgs: list[str],
    ) -> None:
        """按顺序在原文中首次匹配并高亮；与右侧批注索引一致。"""
        self._text.configure(state=tk.NORMAL)
        for i in range(self._rev_count + 8):
            try:
                self._text.tag_delete(f"rev_{i}")
            except tk.TclError:
                pass

        self._accent_colors = list(accents)
        self._rev_count = len(revisions)

        for i, rev in enumerate(revisions):
            orig = str(rev.get("original", ""))
            if not orig:
                continue
            tag = f"rev_{i}"
            bg = bgs[i] if i < len(bgs) else REVISION_HIGHLIGHT_BG[0]
            self._text.tag_configure(tag, background=bg)
            start = "1.0"
            pos = self._text.search(orig, start, tk.END)
            if not pos:
                continue
            end = f"{pos}+{len(orig)}c"
            try:
                self._text.tag_add(tag, pos, end)
            except tk.TclError:
                pass

        self._text.configure(state=tk.DISABLED)
        self._schedule_redraw()

    def apply_revision_highlights_with_states(
        self,
        rows: list[dict[str, object]],
        accents: list[str],
        bgs: list[str],
    ) -> None:
        """与右侧批注行对应：仅高亮 state 为 pending 的项（索引与 accents 一致）。"""
        self._text.configure(state=tk.NORMAL)
        for i in range(self._rev_count + 32):
            try:
                self._text.tag_delete(f"rev_{i}")
            except tk.TclError:
                pass

        self._accent_colors = []
        tag_i = 0
        for i, row in enumerate(rows):
            if row.get("state") != "pending":
                continue
            orig = str(row.get("original", ""))
            if not orig:
                continue
            pos = self._text.search(orig, "1.0", tk.END)
            if not pos:
                continue
            tag = f"rev_{tag_i}"
            acc = accents[i] if i < len(accents) else REVISION_ACCENT_COLORS[0]
            bg = bgs[i] if i < len(bgs) else REVISION_HIGHLIGHT_BG[0]
            self._accent_colors.append(acc)
            self._text.tag_configure(tag, background=bg)
            end = f"{pos}+{len(orig)}c"
            try:
                self._text.tag_add(tag, pos, end)
            except tk.TclError:
                continue
            tag_i += 1

        self._rev_count = tag_i
        self._text.configure(state=tk.DISABLED)
        self._schedule_redraw()

    def redraw_gutter(self) -> None:
        self._gutter.delete("all")
        w = max(self._gutter.winfo_width(), 46)
        h = max(self._gutter.winfo_height(), 1)

        # Word 边距内侧的竖线
        self._gutter.create_line(w - 3, 4, w - 3, h - 4, fill="#707070", width=1)

        for i in range(self._rev_count):
            tag = f"rev_{i}"
            ranges = self._text.tag_ranges(tag)
            if len(ranges) < 2:
                continue
            start = ranges[0]
            bbox = self._text.bbox(start)
            if not bbox:
                self._text.see(start)
                bbox = self._text.bbox(start)
            if not bbox:
                continue
            _x, y, _tw, th = bbox
            cy = y + max(th, 14) // 2
            color = self._accent_colors[i] if i < len(self._accent_colors) else "#888888"
            # 自正文区指向边线的水平连接线（Office 批注感）
            self._gutter.create_line(2, cy, w - 6, cy, fill=color, width=2)
            self._gutter.create_oval(0, cy - 4, 8, cy + 4, outline=color, width=2)
        if self._on_gutter_resize:
            self._on_gutter_resize()
