"""编排：PDF → 多模型并行流式分析 → 选定模型流式总结。"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable

from .config import AppConfig, ModelEndpoint, parse_extra_body_json
from .exceptions import PipelineCancelled
from .llm_clients import stream_chat
from .glossary_store import build_prompt_block, load_entries
from .proofread_extract import ProofreadExtractResult, extract_for_proofread
from .pdf_extract import ExtractResult, build_model_input, extract_pdf
from .prompts import (
    ANALYSIS_SYSTEM,
    MERGE_SYSTEM,
    PROOFREAD_MERGE_SYSTEM,
    PROOFREAD_SYSTEM,
    build_merge_user_prompt,
    build_proofread_merge_user_prompt,
    format_analysis_user_prompt,
    format_proofread_user_prompt,
)


def _format_model_exception(exc: BaseException) -> str:
    """将 OpenAI 兼容客户端异常转为可读说明（常见 401/429/403）。"""
    name = type(exc).__name__
    raw = str(exc)
    low = raw.lower()
    # 腾讯混元等：Incorrect API key / invalid_api_key
    if (
        "401" in raw
        or "authentication" in name.lower()
        or "invalid_api_key" in low
        or "incorrect api key" in low
        or "api key" in low and "invalid" in low
    ):
        return (
            "API Key 无效或未通过鉴权（HTTP 401）。请在「API 设置」中核对该模型的 **API Key** 与 **Base URL** 是否与厂商文档一致；"
            "注意不要多空格、勿混入引号。\n"
            "若使用 **腾讯混元** OpenAI 兼容接口，请到控制台获取密钥："
            "https://console.cloud.tencent.com/hunyuan/start\n"
            f"【原始错误】{name}: {raw}"
        )
    if "429" in raw or "rate" in name.lower() or "too many requests" in low:
        return f"请求过于频繁或配额不足（429）。\n【原始错误】{name}: {raw}"
    if "403" in raw or "forbidden" in low:
        return f"访问被拒绝（403），请检查账号权限或接口开通状态。\n【原始错误】{name}: {raw}"
    return f"{name}: {raw}"


@dataclass
class PipelineResult:
    extract: ExtractResult
    paper_for_models: str
    parallel_outputs: dict[str, str]  # model_id -> 全文
    parallel_order: list[str]  # 与界面顺序一致
    summary_text: str


@dataclass
class ProofreadResult:
    extract: ProofreadExtractResult
    doc_text: str
    parallel_outputs: dict[str, str]
    parallel_order: list[str]
    summary_text: str


def _merge_paper_excerpt(paper: str, limit: int) -> str:
    if len(paper) <= limit:
        return paper
    head = paper[: limit // 2]
    tail = paper[-limit // 2 :]
    return (
        head
        + f"\n\n...【中间省略 {len(paper) - limit} 字符，已保留首尾便于总结模型对照上下文】...\n\n"
        + tail
    )


def run_pipeline(
    cfg: AppConfig,
    pdf_path: str,
    progress: Callable[[str], None] | None = None,
    *,
    cancel_event: threading.Event | None = None,
    on_parallel_chunk: Callable[[str, str], None] | None = None,
    on_summary_chunk: Callable[[str], None] | None = None,
) -> PipelineResult:
    """on_parallel_chunk(model_id, chunk)；on_summary_chunk(chunk)。"""

    def p(msg: str) -> None:
        if progress:
            progress(msg)

    def _check_cancel() -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise PipelineCancelled()

    p("正在解析 PDF（含表格文本）…")
    er = extract_pdf(pdf_path, cfg.max_paper_chars, cfg.max_extra_chars)
    paper = build_model_input(er)
    glossary_block = build_prompt_block(load_entries())
    user_analysis = format_analysis_user_prompt(
        paper,
        focus_key=getattr(cfg, "analysis_focus", "default") or "default",
        glossary_block=glossary_block,
    )

    _check_cancel()

    parallel = cfg.parallel_models()
    if not parallel:
        raise RuntimeError("请至少配置一个「并行分析」模型，并填写有效的 API Key。")

    summary_ep = cfg.summary_model()
    if not summary_ep:
        raise RuntimeError("未找到「总结」模型，请在 API 设置中指定。")
    if not (summary_ep.api_key or "").strip():
        raise RuntimeError("总结模型未配置 API Key。")

    names = "、".join(m.display_name for m in parallel)
    p(f"正在同步启动并行分析：{names} …")

    sync: dict[str, object] = {}
    lock = threading.Lock()

    def make_worker(ep: ModelEndpoint):
        def worker() -> None:
            try:
                extra = parse_extra_body_json(ep.extra_body_json)

                def on_delta(c: str) -> None:
                    if on_parallel_chunk:
                        on_parallel_chunk(ep.id, c)

                out = stream_chat(
                    ep.base_url,
                    ep.api_key,
                    ep.model_name,
                    ANALYSIS_SYSTEM,
                    user_analysis,
                    on_delta=on_delta,
                    cancel_event=cancel_event,
                    temperature=0.2,
                    extra_body=extra,
                )
                with lock:
                    sync[ep.id] = out
            except PipelineCancelled:
                with lock:
                    sync[f"{ep.id}__cancel"] = True
            except Exception as e:
                with lock:
                    sync[f"{ep.id}__err"] = e

        return worker

    threads: list[threading.Thread] = []
    for ep in parallel:
        t = threading.Thread(target=make_worker(ep), name=f"paperreader-{ep.id}", daemon=True)
        threads.append(t)
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    _check_cancel()

    if any(sync.get(f"{ep.id}__cancel") for ep in parallel):
        raise PipelineCancelled()

    parallel_outputs: dict[str, str] = {}
    order_ids: list[str] = []
    errors: list[str] = []

    for ep in parallel:
        oid = ep.id
        order_ids.append(oid)
        if f"{oid}__err" in sync:
            e = sync[f"{oid}__err"]
            assert isinstance(e, BaseException)
            friendly = _format_model_exception(e)
            errors.append(f"{ep.display_name}：{friendly}")
            err_msg = f"\n\n【{ep.display_name} 调用失败】\n{friendly}\n"
            if on_parallel_chunk:
                on_parallel_chunk(oid, err_msg)
            parallel_outputs[oid] = ""
        else:
            parallel_outputs[oid] = str(sync.get(oid, "") or "")

    if not any(parallel_outputs.values()):
        raise RuntimeError("并行分析均未返回有效结果：" + "；".join(errors))

    if errors:
        p("警告：" + "；".join(errors))

    _check_cancel()

    analyses_list: list[tuple[str, str]] = []
    for ep in parallel:
        txt = parallel_outputs.get(ep.id, "") or "（该路无输出或失败）"
        analyses_list.append((ep.display_name, txt))

    merge_limit = min(32000, max(8000, cfg.max_paper_chars // 2))
    excerpt = _merge_paper_excerpt(paper, merge_limit)
    merge_user = build_merge_user_prompt(excerpt, analyses_list)

    p(f"「{summary_ep.display_name}」流式总结中…")
    extra_summary = parse_extra_body_json(summary_ep.extra_body_json)
    summary_text = stream_chat(
        summary_ep.base_url,
        summary_ep.api_key,
        summary_ep.model_name,
        MERGE_SYSTEM,
        merge_user,
        on_delta=on_summary_chunk,
        cancel_event=cancel_event,
        temperature=0.15,
        extra_body=extra_summary,
    )

    return PipelineResult(
        extract=er,
        paper_for_models=paper,
        parallel_outputs=parallel_outputs,
        parallel_order=order_ids,
        summary_text=summary_text,
    )


def run_proofread_pipeline(
    cfg: AppConfig,
    docx_path: str,
    progress: Callable[[str], None] | None = None,
    *,
    cancel_event: threading.Event | None = None,
    on_parallel_chunk: Callable[[str, str], None] | None = None,
    on_summary_chunk: Callable[[str], None] | None = None,
) -> ProofreadResult:
    """Word 文本：多模型并行校对 → 单模型汇总需修改要点。"""

    def p(msg: str) -> None:
        if progress:
            progress(msg)

    def _check_cancel() -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise PipelineCancelled()

    p("正在读取文档…")
    er = extract_for_proofread(docx_path, cfg.max_paper_chars)
    doc_text = er.text
    glossary_block = build_prompt_block(load_entries())
    user_proof = format_proofread_user_prompt(
        doc_text,
        focus_key=getattr(cfg, "analysis_focus", "default") or "default",
        glossary_block=glossary_block,
    )

    _check_cancel()

    parallel = cfg.parallel_models()
    if not parallel:
        raise RuntimeError("请至少配置一个「并行分析」模型，并填写有效的 API Key。")

    summary_ep = cfg.summary_model()
    if not summary_ep:
        raise RuntimeError("未找到「总结」模型，请在 API 设置中指定。")
    if not (summary_ep.api_key or "").strip():
        raise RuntimeError("总结模型未配置 API Key。")

    names = "、".join(m.display_name for m in parallel)
    p(f"正在同步启动并行校对：{names} …")

    sync: dict[str, object] = {}
    lock = threading.Lock()

    def make_worker(ep: ModelEndpoint):
        def worker() -> None:
            try:
                extra = parse_extra_body_json(ep.extra_body_json)

                def on_delta(c: str) -> None:
                    if on_parallel_chunk:
                        on_parallel_chunk(ep.id, c)

                out = stream_chat(
                    ep.base_url,
                    ep.api_key,
                    ep.model_name,
                    PROOFREAD_SYSTEM,
                    user_proof,
                    on_delta=on_delta,
                    cancel_event=cancel_event,
                    temperature=0.2,
                    extra_body=extra,
                )
                with lock:
                    sync[ep.id] = out
            except PipelineCancelled:
                with lock:
                    sync[f"{ep.id}__cancel"] = True
            except Exception as e:
                with lock:
                    sync[f"{ep.id}__err"] = e

        return worker

    threads: list[threading.Thread] = []
    for ep in parallel:
        t = threading.Thread(target=make_worker(ep), name=f"paperreader-proof-{ep.id}", daemon=True)
        threads.append(t)
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    _check_cancel()

    if any(sync.get(f"{ep.id}__cancel") for ep in parallel):
        raise PipelineCancelled()

    parallel_outputs: dict[str, str] = {}
    order_ids: list[str] = []
    errors: list[str] = []

    for ep in parallel:
        oid = ep.id
        order_ids.append(oid)
        if f"{oid}__err" in sync:
            e = sync[f"{oid}__err"]
            assert isinstance(e, BaseException)
            friendly = _format_model_exception(e)
            errors.append(f"{ep.display_name}：{friendly}")
            err_msg = f"\n\n【{ep.display_name} 调用失败】\n{friendly}\n"
            if on_parallel_chunk:
                on_parallel_chunk(oid, err_msg)
            parallel_outputs[oid] = ""
        else:
            parallel_outputs[oid] = str(sync.get(oid, "") or "")

    if not any(parallel_outputs.values()):
        raise RuntimeError("并行校对均未返回有效结果：" + "；".join(errors))

    if errors:
        p("警告：" + "；".join(errors))

    _check_cancel()

    proof_list: list[tuple[str, str]] = []
    for ep in parallel:
        txt = parallel_outputs.get(ep.id, "") or "（该路无输出或失败）"
        proof_list.append((ep.display_name, txt))

    merge_limit = min(32000, max(8000, cfg.max_paper_chars // 2))
    excerpt = _merge_paper_excerpt(doc_text, merge_limit)
    merge_user = build_proofread_merge_user_prompt(excerpt, proof_list)

    p(f"「{summary_ep.display_name}」汇总校对意见中…")
    extra_summary = parse_extra_body_json(summary_ep.extra_body_json)
    summary_text = stream_chat(
        summary_ep.base_url,
        summary_ep.api_key,
        summary_ep.model_name,
        PROOFREAD_MERGE_SYSTEM,
        merge_user,
        on_delta=on_summary_chunk,
        cancel_event=cancel_event,
        temperature=0.15,
        extra_body=extra_summary,
    )

    return ProofreadResult(
        extract=er,
        doc_text=doc_text,
        parallel_outputs=parallel_outputs,
        parallel_order=order_ids,
        summary_text=summary_text,
    )
