"""从多种文档格式提取纯文本，供多模型校对（txt / docx / wps / rtf / odt / html 等）。"""

from __future__ import annotations

import os
import re
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from html import unescape
from pathlib import Path


@dataclass
class ProofreadExtractResult:
    text: str
    paragraph_count: int  # 段落数或行数（近似）
    truncated: bool
    format_label: str  # 人类可读，如 TXT / DOCX / WPS


# 与 GUI、校验逻辑共用
PROOFREAD_FILE_EXTENSIONS: frozenset[str] = frozenset({
    ".txt",
    ".md",
    ".markdown",
    ".log",
    ".csv",
    ".json",
    ".xml",
    ".htm",
    ".html",
    ".docx",
    ".wps",
    ".doc",  # 旧版 Word / 部分 WPS 保存的 OLE，尽力 OLE 抽取
    ".rtf",
    ".odt",
})


def is_supported_proofread_path(path: str | Path) -> bool:
    return Path(path).suffix.lower() in PROOFREAD_FILE_EXTENSIONS


def _truncate(s: str, max_chars: int) -> tuple[str, bool]:
    if len(s) <= max_chars:
        return s, False
    return s[:max_chars], True


def _printable_ratio(s: str) -> float:
    if not s:
        return 0.0
    ok = sum(1 for c in s if c.isprintable() or c in "\n\r\t\u3000")
    return ok / max(len(s), 1)


def _bytes_to_text(data: bytes) -> str:
    """从二进制块中尝试解码出可读文本（用于 OLE / 混合流）。"""
    best = ""
    for enc in ("utf-16le", "utf-16be", "utf-8", "gb18030", "gbk", "latin-1"):
        try:
            s = data.decode(enc, errors="strict")
            if len(s) > len(best) and _printable_ratio(s) > 0.45:
                best = s
        except Exception:
            continue
    if not best:
        s = data.decode("utf-16le", errors="ignore")
        if _printable_ratio(s) > 0.4:
            best = s
    if not best:
        s = data.decode("latin-1", errors="ignore")
        best = s
    # 去掉控制字符
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", best)


def _extract_text_via_word_com(path: str) -> str | None:
    """Windows + 本机 Word：读取 .doc/.wps/.rtf 等正文，避免 OLE 流合并乱码。"""
    try:
        import win32com.client  # type: ignore[import-untyped]
    except ImportError:
        return None
    word = None
    doc = None
    try:
        word = win32com.client.Dispatch("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        doc = word.Documents.Open(os.path.abspath(path), ReadOnly=True)
        text = doc.Content.Text
        if isinstance(text, str) and len(text.strip()) >= 1:
            return text
        return None
    except Exception:
        return None
    finally:
        if doc is not None:
            try:
                doc.Close(False)
            except Exception:
                pass
        if word is not None:
            try:
                word.Quit()
            except Exception:
                pass


def _extract_ole_text(path: str, label: str) -> tuple[str, str]:
    """从 WPS / 旧版 Word 等 OLE 复合文档中尽力抽取文本。"""
    try:
        import olefile
    except ImportError as e:
        raise RuntimeError(
            "解析 .wps / .doc（OLE）需要安装 olefile：pip install olefile"
        ) from e

    if not olefile.isOleFile(path):
        raise RuntimeError(f"不是有效的 OLE 复合文档（{label}）。")

    ole = olefile.OleFileIO(path)
    parts: list[str] = []
    try:
        for entry in ole.listdir():
            try:
                data = ole.openstream(entry).read()
            except Exception:
                continue
            if len(data) < 24:
                continue
            text = _bytes_to_text(data)
            if len(text.strip()) < 40:
                continue
            if _printable_ratio(text) < 0.5:
                continue
            parts.append(text)
    finally:
        ole.close()

    merged = "\n\n".join(parts)
    merged = re.sub(r"\n{4,}", "\n\n\n", merged)
    if len(merged.strip()) < 80:
        raise RuntimeError(
            f"未能从 {label} 中提取足够可读正文。"
            "请用 WPS 或 Word 另存为 .docx 或 .txt 后再试。"
        )
    return merged, label


def _extract_plain_text_file(path: str) -> tuple[str, str]:
    raw = Path(path).read_bytes()
    text: str | None = None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk", "cp936"):
        try:
            text = raw.decode(enc, errors="strict")
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = raw.decode("utf-8", errors="replace")
    suffix = Path(path).suffix.lower()
    if suffix in (".htm", ".html"):
        label = "HTML"
    elif suffix in (".md", ".markdown"):
        label = "Markdown"
    else:
        label = "TXT"
    if suffix in (".htm", ".html"):
        text = re.sub(r"<script[^>]*>.*?</script>", "", text, flags=re.DOTALL | re.I)
        text = re.sub(r"<style[^>]*>.*?</style>", "", text, flags=re.DOTALL | re.I)
        text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
        text = re.sub(r"</p\s*>", "\n\n", text, flags=re.I)
        text = re.sub(r"<[^>]+>", "\n", text)
        text = unescape(text)
        text = re.sub(r"\n{3,}", "\n\n", text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    body = "\n".join(lines) if lines else text.strip()
    return body, label


def _extract_docx(path: str) -> tuple[str, str, int]:
    try:
        from docx import Document  # type: ignore[import-untyped]
    except ImportError as e:
        raise RuntimeError(
            "未安装 python-docx。请在项目目录执行：pip install python-docx"
        ) from e

    doc = Document(path)
    parts: list[str] = []
    n_para = 0
    for p in doc.paragraphs:
        n_para += 1
        t = (p.text or "").strip()
        if t:
            parts.append(t)
    for table in doc.tables:
        for row in table.rows:
            cells = [((c.text or "").strip()) for c in row.cells]
            line = " | ".join(x for x in cells if x)
            if line:
                parts.append(line)

    full = "\n\n".join(parts)
    if not full.strip():
        full = "（文档中未检测到段落或表格文字，可能为空或仅含图片/对象。）"
    return full, "DOCX", max(1, n_para)


def _extract_rtf(path: str) -> tuple[str, str]:
    try:
        from striprtf.striprtf import rtf_to_text
    except ImportError as e:
        raise RuntimeError("解析 .rtf 需要 striprtf：pip install striprtf") from e

    raw = Path(path).read_text(encoding="utf-8", errors="replace")
    text = rtf_to_text(raw)
    text = text.strip() or "（RTF 中未解析出可见文本。）"
    return text, "RTF"


def _extract_odt(path: str) -> tuple[str, str]:
    try:
        with zipfile.ZipFile(path, "r") as z:
            content = z.read("content.xml")
    except Exception as e:
        raise RuntimeError(f"无法读取 ODT（需为有效 OpenDocument 压缩包）：{e}") from e

    root = ET.fromstring(content)
    chunks = [t for t in root.itertext() if t and t.strip()]
    full = "\n".join(chunks)
    if not full.strip():
        full = "（ODT 中未检测到文本内容。）"
    return full, "ODT"


def extract_for_proofread(path: str, max_chars: int) -> ProofreadExtractResult:
    """按扩展名选择提取方式，返回截断后的正文。"""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(path)

    suf = p.suffix.lower()
    text: str
    label: str
    n_units: int

    if suf in (".txt", ".md", ".markdown", ".log", ".csv", ".json", ".xml", ".htm", ".html"):
        text, label = _extract_plain_text_file(path)
        n_units = max(1, len([ln for ln in text.splitlines() if ln.strip()]))
    elif suf == ".docx":
        text, label, n_units = _extract_docx(path)
    elif suf in (".wps", ".doc"):
        tw = _extract_text_via_word_com(path)
        if tw is not None and len(tw.strip()) >= 1:
            text, label = tw, "DOC(Word)"
        else:
            text, label = _extract_ole_text(path, "WPS/Word(OLE)")
        n_units = max(1, len([ln for ln in text.splitlines() if ln.strip()]))
    elif suf == ".rtf":
        text, label = _extract_rtf(path)
        n_units = max(1, len([ln for ln in text.splitlines() if ln.strip()]))
    elif suf == ".odt":
        text, label = _extract_odt(path)
        n_units = max(1, len([ln for ln in text.splitlines() if ln.strip()]))
    else:
        raise RuntimeError(
            f"不支持的扩展名：{suf}。支持：{', '.join(sorted(PROOFREAD_FILE_EXTENSIONS))}"
        )

    text, truncated = _truncate(text, max_chars)
    return ProofreadExtractResult(
        text=text,
        paragraph_count=n_units,
        truncated=truncated,
        format_label=label,
    )


# 兼容旧 import：DocxExtractResult / extract_docx
DocxExtractResult = ProofreadExtractResult
extract_docx = extract_for_proofread
