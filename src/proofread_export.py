"""按原文件格式导出已采纳修订（顺序与「每处 original 仅替换首次出现」一致）。"""

from __future__ import annotations

import os
import zipfile
from pathlib import Path
from typing import Any


def _accepted_chain(rows: list[dict[str, Any]]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for r in rows:
        if r.get("state") != "accepted":
            continue
        o = str(r.get("original", ""))
        rep = str(r.get("replacement", ""))
        if not o:
            continue
        out.append((o, rep))
    return out


def _apply_chain_to_text(text: str, chain: list[tuple[str, str]]) -> str:
    s = text
    for o, rep in chain:
        if o in s:
            s = s.replace(o, rep, 1)
    return s


def _read_plain_with_encodings(path: Path) -> tuple[str, str]:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk", "cp936"):
        try:
            return raw.decode(enc, errors="strict"), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8"


def _write_plain_same_encoding(text: str, enc: str, dest: Path) -> None:
    dest.write_bytes(text.encode(enc, errors="replace"))


def export_docx_revisions(source: Path, dest: Path, chain: list[tuple[str, str]]) -> None:
    from docx import Document  # type: ignore[import-untyped]

    doc = Document(str(source))

    def try_replace_once(o: str, rep: str) -> bool:
        for p in doc.paragraphs:
            t = p.text or ""
            if o in t:
                p.text = t.replace(o, rep, 1)
                return True
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    for p in cell.paragraphs:
                        t = p.text or ""
                        if o in t:
                            p.text = t.replace(o, rep, 1)
                            return True
        try:
            for section in doc.sections:
                for hf in (section.header, section.footer):
                    for p in hf.paragraphs:
                        t = p.text or ""
                        if o in t:
                            p.text = t.replace(o, rep, 1)
                            return True
        except Exception:
            pass
        return False

    for o, rep in chain:
        if o:
            try_replace_once(o, rep)

    doc.save(str(dest))


def export_via_word_com(source: Path, dest: Path, chain: list[tuple[str, str]]) -> None:
    """本机 Microsoft Word：Range.Find 每次替换一处，保留 .doc/.wps/.rtf 等版式。"""
    try:
        import win32com.client  # type: ignore[import-untyped]
    except ImportError as e:
        raise RuntimeError(
            "导出需要安装 pywin32，且本机已安装 Microsoft Word。\n请执行：pip install pywin32"
        ) from e

    abs_src = os.path.abspath(str(source))
    abs_dest = os.path.abspath(str(dest))
    word = win32com.client.Dispatch("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    doc = None
    try:
        doc = word.Documents.Open(abs_src, ReadOnly=False)
        wd_replace_one = 1  # wdReplaceOne
        for o, rep in chain:
            if not o:
                continue
            rng = doc.Content
            f = rng.Find
            f.ClearFormatting()
            f.Replacement.ClearFormatting()
            f.Text = o
            f.Replacement.Text = rep
            f.Forward = True
            f.Wrap = 1  # wdFindContinue
            f.Format = False
            f.MatchCase = False
            f.MatchWholeWord = False
            f.Execute(Replace=wd_replace_one)
        if abs_dest.lower() != abs_src.lower():
            doc.SaveAs2(abs_dest)
        else:
            doc.Save()
    finally:
        if doc is not None:
            try:
                doc.Close(False)
            except Exception:
                pass
        try:
            word.Quit()
        except Exception:
            pass


def _export_odt_revisions(source: Path, dest: Path, chain: list[tuple[str, str]]) -> None:
    """ODT：替换 content.xml 中的文本（若原文被 XML 拆行则可能不完整）。"""
    with zipfile.ZipFile(source, "r") as zin:
        names = zin.namelist()
        xml = zin.read("content.xml").decode("utf-8", errors="replace")
    text = _apply_chain_to_text(xml, chain)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "out.odt"
        with zipfile.ZipFile(source, "r") as zin:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    buf = zin.read(item.filename)
                    if item.filename == "content.xml":
                        buf = text.encode("utf-8")
                    zout.writestr(item, buf)
        shutil.copy2(tmp, dest)


def export_revised_document(
    source: Path,
    dest: Path,
    rows: list[dict[str, Any]],
) -> None:
    chain = _accepted_chain(rows)
    if not chain:
        raise ValueError("没有已采纳的修订。")

    suf = source.suffix.lower()
    dest.parent.mkdir(parents=True, exist_ok=True)

    if suf == ".docx":
        export_docx_revisions(source, dest, chain)
        return

    if suf in (".txt", ".md", ".markdown", ".log", ".csv", ".json", ".xml", ".htm", ".html"):
        text, enc = _read_plain_with_encodings(source)
        new_text = _apply_chain_to_text(text, chain)
        _write_plain_same_encoding(new_text, enc, dest)
        return

    if suf in (".doc", ".wps", ".rtf"):
        export_via_word_com(source, dest, chain)
        return

    if suf == ".odt":
        _export_odt_revisions(source, dest, chain)
        return

    raise RuntimeError(
        f"暂不支持导出扩展名：{suf}。请另存为 .docx 或 .txt 后重试。"
    )
