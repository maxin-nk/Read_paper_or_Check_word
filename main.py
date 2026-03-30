"""论文阅读助手 — Windows 11 单机版入口。"""

from __future__ import annotations

from dotenv import load_dotenv

load_dotenv()

from src.gui_app import run_app

if __name__ == "__main__":
    run_app()
