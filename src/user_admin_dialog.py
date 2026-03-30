"""管理员：新增 / 删除本地账户。"""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from .auth_store import add_user, delete_user, list_users
from . import ui_theme as theme


class UserAdminDialog(ctk.CTkToplevel):
    def __init__(self, master: ctk.CTk) -> None:
        super().__init__(master)
        self.title("用户管理")
        self.geometry("580x500")
        self.minsize(500, 420)
        self.transient(master)
        self.resizable(True, True)
        self.configure(fg_color=("gray96", "gray17"))

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(4, weight=1)

        ctk.CTkLabel(self, text="用户管理", font=theme.FONT_HEAD, anchor="w").grid(
            row=0, column=0, sticky="w", padx=18, pady=(16, 4)
        )
        ctk.CTkLabel(
            self,
            text="添加登录账户；删除后不可恢复（须保留至少一名管理员）。",
            font=theme.FONT_SMALL,
            text_color=("gray38", "gray58"),
            anchor="w",
        ).grid(row=1, column=0, sticky="w", padx=18, pady=(0, 10))

        form_card = ctk.CTkFrame(
            self,
            corner_radius=12,
            fg_color=theme.card_fg(),
            border_width=1,
            border_color=("gray86", "gray30"),
        )
        form_card.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 10))
        form = ctk.CTkFrame(form_card, fg_color="transparent")
        form.pack(fill="x", padx=14, pady=14)
        form.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(form, text="新增账户", font=theme.FONT_SUB).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 10)
        )

        ctk.CTkLabel(form, text="用户名", font=theme.FONT_SMALL).grid(
            row=1, column=0, sticky="w", padx=(0, 10), pady=4
        )
        self.new_name = tk.StringVar()
        e1 = ctk.CTkEntry(form, textvariable=self.new_name, width=220)
        theme.style_entry(e1)
        e1.grid(row=1, column=1, sticky="w", pady=4)

        ctk.CTkLabel(form, text="密码", font=theme.FONT_SMALL).grid(
            row=2, column=0, sticky="w", padx=(0, 10), pady=4
        )
        self.new_pwd = tk.StringVar()
        e2 = ctk.CTkEntry(form, textvariable=self.new_pwd, show="*", width=220)
        theme.style_entry(e2)
        e2.grid(row=2, column=1, sticky="w", pady=4)

        ctk.CTkLabel(form, text="角色", font=theme.FONT_SMALL).grid(
            row=3, column=0, sticky="w", padx=(0, 10), pady=4
        )
        self.role_var = tk.StringVar(value="user")
        ctk.CTkOptionMenu(
            form,
            values=["user", "admin"],
            variable=self.role_var,
            width=128,
            command=lambda _v: None,
            font=theme.FONT_SMALL,
        ).grid(row=3, column=1, sticky="w", pady=4)

        btn_add = ctk.CTkButton(form, text="添加用户", width=100, command=self._on_add)
        theme.style_primary_button(btn_add)
        btn_add.grid(row=4, column=1, sticky="w", pady=(12, 0))

        ctk.CTkLabel(self, text="已有账户", font=theme.FONT_SUB, anchor="w").grid(
            row=3, column=0, sticky="nw", padx=18, pady=(4, 6)
        )

        scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        scroll.grid(row=4, column=0, sticky="nsew", padx=18, pady=(0, 16))
        self._list_frame = scroll

        self._refresh_list()
        self.after(50, self._lift)

    def _lift(self) -> None:
        try:
            self.lift()
            self.focus_force()
            self.grab_set()
        except tk.TclError:
            pass

    def _refresh_list(self) -> None:
        for w in self._list_frame.winfo_children():
            w.destroy()
        for info in list_users():
            row = ctk.CTkFrame(
                self._list_frame,
                fg_color=theme.card_fg(),
                corner_radius=10,
                border_width=1,
                border_color=("gray86", "gray30"),
            )
            row.pack(fill="x", pady=5)
            uname = info["username"]
            role = info["role"]
            role_zh = "管理员" if role == "admin" else "普通用户"
            ctk.CTkLabel(row, text=uname, width=200, anchor="w", font=theme.FONT_BODY).pack(
                side="left", padx=14, pady=12
            )
            ctk.CTkLabel(
                row,
                text=role_zh,
                width=100,
                anchor="w",
                text_color=("gray40", "gray65"),
                font=theme.FONT_SMALL,
            ).pack(side="left", padx=12)
            btn_del = ctk.CTkButton(
                row,
                text="删除",
                width=72,
                command=lambda u=uname: self._on_delete(u),
            )
            theme.style_danger_button(btn_del)
            btn_del.pack(side="right", padx=14, pady=8)

    def _on_add(self) -> None:
        name = (self.new_name.get() or "").strip()
        pwd = self.new_pwd.get() or ""
        role = self.role_var.get().strip()
        ok, err = add_user(name, pwd, role=role)
        if ok:
            messagebox.showinfo("成功", f"已添加用户：{name}")
            self.new_name.set("")
            self.new_pwd.set("")
            self.role_var.set("user")
            self._refresh_list()
        else:
            messagebox.showerror("无法添加", err)

    def _on_delete(self, username: str) -> None:
        if not messagebox.askyesno("确认", f"确定删除用户「{username}」？"):
            return
        ok, err = delete_user(username)
        if ok:
            self._refresh_list()
        else:
            messagebox.showerror("无法删除", err)
