"""分析结果 Markdown 展示：深色主题、标题/列表/粗体/代码块，流式输入防抖重绘。"""

from __future__ import annotations

import re
import tkinter as tk
import customtkinter as ctk


# 与 CustomTkinter 深色界面协调
THEME = {
    "bg": "#1a1a1a",
    "fg": "#d8d8d8",
    "h1": "#6b9eff",
    "h2": "#8eb8ff",
    "h3": "#a8c8ff",
    "bold_fg": "#f0f0f0",
    "code_bg": "#2a2a2a",
    "code_fg": "#c8e6c9",
    "muted": "#888888",
    "rule": "#404040",
    "font_ui": ("Segoe UI", 12),
    "font_cjk": ("Microsoft YaHei UI", 12),
}


def _font(size: int, bold: bool = False) -> tuple:
    return ("Microsoft YaHei UI", size, "bold" if bold else "normal")


def _insert_inline_bold(widget: tk.Text, line: str, base_tag: str = "body") -> None:
    """按 **粗体** 分段插入。"""
    parts = re.split(r"(\*\*.+?\*\*)", line)
    for p in parts:
        if not p:
            continue
        if len(p) >= 4 and p.startswith("**") and p.endswith("**"):
            inner = p[2:-2]
            widget.insert("end", inner, (base_tag, "bold"))
        else:
            widget.insert("end", p, base_tag)


def render_markdown_to_text(widget: tk.Text, md: str) -> None:
    """将 Markdown 子集渲染到 tk.Text（整段替换）。"""
    widget.delete("1.0", "end")
    if not md:
        return

    lines = md.split("\n")
    i = 0
    in_code = False
    code_buf: list[str] = []

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("```"):
            if not in_code:
                in_code = True
                code_buf = []
                i += 1
                continue
            in_code = False
            block = "\n".join(code_buf)
            widget.insert("end", block + "\n", "codeblock")
            widget.insert("end", "\n", "body")
            i += 1
            continue

        if in_code:
            code_buf.append(line)
            i += 1
            continue

        if stripped == "---" or stripped == "***":
            widget.insert("end", "─" * 42 + "\n", "rule")
            i += 1
            continue

        if line.startswith("### "):
            widget.insert("end", line[4:].strip() + "\n", "h3")
            widget.insert("end", "\n", "gap_small")
            i += 1
            continue
        if line.startswith("## "):
            widget.insert("end", line[3:].strip() + "\n", "h2")
            widget.insert("end", "\n", "gap_small")
            i += 1
            continue
        if line.startswith("# "):
            widget.insert("end", line[2:].strip() + "\n", "h1")
            widget.insert("end", "\n", "gap")
            i += 1
            continue

        if re.match(r"^[\-\*]\s+", line):
            body = re.sub(r"^[\-\*]\s+", "", line)
            widget.insert("end", "    •  ", "bullet_mark")
            _insert_inline_bold(widget, body, "bullet")
            widget.insert("end", "\n")
            i += 1
            continue

        if re.match(r"^\d+\.\s+", line):
            m = re.match(r"^(\d+\.\s+)(.*)$", line)
            if m:
                widget.insert("end", "    " + m.group(1), "bullet_mark")
                _insert_inline_bold(widget, m.group(2), "body")
                widget.insert("end", "\n")
            i += 1
            continue

        if not stripped:
            widget.insert("end", "\n", "gap_small")
            i += 1
            continue

        _insert_inline_bold(widget, line, "body")
        widget.insert("end", "\n")
        i += 1


class MarkdownResultView(ctk.CTkFrame):
    """流式 Markdown 缓冲区 + 防抖渲染为带样式的阅读视图。"""

    def __init__(self, master: ctk.CTkFrame, **kwargs) -> None:
        kwargs.setdefault("fg_color", "transparent")
        super().__init__(master, **kwargs)
        self._raw = ""
        self._render_after: str | None = None
        self._debounce_ms = 90
        self._render_seq = 0

        inner = tk.Frame(self, bg=THEME["bg"])
        inner.pack(fill="both", expand=True)

        self._sb = tk.Scrollbar(inner, orient="vertical", bg="#2d2d2d", troughcolor="#1a1a1a")
        self._text = tk.Text(
            inner,
            wrap=tk.WORD,
            font=THEME["font_cjk"],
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
            yscrollcommand=self._sb.set,
        )
        self._sb.config(command=self._text.yview)
        self._sb.pack(side="right", fill="y")
        self._text.pack(side="left", fill="both", expand=True)

        self._configure_tags()

    def _configure_tags(self) -> None:
        t = self._text
        t.tag_configure("body", font=_font(12), foreground=THEME["fg"])
        t.tag_configure("h1", font=_font(17, True), foreground=THEME["h1"])
        t.tag_configure("h2", font=_font(15, True), foreground=THEME["h2"])
        t.tag_configure("h3", font=_font(13, True), foreground=THEME["h3"])
        t.tag_configure("bold", font=_font(12, True), foreground=THEME["bold_fg"])
        t.tag_configure("bullet", font=_font(12), foreground=THEME["fg"])
        t.tag_configure("bullet_mark", font=_font(12), foreground=THEME["muted"])
        t.tag_configure(
            "codeblock",
            font=("Consolas", 11),
            foreground=THEME["code_fg"],
            background=THEME["code_bg"],
            lmargin1=12,
            lmargin2=12,
            rmargin=12,
        )
        t.tag_configure("rule", font=_font(10), foreground=THEME["rule"])
        t.tag_configure("gap", font=_font(4))
        t.tag_configure("gap_small", font=_font(2))

    def clear(self) -> None:
        if self._render_after:
            try:
                self.after_cancel(self._render_after)
            except tk.TclError:
                pass
            self._render_after = None
        self._raw = ""
        self._render_seq = 0
        self._text.delete("1.0", "end")

    def append_chunk(self, chunk: str) -> None:
        self._raw += chunk
        self._schedule_render()

    def set_markdown(self, md: str) -> None:
        self._raw = md
        self._schedule_render(immediate=True)

    def _debounce_ms_for_buffer(self) -> int:
        """流式阶段全文反复重绘：缓冲区越大，防抖略加长，减少 O(n) 重绘次数。"""
        n = len(self._raw)
        if n < 6000:
            return self._debounce_ms
        if n < 32000:
            return 150
        if n < 120000:
            return 220
        return min(380, 200 + n // 250000)

    def _schedule_render(self, immediate: bool = False) -> None:
        if self._render_after:
            try:
                self.after_cancel(self._render_after)
            except tk.TclError:
                pass
            self._render_after = None
        if immediate:
            self._do_render()
        else:
            ms = self._debounce_ms_for_buffer()
            self._render_after = self.after(ms, self._do_render)

    def _do_render(self) -> None:
        self._render_after = None
        render_markdown_to_text(self._text, self._raw)
        self._render_seq += 1
        # 长文时不必每次重绘都滚到底部，降低 Tk 布局开销
        try:
            if len(self._raw) < 48000 or (self._render_seq % 2 == 0):
                self._text.see("end")
        except tk.TclError:
            pass

    def get_markdown(self) -> str:
        return self._raw

    def flush_render(self) -> None:
        """流式结束后再调用一次，保证最终排版与滚动位置正确。"""
        self._schedule_render(immediate=True)
