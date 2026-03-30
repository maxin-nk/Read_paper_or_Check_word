"""兼容旧路径：请优先使用 proofread_extract。"""

from .proofread_extract import DocxExtractResult, ProofreadExtractResult, extract_docx, extract_for_proofread

__all__ = [
    "DocxExtractResult",
    "ProofreadExtractResult",
    "extract_docx",
    "extract_for_proofread",
]
