"""术语库（参考 Paper Burner X 的术语备择思路）：本地 JSON，分析时注入提示词以统一译名。"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any


def _glossary_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    d = Path(base) / "PaperReaderApp"
    d.mkdir(parents=True, exist_ok=True)
    return d / "glossary.json"


def load_entries() -> list[dict[str, Any]]:
    path = _glossary_path()
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        term = str(item.get("term", "")).strip()
        trans = str(item.get("translation", "")).strip()
        if not term or not trans:
            continue
        out.append(
            {
                "term": term,
                "translation": trans,
                "enabled": bool(item.get("enabled", True)),
            }
        )
    return out


def save_entries(entries: list[dict[str, Any]]) -> None:
    path = _glossary_path()
    path.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")


def build_prompt_block(entries: list[dict[str, Any]], max_terms: int = 60) -> str:
    """拼入用户提示前的术语对照块（控制长度）。"""
    enabled = [e for e in entries if e.get("enabled", True) and e.get("term") and e.get("translation")]
    if not enabled:
        return ""
    lines = [
        "【术语对照（请在全文分析中保持下列译名/表述一致；未在原文出现的术语勿强行套用）】",
    ]
    for e in enabled[:max_terms]:
        lines.append(f"- {e['term']} → {e['translation']}")
    if len(enabled) > max_terms:
        lines.append(f"- …（共 {len(enabled)} 条，仅列出前 {max_terms} 条）")
    return "\n".join(lines)


def parse_import_text(text: str) -> list[dict[str, Any]]:
    """解析导入文本：每行 `术语<TAB>译文` 或 `术语|译文`，# 开头为注释。"""
    rows: list[dict[str, Any]] = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if "\t" in s:
            a, b = s.split("\t", 1)
        elif "|" in s:
            a, b = s.split("|", 1)
        else:
            m = re.match(r"^(.+?)\s+[:：]\s+(.+)$", s)
            if m:
                a, b = m.group(1), m.group(2)
            else:
                continue
        term, trans = a.strip(), b.strip()
        if term and trans:
            rows.append({"term": term, "translation": trans, "enabled": True})
    return rows
