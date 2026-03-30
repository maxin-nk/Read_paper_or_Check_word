"""PDF 文本与表格补充提取（支持中英文、图文混排 PDF）。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pdfplumber
import pymupdf  # 包名 pymupdf；勿使用 import fitz，易与 PyPI 上无关的 fitz 包冲突


@dataclass
class ExtractResult:
    full_text: str
    table_snippets: str
    page_count: int
    truncated: bool
    note: str


def extract_pdf(path: str | Path, max_chars: int, max_extra_chars: int) -> ExtractResult:
    """提取全文 + 表格文本补充（pdfplumber），超长则截断并标注。"""
    path = Path(path)
    parts: list[str] = []
    with pymupdf.open(path) as doc:
        page_count = doc.page_count
        for page in doc:
            parts.append(page.get_text("text"))
    full = "\n\n".join(parts)
    truncated = False
    note_parts: list[str] = []
    if len(full) > max_chars:
        full = full[:max_chars]
        truncated = True
        note_parts.append(f"正文已截断至前 {max_chars} 字符。")

    table_blob = _extract_tables_pdfplumber(path, max_extra_chars)
    note = " ".join(note_parts) if note_parts else ""
    return ExtractResult(
        full_text=full,
        table_snippets=table_blob,
        page_count=page_count,
        truncated=truncated,
        note=note,
    )


def _extract_tables_pdfplumber(path: Path, max_chars: int) -> str:
    chunks: list[str] = []
    total = 0
    try:
        with pdfplumber.open(path) as pdf:
            for pi, page in enumerate(pdf.pages):
                tables = page.extract_tables() or []
                for ti, table in enumerate(tables):
                    if not table:
                        continue
                    lines = []
                    for row in table:
                        cells = [(_cell_str(c) if c is not None else "") for c in row]
                        lines.append(" | ".join(cells))
                    block = f"[第{pi + 1}页 表{ti + 1}]\n" + "\n".join(lines)
                    if total + len(block) > max_chars:
                        break
                    chunks.append(block)
                    total += len(block)
                if total >= max_chars:
                    break
    except Exception:
        return ""
    return "\n\n".join(chunks)


def _cell_str(x: object) -> str:
    s = str(x).replace("\n", " ").strip()
    return s


def build_model_input(er: ExtractResult) -> str:
    """拼成送入模型的单段文本：正文 + 表格 OCR 文本。"""
    body = er.full_text.strip()
    if er.table_snippets.strip():
        body += "\n\n--- 从 PDF 抽取的表格文本（可能不完整）---\n" + er.table_snippets.strip()
    if er.note:
        body = f"【说明】{er.note}\n\n" + body
    return body
