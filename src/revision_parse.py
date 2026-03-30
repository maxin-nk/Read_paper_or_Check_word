"""从汇总模型输出中解析「修订清单」JSON（供批注式 UI）。"""

from __future__ import annotations

import json
import re
from typing import Any


def parse_revisions_from_summary(text: str) -> list[dict[str, str]]:
    """
    期望格式（由提示词约束）：
    ---REVISIONS_JSON---
    [{"original":"...","replacement":"..."}] 
    ---END---
    也兼容 ```json ... ``` 中的数组。
    """
    text = text or ""
    items: list[dict[str, str]] = []

    m = re.search(r"---REVISIONS_JSON---\s*([\s\S]*?)\s*---END---", text)
    if m:
        raw = m.group(1).strip()
        items = _parse_json_array(raw)
        if items:
            return items

    m2 = re.search(r"```json\s*([\s\S]*?)\s*```", text)
    if m2:
        raw2 = m2.group(1).strip()
        items = _parse_json_array(raw2)
        if items:
            return items

    # 宽松：文中任意 [...] 数组（含 original/replacement 键）
    for m3 in re.finditer(r"\[\s*\{[\s\S]*?\}\s*\]", text):
        items = _parse_json_array(m3.group(0))
        if items:
            return items

    return []


def strip_revisions_json_block(text: str) -> str:
    """从汇总正文中去掉机器用 JSON 块，供「汇总说明」页阅读。"""
    if not text:
        return ""
    t = re.sub(r"\s*---REVISIONS_JSON---\s*[\s\S]*?\s*---END---\s*", "\n\n", text, count=1)
    # 若模型用 ```json 块重复输出数组，去掉第一段
    t = re.sub(r"\s*```json\s*[\s\S]*?\s*```\s*", "\n\n", t, count=1)
    return t.strip()


def _parse_json_array(raw: str) -> list[dict[str, str]]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    out: list[dict[str, str]] = []
    for x in data:
        if not isinstance(x, dict):
            continue
        o = str(x.get("original", "")).strip()
        r = str(x.get("replacement", "")).strip()
        if not o:
            continue
        out.append({"original": o, "replacement": r})
    return out


def apply_accepted_revisions(source: str, revisions: list[dict[str, object]]) -> str:
    """
    revisions: 每项含 original, replacement, state in ('accepted','rejected','pending')
    按列表顺序对原文做「每处 original 仅替换第一次出现」。
    """
    s = source
    for rev in revisions:
        if rev.get("state") != "accepted":
            continue
        orig = str(rev.get("original", ""))
        rep = str(rev.get("replacement", ""))
        if not orig:
            continue
        if orig in s:
            s = s.replace(orig, rep, 1)
    return s
