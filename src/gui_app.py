"""Windows 11 风格桌面界面（CustomTkinter）。"""

from __future__ import annotations

import threading
import traceback
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from .auth_store import User
from .config import AppConfig, ModelEndpoint, new_model_id
from .exceptions import PipelineCancelled
from .glossary_dialog import GlossaryDialog
from .markdown_view import MarkdownResultView
from .pipeline import run_pipeline, run_proofread_pipeline
from .proofread_extract import is_supported_proofread_path
from .proofread_doc_view import ProofreadSourceView, revision_colors
from .revision_parse import parse_revisions_from_summary, strip_revisions_json_block
from .proofread_export import export_revised_document
from .revision_panel import RevisionReviewFrame
from . import ui_theme as theme

# 界面文案 → prompts.ANALYSIS_FOCUS_PRESETS 的 key
FOCUS_OPTIONS: list[tuple[str, str]] = [
    ("全面分析（默认）", "default"),
    ("侧重方法与算法", "methods"),
    ("侧重实验与结论", "experiments"),
    ("文献矩阵式要点", "matrix"),
]


class PaperReaderApp(ctk.CTk):
    def __init__(self, current_user: User) -> None:
        super().__init__()
        self.current_user = current_user
        self.title("论文阅读助手 · 多模型论文阅读")
        self.geometry("1100x760")
        # 顶栏多枚按钮需约 640px+，过小易与路径框叠在一起
        self.minsize(1020, 600)

        self.cfg = AppConfig.load()
        self._cancel_event = threading.Event()
        self._busy = False
        self._md_parallel: dict[str, MarkdownResultView] = {}
        self._task_mode: str = "paper"  # paper | word
        # 流式输出：后台线程极高频 on_delta → 合并到主线程再更新，避免数千次 after(0) 排队卡顿
        self._stream_lock = threading.Lock()
        self._summary_chunks_pending: list[str] = []
        self._summary_drain_scheduled = False
        self._parallel_chunks_pending: dict[str, list[str]] = {}
        self._parallel_drain_scheduled: dict[str, bool] = {}

        self._build_settings_bar()
        self._build_main()
        self._apply_task_mode_ui()

    def _build_settings_bar(self) -> None:
        # 顶栏与状态区放在同一 header 内，进度条与状态文字同列 pack，避免在根窗口上用
        # pack(before=...) 与下方 Tab 区域叠绘导致「乱码/重影」（Windows + CustomTkinter 常见）。
        accent = ctk.CTkFrame(self, fg_color=theme.ACCENT, corner_radius=0, height=3)
        accent.pack(fill="x")
        accent.pack_propagate(False)

        self.header = ctk.CTkFrame(self, fg_color="transparent")
        self.header.pack(fill="x", padx=16, pady=(12, 0))

        toolbar_card = ctk.CTkFrame(
            self.header,
            corner_radius=12,
            fg_color=theme.toolbar_card_fg(),
            border_width=1,
            border_color=("gray86", "gray30"),
        )
        toolbar_card.pack(fill="x", pady=(0, 8))

        seg_row = ctk.CTkFrame(toolbar_card, fg_color="transparent")
        seg_row.pack(fill="x", padx=14, pady=(10, 4))
        ctk.CTkLabel(seg_row, text="任务类型", font=theme.FONT_SMALL).pack(side="left", padx=(0, 8))
        self.task_seg = ctk.CTkSegmentedButton(
            seg_row,
            values=["论文阅读", "文档校对"],
            command=self._on_task_mode_change,
            font=theme.FONT_SMALL,
        )
        self.task_seg.pack(side="left")
        self.task_seg.set("论文阅读")

        top = ctk.CTkFrame(toolbar_card, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(12, 8))
        # 路径框单独占一列伸缩；按钮与用户区分列，避免与输入框挤在同一 pack 行里重叠
        top.grid_columnconfigure(1, weight=1, minsize=200)

        self.lbl_path = ctk.CTkLabel(top, text="PDF 文件", font=theme.FONT_SUB)
        self.lbl_path.grid(row=0, column=0, padx=(0, 8), pady=2, sticky="w")
        self.path_pdf_var = tk.StringVar()
        self.path_word_var = tk.StringVar()
        self.entry_path = ctk.CTkEntry(
            top,
            textvariable=self.path_pdf_var,
            placeholder_text="选择或粘贴论文 PDF 路径…",
        )
        theme.style_entry(self.entry_path)
        self.entry_path.grid(row=0, column=1, padx=(0, 12), pady=2, sticky="ew")

        actions = ctk.CTkFrame(top, fg_color="transparent")
        actions.grid(row=0, column=2, padx=(0, 12), pady=2, sticky="e")
        self.btn_browse = ctk.CTkButton(actions, text="浏览…", width=92, command=self._pick_pdf)
        theme.style_secondary_button(self.btn_browse)
        self.btn_browse.pack(side="left", padx=(0, 10))
        self.btn_action = ctk.CTkButton(
            actions,
            text="开始分析",
            width=120,
            command=self._on_main_action,
        )
        theme.style_primary_button(self.btn_action)
        self.btn_action.pack(side="left", padx=(0, 10))
        btn_api = ctk.CTkButton(actions, text="API 设置", width=108, command=self._open_settings)
        theme.style_secondary_button(btn_api)
        btn_api.pack(side="left")

        right = ctk.CTkFrame(top, fg_color="transparent")
        right.grid(row=0, column=3, padx=(0, 0), pady=2, sticky="e")
        if self.current_user.role == "admin":
            btn_users = ctk.CTkButton(
                right,
                text="用户管理",
                width=100,
                command=self._open_user_admin,
            )
            theme.style_secondary_button(btn_users)
            btn_users.pack(side="left", padx=(0, 12))
        ctk.CTkLabel(
            right,
            text=f"当前用户  {self.current_user.username}",
            text_color=("gray40", "gray65"),
            font=theme.FONT_SMALL,
        ).pack(side="left")

        row2 = ctk.CTkFrame(toolbar_card, fg_color="transparent")
        row2.pack(fill="x", padx=14, pady=(0, 6))
        self.lbl_focus = ctk.CTkLabel(row2, text="分析侧重", font=theme.FONT_SMALL)
        self.lbl_focus.pack(side="left", padx=(0, 8))
        self._focus_label_to_key = {lab: k for lab, k in FOCUS_OPTIONS}
        self._focus_key_to_label = {k: lab for lab, k in FOCUS_OPTIONS}
        init_focus = getattr(self.cfg, "analysis_focus", "default") or "default"
        init_label = self._focus_key_to_label.get(init_focus, FOCUS_OPTIONS[0][0])
        self.focus_var = tk.StringVar(value=init_label)
        self.focus_menu = ctk.CTkOptionMenu(
            row2,
            values=[x[0] for x in FOCUS_OPTIONS],
            variable=self.focus_var,
            command=self._on_focus_change,
            width=220,
        )
        self.focus_menu.pack(side="left", padx=(0, 12))
        btn_gloss = ctk.CTkButton(row2, text="术语库", width=88, command=self._open_glossary)
        theme.style_secondary_button(btn_gloss)
        btn_gloss.pack(side="left", padx=(0, 8))
        btn_about = ctk.CTkButton(row2, text="关于", width=72, command=self._open_about)
        theme.style_secondary_button(btn_about)
        btn_about.pack(side="left")

        self.status_row = ctk.CTkFrame(toolbar_card, fg_color="transparent")
        self.status_row.pack(fill="x", padx=14, pady=(0, 12))

        self.progress = ctk.CTkProgressBar(
            self.status_row,
            mode="indeterminate",
            height=10,
            progress_color=theme.ACCENT,
            fg_color=("gray88", "gray32"),
        )
        self.progress.pack(fill="x", pady=(0, 6))
        self.progress.pack_forget()

        self.status = ctk.CTkLabel(
            self.status_row,
            text="就绪",
            anchor="w",
            font=theme.FONT_SMALL,
            text_color=("gray35", "gray60"),
        )
        self.status.pack(fill="x", padx=2, pady=(0, 0))

    def _build_main(self) -> None:
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=(0, 16))

        self.tabs = ctk.CTkTabview(body, **theme.tabview_kwargs())
        self.tabs.pack(fill="both", expand=True)

        self.tabs.add("并行分析")
        self.tabs.add("总结")

        self.parallel_outer = ctk.CTkFrame(
            self.tabs.tab("并行分析"), fg_color="transparent"
        )
        self.parallel_outer.pack(fill="both", expand=True, padx=10, pady=10)
        self.parallel_tabview: ctk.CTkTabview | None = None
        self._hint_parallel = ctk.CTkLabel(
            self.parallel_outer,
            text="开始分析后，在此通过上方 Tab 切换各模型输出。",
            text_color=("gray45", "gray60"),
            font=theme.FONT_SMALL,
        )
        self._hint_parallel.pack(anchor="w", pady=(0, 6))

        # 「总结」：论文阅读为全宽汇总；文档校对为左（原文 | 汇总说明）+ 右批注边距
        summary_tab = self.tabs.tab("总结")
        self.summary_root = ctk.CTkFrame(summary_tab, fg_color="transparent")
        self.summary_root.pack(fill="both", expand=True, padx=0, pady=0)

        self.summary_split = ctk.CTkFrame(self.summary_root, fg_color="transparent")
        self.summary_split.pack(fill="both", expand=True)
        self.summary_split.grid_rowconfigure(0, weight=1)

        self.summary_doc_col = ctk.CTkFrame(
            self.summary_split,
            fg_color=("gray98", "gray16"),
            corner_radius=0,
        )

        self._word_summary_view = "doc"
        self.word_summary_seg = ctk.CTkSegmentedButton(
            self.summary_doc_col,
            values=["原文", "汇总说明"],
            command=self._on_word_summary_segment,
            font=theme.FONT_SMALL,
        )
        self.summary_body = ctk.CTkFrame(self.summary_doc_col, fg_color="transparent")
        self.summary_body.pack(fill="both", expand=True)

        self.md_summary = MarkdownResultView(self.summary_body)
        self.proofread_source_view = ProofreadSourceView(self.summary_body)
        self.md_summary.pack(fill="both", expand=True, padx=12, pady=12)
        self.proofread_source_view.pack_forget()

        self.summary_sep = ctk.CTkFrame(
            self.summary_split,
            width=1,
            fg_color=("gray82", "gray42"),
        )

        self.summary_margin_col = ctk.CTkFrame(
            self.summary_split,
            fg_color=("gray93", "gray22"),
            corner_radius=0,
        )
        self._margin_row = ctk.CTkFrame(self.summary_margin_col, fg_color="transparent")
        self._margin_row.pack(fill="both", expand=True)
        self.margin_accent = ctk.CTkFrame(
            self._margin_row,
            width=3,
            fg_color=("#b8b8b8", "#5a5a5a"),
        )
        self.margin_accent.pack(side="left", fill="y")
        self._margin_right = ctk.CTkFrame(self._margin_row, fg_color="transparent")
        self._margin_right.pack(side="left", fill="both", expand=True)
        ctk.CTkLabel(
            self._margin_right,
            text="批注",
            font=theme.FONT_SUB,
            text_color=("gray28", "gray72"),
        ).pack(anchor="w", padx=8, pady=(10, 4))
        self.revision_outer = ctk.CTkFrame(self._margin_right, fg_color="transparent")
        self.revision_outer.pack(fill="both", expand=True, padx=(4, 10), pady=(0, 10))

        self.revision_panel: RevisionReviewFrame | None = None
        self._proofread_source_text = ""
        self._proofread_source_text_initial = ""
        self._proofread_accents: list[str] = []
        self._proofread_bgs: list[str] = []
        self._proofread_doc_path: str = ""

        self._layout_summary_split()
        self._apply_summary_left_layout()

    def _parallel_hint_text(self) -> str:
        if self._task_mode == "word":
            return "开始校对后，在此切换各模型输出；完成后在「总结」页左侧看原文与连接线、右侧看批注。"
        return "开始分析后，在此通过上方 Tab 切换各模型输出。"

    def _clear_parallel_ui(self) -> None:
        self._md_parallel.clear()
        self.parallel_tabview = None
        for w in self.parallel_outer.winfo_children():
            w.destroy()
        self._hint_parallel = None  # type: ignore[assignment]

    def _build_parallel_panels(self, models: list[ModelEndpoint]) -> None:
        self._clear_parallel_ui()
        self._hint_parallel = ctk.CTkLabel(
            self.parallel_outer,
            text=self._parallel_hint_text(),
            text_color=("gray45", "gray60"),
            font=theme.FONT_SMALL,
        )
        self._hint_parallel.pack(anchor="w", pady=(0, 6))
        tv = ctk.CTkTabview(self.parallel_outer, **theme.tabview_kwargs())
        tv.pack(fill="both", expand=True)
        self.parallel_tabview = tv

        name_count: dict[str, int] = {}
        for m in models:
            base = (m.display_name or "").strip() or m.id
            name_count[base] = name_count.get(base, 0) + 1
            n = name_count[base]
            tab_name = f"{base} ({n})" if n > 1 else base
            tv.add(tab_name)
            tab = tv.tab(tab_name)
            md = MarkdownResultView(tab)
            md.pack(fill="both", expand=True, padx=4, pady=4)
            self._md_parallel[m.id] = md

    def _on_main_action(self) -> None:
        if self._busy:
            self._cancel_run()
        elif self._task_mode == "paper":
            self._start_run()
        else:
            self._start_word_run()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        start_label = "开始校对" if self._task_mode == "word" else "开始分析"
        stop_label = "停止校对" if self._task_mode == "word" else "停止分析"
        if busy:
            self.progress.pack(fill="x", pady=(0, 4))
            self.progress.start()
            self.btn_action.configure(text=stop_label)
            theme.style_danger_button(self.btn_action)
            if hasattr(self, "task_seg"):
                self.task_seg.configure(state="disabled")
        else:
            self.progress.stop()
            self.progress.pack_forget()
            self.btn_action.configure(text=start_label)
            theme.style_primary_button(self.btn_action)
            if hasattr(self, "task_seg"):
                self.task_seg.configure(state="normal")

    def _cancel_run(self) -> None:
        self._cancel_event.set()
        self._log_status("正在停止…（稍候）")

    def _on_pipeline_cancelled(self) -> None:
        for md in self._md_parallel.values():
            md.flush_render()
        self.md_summary.flush_render()
        self._set_busy(False)
        self._log_status(
            "已停止校对（可查看已生成的部分内容）"
            if self._task_mode == "word"
            else "已停止分析（可查看已生成的部分内容）"
        )
        if hasattr(self, "revision_outer"):
            self._show_revision_placeholder()
        if self._task_mode == "word" and hasattr(self, "proofread_source_view"):
            try:
                self.proofread_source_view.clear()
                self.proofread_source_view.set_document(
                    "（已停止；若需完整原文与批注，请重新运行校对。）"
                )
            except tk.TclError:
                pass

    def _log_status(self, msg: str) -> None:
        self.status.configure(text=msg)
        self.update_idletasks()

    def _append_parallel(self, model_id: str, chunk: str) -> None:
        md = self._md_parallel.get(model_id)
        if md:
            md.append_chunk(chunk)

    def _enqueue_parallel_stream_chunk(self, mid: str, chunk: str) -> None:
        with self._stream_lock:
            self._parallel_chunks_pending.setdefault(mid, []).append(chunk)
            if not self._parallel_drain_scheduled.get(mid):
                self._parallel_drain_scheduled[mid] = True
                self.after(0, lambda m=mid: self._drain_parallel_pending(m))

    def _drain_parallel_pending(self, mid: str) -> None:
        with self._stream_lock:
            lst = self._parallel_chunks_pending.get(mid)
            if not lst:
                self._parallel_drain_scheduled[mid] = False
                return
            merged = "".join(lst)
            lst.clear()
        self._append_parallel(mid, merged)
        with self._stream_lock:
            if self._parallel_chunks_pending.get(mid):
                self.after(0, lambda m=mid: self._drain_parallel_pending(m))
            else:
                self._parallel_drain_scheduled[mid] = False

    def _enqueue_summary_stream_chunk(self, chunk: str) -> None:
        with self._stream_lock:
            self._summary_chunks_pending.append(chunk)
            if not self._summary_drain_scheduled:
                self._summary_drain_scheduled = True
                self.after(0, self._drain_summary_pending)

    def _drain_summary_pending(self) -> None:
        with self._stream_lock:
            if not self._summary_chunks_pending:
                self._summary_drain_scheduled = False
                return
            merged = "".join(self._summary_chunks_pending)
            self._summary_chunks_pending.clear()
        self._append_summary_chunk(merged)
        with self._stream_lock:
            if self._summary_chunks_pending:
                self.after(0, self._drain_summary_pending)
            else:
                self._summary_drain_scheduled = False

    def _append_summary(self, chunk: str) -> None:
        self.md_summary.append_chunk(chunk)

    def _pick_pdf(self) -> None:
        p = filedialog.askopenfilename(
            title="选择论文 PDF",
            filetypes=[("PDF", "*.pdf"), ("所有文件", "*.*")],
        )
        if p:
            self.path_pdf_var.set(p)

    def _pick_word(self) -> None:
        p = filedialog.askopenfilename(
            title="选择待校对文档",
            filetypes=[
                (
                    "所有支持格式",
                    "*.txt *.md *.docx *.wps *.doc *.rtf *.odt *.htm *.html *.log *.csv *.json *.xml",
                ),
                ("纯文本", "*.txt *.md *.log"),
                ("Word / WPS", "*.docx *.wps *.doc"),
                ("RTF", "*.rtf"),
                ("OpenDocument", "*.odt"),
                ("网页", "*.htm *.html"),
                ("所有文件", "*.*"),
            ],
        )
        if p:
            self.path_word_var.set(p)

    def _on_task_mode_change(self, value: str) -> None:
        self._task_mode = "word" if value == "文档校对" else "paper"
        self._apply_task_mode_ui()

    def _apply_task_mode_ui(self) -> None:
        if self._task_mode == "word":
            self.lbl_path.configure(text="待校对文档")
            self.entry_path.configure(
                textvariable=self.path_word_var,
                placeholder_text="支持 .txt / .docx / .wps / .rtf / .odt 等…",
            )
            self.btn_browse.configure(command=self._pick_word)
            self.lbl_focus.configure(text="校对侧重")
        else:
            self.lbl_path.configure(text="PDF 文件")
            self.entry_path.configure(
                textvariable=self.path_pdf_var,
                placeholder_text="选择或粘贴论文 PDF 路径…",
            )
            self.btn_browse.configure(command=self._pick_pdf)
            self.lbl_focus.configure(text="分析侧重")
        if not self._busy:
            self.btn_action.configure(text="开始校对" if self._task_mode == "word" else "开始分析")
        if getattr(self, "_hint_parallel", None) is not None:
            try:
                self._hint_parallel.configure(text=self._parallel_hint_text())
            except tk.TclError:
                pass
        if hasattr(self, "revision_outer") and not self._busy:
            self._show_revision_placeholder()
        self._layout_summary_split()
        self._apply_summary_left_layout()

    def _on_word_summary_segment(self, value: str) -> None:
        if value == "原文":
            self._show_word_summary_pane("doc")
        else:
            self._show_word_summary_pane("summary")

    def _show_word_summary_pane(self, which: str) -> None:
        if not hasattr(self, "summary_body"):
            return
        self._word_summary_view = which
        self.md_summary.pack_forget()
        self.proofread_source_view.pack_forget()
        if which == "doc":
            self.proofread_source_view.pack(fill="both", expand=True, padx=12, pady=(0, 12))
            try:
                self.word_summary_seg.set("原文")
            except (tk.TclError, AttributeError):
                pass
        else:
            self.md_summary.pack(fill="both", expand=True, padx=12, pady=(0, 12))
            try:
                self.word_summary_seg.set("汇总说明")
            except (tk.TclError, AttributeError):
                pass

    def _apply_summary_left_layout(self) -> None:
        """论文阅读：仅 Markdown 汇总。文档校对：分段切换原文 / 汇总说明。"""
        if not hasattr(self, "summary_body"):
            return
        if self._task_mode == "paper":
            try:
                self.word_summary_seg.pack_forget()
            except (tk.TclError, AttributeError):
                pass
            self.proofread_source_view.pack_forget()
            self.md_summary.pack(fill="both", expand=True, padx=12, pady=12)
            return
        try:
            self.word_summary_seg.pack(anchor="w", padx=12, pady=(10, 6))
        except (tk.TclError, AttributeError):
            pass
        self._show_word_summary_pane(getattr(self, "_word_summary_view", "doc"))

    def _layout_summary_split(self) -> None:
        """论文阅读：仅左侧汇总全宽。文档校对：左正文 + 竖线 + 右侧批注边距（Word 审阅布局）。"""
        if not hasattr(self, "summary_split"):
            return
        self.summary_split.grid_rowconfigure(0, weight=1)
        if self._task_mode == "word":
            self.summary_split.grid_columnconfigure(0, weight=3, minsize=200)
            self.summary_split.grid_columnconfigure(1, weight=0, minsize=1)
            self.summary_split.grid_columnconfigure(2, weight=2, minsize=260)
            self.summary_doc_col.grid(row=0, column=0, sticky="nsew", padx=(10, 0), pady=10)
            self.summary_sep.grid(row=0, column=1, sticky="ns", padx=0, pady=10)
            self.summary_margin_col.grid(row=0, column=2, sticky="nsew", padx=(0, 10), pady=10)
        else:
            self.summary_split.grid_columnconfigure(0, weight=1)
            self.summary_split.grid_columnconfigure(1, weight=0, minsize=0)
            self.summary_split.grid_columnconfigure(2, weight=0, minsize=0)
            self.summary_doc_col.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
            self.summary_sep.grid_remove()
            self.summary_margin_col.grid_remove()

    def _clear_revision_tab(self) -> None:
        for w in self.revision_outer.winfo_children():
            w.destroy()
        self.revision_panel = None

    def _show_revision_placeholder(self) -> None:
        self._clear_revision_tab()
        if self._task_mode == "paper":
            msg = "当前为「论文阅读」模式；切换到「文档校对」并完成校对后，可在本页查看原文与批注。"
        else:
            msg = (
                "校对完成后，左侧「原文」显示抽取的文档正文（可切换「汇总说明」看模型文字）；\n"
                "右侧为批注。汇总需在文末输出 ---REVISIONS_JSON---。"
            )
        if self._task_mode == "word" and hasattr(self, "proofread_source_view"):
            self.proofread_source_view.clear()
            self.proofread_source_view.set_document("（校对完成后在此显示原文，并与右侧批注用同色线连接。）")
        ctk.CTkLabel(
            self.revision_outer,
            text=msg,
            font=theme.FONT_BODY,
            text_color=("gray35", "gray60"),
            justify="left",
            anchor="w",
            wraplength=900,
        ).pack(anchor="w", pady=20)

    def _on_revision_state_changed(self) -> None:
        if self._task_mode != "word":
            return
        self._sync_proofread_document_to_revisions()

    def _sync_proofread_document_to_revisions(self) -> None:
        """根据右侧已接受项，从初始原文重算左侧正文并仅高亮仍为待处理的批注。"""
        if not self.revision_panel:
            return
        rows = self.revision_panel.get_revisions_with_state()
        initial = self._proofread_source_text_initial or ""
        text = initial
        for r in rows:
            if r.get("state") == "accepted":
                o = str(r.get("original", ""))
                rep = str(r.get("replacement", ""))
                if o and o in text:
                    text = text.replace(o, rep, 1)
        self._proofread_source_text = text
        self.proofread_source_view.set_document(text)
        self.proofread_source_view.apply_revision_highlights_with_states(
            rows, self._proofread_accents, self._proofread_bgs
        )

    def _populate_revision_panel(self, summary_text: str, source_text: str) -> None:
        self._proofread_source_text_initial = source_text or ""
        self._proofread_source_text = source_text or ""
        self._clear_revision_tab()
        revs = parse_revisions_from_summary(summary_text or "")

        accents, bgs = revision_colors(len(revs))
        self._proofread_accents = accents
        self._proofread_bgs = bgs
        if self._task_mode == "word":
            self._word_summary_view = "doc"
            self._show_word_summary_pane("doc")
            self.proofread_source_view.set_document(self._proofread_source_text)
            pending_rows: list[dict[str, object]] = [
                {"original": x.get("original", ""), "replacement": x.get("replacement", ""), "state": "pending"}
                for x in revs
            ]
            self.proofread_source_view.apply_revision_highlights_with_states(pending_rows, accents, bgs)

        if not revs:
            ctk.CTkLabel(
                self.revision_outer,
                text="未从汇总结果中解析到修订清单。",
                font=theme.FONT_SUB,
                text_color=("gray25", "gray80"),
                wraplength=280,
                justify="left",
                anchor="w",
            ).pack(anchor="w", pady=(8, 4))
            ctk.CTkLabel(
                self.revision_outer,
                text="请切换到「汇总说明」查看模型输出，并确认文末含 ---REVISIONS_JSON--- … ---END---。",
                font=theme.FONT_SMALL,
                text_color=("gray40", "gray65"),
                wraplength=280,
                justify="left",
                anchor="w",
            ).pack(anchor="w")
            return

        scroll_container = ctk.CTkFrame(self.revision_outer, fg_color="transparent")
        scroll_container.pack(fill="both", expand=True)
        name = (self.current_user.username or "校对").strip() or "校对"
        self.revision_panel = RevisionReviewFrame(
            scroll_container,
            revs,
            reviewer_name=name,
            accent_colors=accents,
            on_state_change=self._on_revision_state_changed,
        )
        self.revision_panel.pack(fill="both", expand=True)

        foot = ctk.CTkFrame(self.revision_outer, fg_color="transparent")
        foot.pack(fill="x", pady=(10, 0))
        btn_exp = ctk.CTkButton(
            foot,
            text="导出已修订文档",
            width=200,
            command=self._export_applied_proofread,
        )
        theme.style_primary_button(btn_exp)
        btn_exp.pack(side="left")

    def _export_applied_proofread(self) -> None:
        if not self.revision_panel:
            messagebox.showinfo("提示", "没有可导出的修订数据。")
            return
        rows = self.revision_panel.get_revisions_with_state()
        if not any(r.get("state") == "accepted" for r in rows):
            messagebox.showinfo("提示", "请至少「接受」一条修订后再导出。")
            return
        src = (self._proofread_doc_path or "").strip()
        if not src or not Path(src).is_file():
            messagebox.showerror("错误", "未找到校对前的原始文件路径，请重新运行文档校对。")
            return
        src_path = Path(src)
        stem = src_path.stem
        if stem.endswith("_已修订"):
            default_name = f"{stem}{src_path.suffix}"
        else:
            default_name = f"{stem}_已修订{src_path.suffix}"
        path = filedialog.asksaveasfilename(
            defaultextension=src_path.suffix,
            initialfile=default_name,
            filetypes=[("与原文件相同类型", f"*{src_path.suffix}"), ("所有文件", "*.*")],
            title="导出已修订文档",
        )
        if not path:
            return
        dest = Path(path)
        try:
            export_revised_document(src_path, dest, rows)
        except Exception as e:
            messagebox.showerror("导出失败", str(e))
            return
        messagebox.showinfo("完成", f"已保存：\n{dest}")

    def _start_run(self) -> None:
        pdf = (self.path_pdf_var.get() or "").strip()
        if not pdf or not Path(pdf).is_file():
            messagebox.showerror("错误", "请选择有效的 PDF 文件。")
            return
        self.cfg = AppConfig.load()
        parallel = self.cfg.parallel_models()
        if not parallel:
            messagebox.showerror(
                "配置不完整",
                "请先在「API 设置」中勾选「参与并行分析」，并为所选模型填写有效的 API Key。",
            )
            return
        sm = self.cfg.summary_model()
        if not sm or not (sm.api_key or "").strip():
            messagebox.showerror(
                "配置不完整",
                "请先在「API 设置」中指定「用作最终总结」的模型，并填写其 API Key。",
            )
            return

        self._build_parallel_panels(parallel)
        with self._stream_lock:
            self._summary_chunks_pending.clear()
            self._summary_drain_scheduled = False
            self._parallel_chunks_pending.clear()
            self._parallel_drain_scheduled.clear()
        self.md_summary.clear()
        self._show_revision_placeholder()

        self._stream_summary_logged = False
        self._cancel_event.clear()
        self._set_busy(True)
        self._log_status("运行中…")
        self.tabs.set("并行分析")

        def work() -> None:
            try:

                def prog(m: str) -> None:
                    self.after(0, lambda msg=m: self._log_status(msg))

                def on_parallel_chunk(mid: str, chunk: str) -> None:
                    self._enqueue_parallel_stream_chunk(mid, chunk)

                def on_summary_chunk(chunk: str) -> None:
                    self._enqueue_summary_stream_chunk(chunk)

                result = run_pipeline(
                    self.cfg,
                    pdf,
                    progress=prog,
                    cancel_event=self._cancel_event,
                    on_parallel_chunk=on_parallel_chunk,
                    on_summary_chunk=on_summary_chunk,
                )

                def done() -> None:
                    for md in self._md_parallel.values():
                        md.flush_render()
                    self.md_summary.flush_render()
                    info = f"全部完成（{result.extract.page_count} 页）"
                    if result.extract.truncated:
                        info += "；正文已截断，见提取说明。"
                    self._log_status(info)
                    self._set_busy(False)
                    self.tabs.set("总结")
                    self._show_revision_placeholder()

                self.after(0, done)
            except PipelineCancelled:
                self.after(0, self._on_pipeline_cancelled)
            except Exception as e:
                err_msg = f"{type(e).__name__}: {e}"
                self.after(
                    0,
                    lambda msg=err_msg: (
                        self._set_busy(False),
                        self._log_status("出错"),
                        messagebox.showerror("分析失败", msg),
                    ),
                )

        threading.Thread(target=work, daemon=True).start()

    def _start_word_run(self) -> None:
        docx = (self.path_word_var.get() or "").strip()
        if not docx or not Path(docx).is_file():
            messagebox.showerror("错误", "请选择有效的文档文件。")
            return
        if not is_supported_proofread_path(docx):
            messagebox.showerror(
                "不支持的格式",
                "当前支持：.txt .md .markdown .log .csv .json .xml .htm .html "
                ".docx .wps .doc .rtf .odt\n\n"
                "若为其它格式，请先用 WPS/Word 另存为上述类型之一。",
            )
            return
        self.cfg = AppConfig.load()
        parallel = self.cfg.parallel_models()
        if not parallel:
            messagebox.showerror(
                "配置不完整",
                "请先在「API 设置」中勾选「参与并行分析」，并为所选模型填写有效的 API Key。",
            )
            return
        sm = self.cfg.summary_model()
        if not sm or not (sm.api_key or "").strip():
            messagebox.showerror(
                "配置不完整",
                "请先在「API 设置」中指定「用作最终总结」的模型，并填写其 API Key。",
            )
            return

        self._build_parallel_panels(parallel)
        with self._stream_lock:
            self._summary_chunks_pending.clear()
            self._summary_drain_scheduled = False
            self._parallel_chunks_pending.clear()
            self._parallel_drain_scheduled.clear()
        self.md_summary.clear()
        self._show_revision_placeholder()

        self._stream_summary_logged = False
        self._cancel_event.clear()
        self._proofread_doc_path = ""
        self._set_busy(True)
        self._log_status("运行中…")
        self.tabs.set("并行分析")

        def work() -> None:
            try:

                def prog(m: str) -> None:
                    self.after(0, lambda msg=m: self._log_status(msg))

                def on_parallel_chunk(mid: str, chunk: str) -> None:
                    self._enqueue_parallel_stream_chunk(mid, chunk)

                def on_summary_chunk(chunk: str) -> None:
                    self._enqueue_summary_stream_chunk(chunk)

                result = run_proofread_pipeline(
                    self.cfg,
                    docx,
                    progress=prog,
                    cancel_event=self._cancel_event,
                    on_parallel_chunk=on_parallel_chunk,
                    on_summary_chunk=on_summary_chunk,
                )

                def done() -> None:
                    for md in self._md_parallel.values():
                        md.flush_render()
                    self.md_summary.flush_render()
                    stripped = strip_revisions_json_block(self.md_summary.get_markdown())
                    self.md_summary.set_markdown(stripped)
                    fmt = getattr(result.extract, "format_label", "文档")
                    info = f"校对完成（{fmt}，约 {result.extract.paragraph_count} 段/行）"
                    if result.extract.truncated:
                        info += "；正文已截断。"
                    self._log_status(info)
                    self._set_busy(False)
                    self._proofread_doc_path = str(Path(docx).resolve())
                    self._populate_revision_panel(result.summary_text, result.doc_text)
                    self.tabs.set("总结")

                self.after(0, done)
            except PipelineCancelled:
                self.after(0, self._on_pipeline_cancelled)
            except Exception as e:
                err_msg = f"{type(e).__name__}: {e}"
                self.after(
                    0,
                    lambda msg=err_msg: (
                        self._set_busy(False),
                        self._log_status("出错"),
                        messagebox.showerror("校对失败", msg),
                    ),
                )

        threading.Thread(target=work, daemon=True).start()

    def _append_summary_chunk(self, chunk: str) -> None:
        self.md_summary.append_chunk(chunk)
        if not getattr(self, "_stream_summary_logged", False):
            self._stream_summary_logged = True
            self._log_status(
                "汇总模型流式输出中…" if self._task_mode == "word" else "总结模型流式输出中…"
            )

    def _open_settings(self) -> None:
        try:
            self._settings_dialog = SettingsDialog(self, AppConfig.load())
        except Exception:
            messagebox.showerror(
                "无法打开设置",
                traceback.format_exc(),
            )

    def _open_user_admin(self) -> None:
        if self.current_user.role != "admin":
            return
        try:
            from .user_admin_dialog import UserAdminDialog

            UserAdminDialog(self)
        except Exception:
            messagebox.showerror("无法打开用户管理", traceback.format_exc())

    def _on_focus_change(self, choice: str) -> None:
        key = self._focus_label_to_key.get(choice, "default")
        self.cfg.analysis_focus = key
        self.cfg.save()

    def _open_glossary(self) -> None:
        try:
            GlossaryDialog(self)
        except Exception:
            messagebox.showerror("无法打开术语库", traceback.format_exc())

    def _open_about(self) -> None:
        win = ctk.CTkToplevel(self)
        win.title("关于")
        win.geometry("560x340")
        win.minsize(480, 280)
        win.transient(self)
        win.resizable(True, True)
        win.configure(fg_color=("gray96", "gray17"))
        ctk.CTkLabel(
            win,
            text="论文阅读助手",
            font=theme.FONT_HEAD,
        ).pack(anchor="w", padx=18, pady=(16, 6))
        body = (
            "多模型并行阅读 PDF，并生成复核后的中文总结。\n\n"
            "「分析侧重」「术语库」等能力在思路上参考了开源项目 Paper Burner X（浏览器端文献工具）；"
            "本程序为独立实现的桌面客户端，未嵌入或复制其前端源码。\n\n"
            "Paper Burner X 仓库：\n"
            "https://github.com/alaJiangSir/paper-burner-x-ala\n\n"
            "使用第三方 API 时请遵守各服务商条款；术语与模型输出仅供参考，请以原文为准。"
        )
        tb = ctk.CTkTextbox(
            win,
            font=theme.FONT_SMALL,
            corner_radius=10,
            border_width=1,
            border_color=("gray82", "gray32"),
            fg_color=("gray99", "gray14"),
            wrap="word",
        )
        tb.pack(fill="both", expand=True, padx=18, pady=(0, 12))
        tb.insert("1.0", body)
        tb.configure(state="disabled")
        btn = ctk.CTkButton(win, text="关闭", width=100, command=win.destroy)
        theme.style_primary_button(btn)
        btn.pack(pady=(0, 14))
        win.after(50, lambda: (win.lift(), win.focus_force()))


class SettingsDialog(ctk.CTkToplevel):
    """可增删模型、勾选并行、单选总结。"""

    def __init__(self, master: ctk.CTk, cfg: AppConfig) -> None:
        super().__init__(master)
        self.title("API 与模型编排")
        self.geometry("920x780")
        self.minsize(720, 560)
        self.cfg = cfg
        self.transient(master)
        self.resizable(True, True)
        self.configure(fg_color=("gray96", "gray17"))

        self.summary_var = tk.StringVar(value=cfg.summary_model_id or "")
        self._rows: list[dict[str, object]] = []

        ctk.CTkLabel(
            self,
            text="API 与模型编排",
            font=theme.FONT_HEAD,
            anchor="w",
        ).pack(anchor="w", padx=18, pady=(16, 4))
        hint = ctk.CTkLabel(
            self,
            text="添加 OpenAI 兼容接口；勾选「并行」可多路同时分析；「总结」单选一路做最终汇总。",
            wraplength=860,
            font=theme.FONT_SMALL,
            text_color=("gray35", "gray60"),
        )
        hint.pack(anchor="w", padx=18, pady=(0, 10))

        scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=14, pady=(0, 8))

        for m in cfg.models:
            if isinstance(m, dict):
                self._add_model_row(scroll, ModelEndpoint.from_dict(m))

        btn_add = ctk.CTkButton(
            scroll,
            text="+ 添加新模型",
            width=148,
            command=lambda: self._add_model_row(scroll, None),
        )
        theme.style_secondary_button(btn_add)
        btn_add.pack(anchor="w", pady=10)

        foot = ctk.CTkFrame(self, fg_color="transparent")
        foot.pack(fill="x", padx=18, pady=8)
        ctk.CTkLabel(foot, text="正文最大字符数", font=theme.FONT_SMALL).grid(
            row=0, column=0, sticky="w", padx=(0, 10)
        )
        self.max_chars = tk.StringVar(value=str(cfg.max_paper_chars))
        e1 = ctk.CTkEntry(foot, textvariable=self.max_chars, width=120)
        theme.style_entry(e1)
        e1.grid(row=0, column=1, sticky="w")
        ctk.CTkLabel(foot, text="表格补充最大字符数", font=theme.FONT_SMALL).grid(
            row=1, column=0, sticky="w", pady=(10, 0)
        )
        self.max_extra = tk.StringVar(value=str(cfg.max_extra_chars))
        e2 = ctk.CTkEntry(foot, textvariable=self.max_extra, width=120)
        theme.style_entry(e2)
        e2.grid(row=1, column=1, sticky="w", pady=(10, 0))

        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(fill="x", padx=18, pady=(0, 14))
        btn_save = ctk.CTkButton(btn_row, text="保存", width=100, command=self._save)
        theme.style_primary_button(btn_save)
        btn_save.pack(side="right")

        self.after(50, self._show_on_top)

    def _show_on_top(self) -> None:
        try:
            self.lift()
            self.focus_force()
        except tk.TclError:
            pass

    def _add_model_row(self, parent: ctk.CTkScrollableFrame, ep: ModelEndpoint | None) -> None:
        if ep is None:
            ep = ModelEndpoint(
                id=new_model_id(),
                display_name="新模型",
                api_key="",
                base_url="https://api.openai.com/v1",
                model_name="gpt-4o-mini",
                extra_body_json="",
            )
        row = ctk.CTkFrame(
            parent,
            fg_color=theme.card_fg(),
            corner_radius=10,
            border_width=1,
            border_color=("gray86", "gray30"),
        )
        row.pack(fill="x", pady=6)

        head = ctk.CTkFrame(row, fg_color="transparent")
        head.pack(fill="x", padx=10, pady=8)
        ctk.CTkLabel(head, text=f"ID: {ep.id}", text_color=("gray45", "gray60"), font=theme.FONT_SMALL).pack(
            side="left"
        )
        btn_del = ctk.CTkButton(
            head,
            text="删除",
            width=64,
            command=lambda r=row: self._remove_row(r),
        )
        theme.style_danger_button(btn_del)
        btn_del.pack(side="right")

        par = tk.IntVar(value=1 if ep.id in self.cfg.parallel_model_ids else 0)
        ctk.CTkCheckBox(head, text="参与并行分析", font=theme.FONT_SMALL, variable=par).pack(
            side="right", padx=12
        )

        ctk.CTkRadioButton(
            head,
            text="用作最终总结",
            font=theme.FONT_SMALL,
            variable=self.summary_var,
            value=ep.id,
        ).pack(side="right", padx=8)

        g = ctk.CTkFrame(row, fg_color="transparent")
        g.pack(fill="x", padx=10, pady=(0, 10))

        ctk.CTkLabel(g, text="显示名称", font=theme.FONT_SMALL).grid(row=0, column=0, sticky="w", padx=(0, 6))
        name_v = tk.StringVar(value=ep.display_name)
        en = ctk.CTkEntry(g, textvariable=name_v, width=200)
        theme.style_entry(en)
        en.grid(row=0, column=1, sticky="we", padx=(0, 12))

        ctk.CTkLabel(g, text="Base URL", font=theme.FONT_SMALL).grid(row=1, column=0, sticky="nw", pady=(8, 0))
        url_v = tk.StringVar(value=ep.base_url)
        eu = ctk.CTkEntry(g, textvariable=url_v, width=520)
        theme.style_entry(eu)
        eu.grid(row=1, column=1, columnspan=3, sticky="we", pady=(8, 0))

        ctk.CTkLabel(g, text="API Key", font=theme.FONT_SMALL).grid(row=2, column=0, sticky="nw", pady=(8, 0))
        key_v = tk.StringVar(value=ep.api_key)
        ek = ctk.CTkEntry(g, textvariable=key_v, width=520, show="*")
        theme.style_entry(ek)
        ek.grid(row=2, column=1, columnspan=3, sticky="we", pady=(8, 0))

        ctk.CTkLabel(g, text="模型名", font=theme.FONT_SMALL).grid(row=3, column=0, sticky="w", pady=(8, 0))
        mod_v = tk.StringVar(value=ep.model_name)
        em = ctk.CTkEntry(g, textvariable=mod_v, width=240)
        theme.style_entry(em)
        em.grid(row=3, column=1, sticky="w", pady=(8, 0))

        ctk.CTkLabel(g, text="额外 JSON（可选）", font=theme.FONT_SMALL).grid(
            row=4, column=0, columnspan=2, sticky="w", pady=(8, 0)
        )
        ex_v = tk.StringVar(value=ep.extra_body_json)
        ex = ctk.CTkEntry(g, textvariable=ex_v, width=620)
        theme.style_entry(ex)
        ex.grid(row=5, column=0, columnspan=4, sticky="we", pady=(4, 0))

        g.grid_columnconfigure(1, weight=1)

        self._rows.append(
            {
                "frame": row,
                "id": ep.id,
                "name_var": name_v,
                "url_var": url_v,
                "key_var": key_v,
                "model_var": mod_v,
                "extra_var": ex_v,
                "parallel_var": par,
            }
        )

    def _remove_row(self, frame: ctk.CTkFrame) -> None:
        self._rows = [r for r in self._rows if r["frame"] is not frame]
        frame.destroy()

    def _save(self) -> None:
        try:
            models: list[dict] = []
            parallel_ids: list[str] = []
            for r in self._rows:
                mid = str(r["id"])
                models.append(
                    {
                        "id": mid,
                        "display_name": r["name_var"].get().strip() or mid,
                        "api_key": r["key_var"].get().strip(),
                        "base_url": r["url_var"].get().strip(),
                        "model_name": r["model_var"].get().strip(),
                        "extra_body_json": r["extra_var"].get().strip(),
                    }
                )
                if r["parallel_var"].get() == 1:
                    parallel_ids.append(mid)

            sid = self.summary_var.get().strip()
            if not models:
                messagebox.showerror("错误", "至少保留一个模型。")
                return
            if not parallel_ids:
                messagebox.showerror("错误", "请至少勾选一个「参与并行分析」的模型。")
                return
            if not sid or not any(m["id"] == sid for m in models):
                messagebox.showerror("错误", "请选择一个「用作最终总结」的模型。")
                return

            self.cfg.models = models
            self.cfg.parallel_model_ids = parallel_ids
            self.cfg.summary_model_id = sid
            self.cfg.max_paper_chars = int(self.max_chars.get().strip())
            self.cfg.max_extra_chars = int(self.max_extra.get().strip())
            self.cfg.config_version = 2
            self.cfg.save()
            messagebox.showinfo("已保存", "配置已写入本地。")
            self.destroy()
        except ValueError:
            messagebox.showerror("格式错误", "数字字段请输入整数。")


def run_app() -> None:
    ctk.set_appearance_mode("system")
    ctk.set_default_color_theme("blue")

    from .auth_store import ensure_default_admin
    from .login_window import LoginWindow

    ensure_default_admin()
    login = LoginWindow()
    user = login.run_login()
    if user is None:
        return

    app = PaperReaderApp(current_user=user)
    app.mainloop()
