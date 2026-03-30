"""登录窗口（先于主界面）。"""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from .auth_store import User, login
from . import ui_theme as theme


class LoginWindow(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title("登录 · 论文阅读助手")
        self.geometry("460x400")
        self.minsize(420, 360)
        self.resizable(True, True)
        self.configure(fg_color=("gray94", "gray16"))

        self._result: User | None = None

        accent = ctk.CTkFrame(self, fg_color=theme.ACCENT, corner_radius=0, height=4)
        accent.pack(fill="x")
        accent.pack_propagate(False)

        # 根窗口只能统一用 pack 或 grid，不可与上面 accent.pack 混用 grid
        outer = ctk.CTkFrame(self, fg_color="transparent")
        outer.pack(fill="both", expand=True, padx=28, pady=28)

        box = ctk.CTkFrame(
            outer,
            corner_radius=16,
            fg_color=theme.card_fg(),
            border_width=1,
            border_color=("gray88", "gray30"),
        )
        box.pack(fill="both", expand=True)
        box.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(box, text="论文阅读助手", font=theme.FONT_TITLE, text_color=("gray15", "gray95")).grid(
            row=0, column=0, pady=(28, 4)
        )
        ctk.CTkLabel(
            box,
            text="多模型并行 · 文献摘要与复核",
            text_color=("gray40", "gray60"),
            font=theme.FONT_SMALL,
        ).grid(row=1, column=0, pady=(0, 22))

        ctk.CTkLabel(box, text="用户名", anchor="w", font=theme.FONT_SMALL).grid(
            row=2, column=0, sticky="ew", padx=24
        )
        self.user_var = tk.StringVar()
        self.entry_user = ctk.CTkEntry(
            box,
            textvariable=self.user_var,
            width=320,
            placeholder_text="请输入用户名",
        )
        theme.style_entry(self.entry_user)
        self.entry_user.grid(row=3, column=0, sticky="ew", padx=24, pady=(4, 12))

        ctk.CTkLabel(box, text="密码", anchor="w", font=theme.FONT_SMALL).grid(row=4, column=0, sticky="ew", padx=24)
        self.pwd_var = tk.StringVar()
        self.entry_pwd = ctk.CTkEntry(
            box,
            textvariable=self.pwd_var,
            show="*",
            width=320,
            placeholder_text="请输入密码",
        )
        theme.style_entry(self.entry_pwd)
        self.entry_pwd.grid(row=5, column=0, sticky="ew", padx=24, pady=(4, 20))

        self.entry_user.bind("<Return>", lambda e: self.entry_pwd.focus_set())
        self.entry_pwd.bind("<Return>", lambda e: self._try_login())

        btn_row = ctk.CTkFrame(box, fg_color="transparent")
        btn_row.grid(row=6, column=0, sticky="ew", padx=24, pady=(0, 8))
        btn_login = ctk.CTkButton(btn_row, text="登录", width=128, command=self._try_login)
        theme.style_primary_button(btn_login)
        btn_login.pack(side="left", padx=(0, 12))
        btn_quit = ctk.CTkButton(btn_row, text="退出", width=100, command=self._quit_cancel)
        theme.style_secondary_button(btn_quit)
        btn_quit.pack(side="left")

        ctk.CTkLabel(
            box,
            text="首次使用默认管理员：admin / admin123\n登录后可在「用户管理」中新增账户",
            text_color=("gray45", "gray58"),
            font=theme.FONT_CAPTION,
            wraplength=380,
            justify="left",
        ).grid(row=7, column=0, padx=24, pady=(12, 24))

        self.protocol("WM_DELETE_WINDOW", self._quit_cancel)
        self.after(80, self._focus_user)

    def _focus_user(self) -> None:
        try:
            self.entry_user.focus_set()
        except tk.TclError:
            pass

    def _quit_cancel(self) -> None:
        self._result = None
        self.destroy()

    def _try_login(self) -> None:
        u = (self.user_var.get() or "").strip()
        p = self.pwd_var.get() or ""
        if not u:
            messagebox.showwarning("提示", "请输入用户名。")
            return
        user = login(u, p)
        if user:
            self._result = user
            self.destroy()
        else:
            messagebox.showerror("登录失败", "用户名或密码错误。")

    def run_login(self) -> User | None:
        self.mainloop()
        return self._result
