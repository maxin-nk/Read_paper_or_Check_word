"""术语库编辑对话框。"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from .glossary_store import load_entries, parse_import_text, save_entries
from . import ui_theme as theme


class GlossaryDialog(ctk.CTkToplevel):
    """增删改术语；支持从文本文件导入（TAB/竖线/冒号分隔）。"""

    def __init__(self, master: ctk.CTk) -> None:
        super().__init__(master)
        self.title("术语库")
        self.geometry("720x520")
        self.minsize(560, 400)
        self.transient(master)
        self.resizable(True, True)
        self.configure(fg_color=("gray96", "gray17"))

        self._rows: list[dict[str, object]] = []

        ctk.CTkLabel(
            self,
            text="术语库",
            font=theme.FONT_HEAD,
            anchor="w",
        ).pack(anchor="w", padx=18, pady=(16, 4))
        ctk.CTkLabel(
            self,
            text="分析时会将启用的条目注入提示词，以保持译名一致。每行可导入：术语<TAB>译文、术语|译文、术语：译文。",
            wraplength=680,
            font=theme.FONT_SMALL,
            text_color=("gray35", "gray60"),
        ).pack(anchor="w", padx=18, pady=(0, 8))

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=18, pady=(0, 6))
        ctk.CTkLabel(head, text="术语", font=theme.FONT_SMALL, width=200).pack(side="left", padx=(0, 8))
        ctk.CTkLabel(head, text="译文 / 统一表述", font=theme.FONT_SMALL).pack(side="left", expand=True, fill="x")

        # 先创建底部栏与计数标签（暂不 pack），避免 _add_row → _refresh_count 时 lbl_count 未初始化
        foot = ctk.CTkFrame(self, fg_color="transparent")
        self.lbl_count = ctk.CTkLabel(foot, text="", font=theme.FONT_SMALL, text_color=("gray40", "gray65"))

        self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.scroll.pack(fill="both", expand=True, padx=14, pady=(0, 8))

        for e in load_entries():
            self._add_row(e)

        if not self._rows:
            self._add_row(None)

        btn_top = ctk.CTkFrame(self, fg_color="transparent")
        btn_top.pack(fill="x", padx=18, pady=(0, 6))
        b1 = ctk.CTkButton(btn_top, text="+ 添加一行", width=120, command=lambda: self._add_row(None))
        theme.style_secondary_button(b1)
        b1.pack(side="left", padx=(0, 8))
        b2 = ctk.CTkButton(btn_top, text="从文件导入（追加）", width=160, command=self._import_file)
        theme.style_secondary_button(b2)
        b2.pack(side="left", padx=(0, 8))
        b3 = ctk.CTkButton(btn_top, text="清空列表", width=100, command=self._clear_all)
        theme.style_danger_button(b3)
        b3.pack(side="left")

        foot.pack(fill="x", padx=18, pady=(0, 14))
        self.lbl_count.pack(side="left")
        b_save = ctk.CTkButton(foot, text="保存", width=100, command=self._save)
        theme.style_primary_button(b_save)
        b_save.pack(side="right")
        b_close = ctk.CTkButton(foot, text="关闭", width=88, command=self.destroy)
        theme.style_secondary_button(b_close)
        b_close.pack(side="right", padx=(0, 10))

        self._refresh_count()
        self.after(50, self._show_on_top)

    def _show_on_top(self) -> None:
        try:
            self.lift()
            self.focus_force()
        except tk.TclError:
            pass

    def _add_row(self, entry: dict[str, object] | None) -> None:
        if entry is None:
            entry = {"term": "", "translation": "", "enabled": True}
        row = ctk.CTkFrame(
            self.scroll,
            fg_color=theme.card_fg(),
            corner_radius=8,
            border_width=1,
            border_color=("gray86", "gray30"),
        )
        row.pack(fill="x", pady=4)

        term_v = tk.StringVar(value=str(entry.get("term", "")))
        trans_v = tk.StringVar(value=str(entry.get("translation", "")))
        en_v = tk.IntVar(value=1 if entry.get("enabled", True) else 0)

        inner = ctk.CTkFrame(row, fg_color="transparent")
        inner.pack(fill="x", padx=8, pady=6)
        et = ctk.CTkEntry(inner, textvariable=term_v, width=200, placeholder_text="原文术语")
        theme.style_entry(et)
        et.pack(side="left", padx=(0, 8))
        eu = ctk.CTkEntry(inner, textvariable=trans_v, placeholder_text="译文或统一译名")
        theme.style_entry(eu)
        eu.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkCheckBox(inner, text="启用", font=theme.FONT_SMALL, variable=en_v).pack(side="left", padx=(0, 8))
        btn_del = ctk.CTkButton(inner, text="删", width=44, command=lambda r=row: self._remove_row(r))
        theme.style_danger_button(btn_del)
        btn_del.pack(side="left")

        self._rows.append(
            {
                "frame": row,
                "term_var": term_v,
                "trans_var": trans_v,
                "en_var": en_v,
            }
        )
        self._refresh_count()

    def _remove_row(self, frame: ctk.CTkFrame) -> None:
        self._rows = [r for r in self._rows if r["frame"] is not frame]
        frame.destroy()
        if not self._rows:
            self._add_row(None)
        self._refresh_count()

    def _clear_all(self) -> None:
        for r in list(self._rows):
            f = r["frame"]
            if isinstance(f, ctk.CTkFrame):
                f.destroy()
        self._rows.clear()
        self._add_row(None)
        self._refresh_count()

    def _import_file(self) -> None:
        p = filedialog.askopenfilename(
            title="选择术语表文本",
            filetypes=[("文本", "*.txt"), ("CSV/TSV", "*.csv *.tsv"), ("所有文件", "*.*")],
        )
        if not p:
            return
        try:
            text = Path(p).read_text(encoding="utf-8")
        except Exception as e:
            messagebox.showerror("读取失败", str(e))
            return
        parsed = parse_import_text(text)
        for item in parsed:
            self._add_row(item)
        self._refresh_count()
        messagebox.showinfo("导入", f"已追加 {len(parsed)} 条（来自文件）。")

    def _refresh_count(self) -> None:
        n = len(self._rows)
        self.lbl_count.configure(text=f"当前 {n} 行（空术语或空译文在保存时会被忽略）")

    def _save(self) -> None:
        out: list[dict[str, object]] = []
        for r in self._rows:
            t = str(r["term_var"].get()).strip()
            tr = str(r["trans_var"].get()).strip()
            if not t or not tr:
                continue
            out.append(
                {
                    "term": t,
                    "translation": tr,
                    "enabled": r["en_var"].get() == 1,
                }
            )
        save_entries(out)
        messagebox.showinfo("已保存", f"已写入 {len(out)} 条术语。")
        self.destroy()
