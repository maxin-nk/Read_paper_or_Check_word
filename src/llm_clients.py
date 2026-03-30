"""OpenAI 兼容 Chat Completions 流式调用（通用端点）。"""

from __future__ import annotations

from collections.abc import Callable
from threading import Event
from typing import Any

from openai import OpenAI

from .exceptions import PipelineCancelled


def _client(base_url: str, api_key: str) -> OpenAI:
    return OpenAI(api_key=api_key, base_url=base_url, timeout=600.0)


def _text_from_delta(delta: object) -> str:
    """兼容 OpenAI 及部分厂商：content 为 str / list、或单独 reasoning 字段。"""
    if delta is None:
        return ""
    parts: list[str] = []

    raw = getattr(delta, "content", None)
    if raw is not None:
        if isinstance(raw, str):
            parts.append(raw)
        elif isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict):
                    if item.get("type") == "text" and "text" in item:
                        parts.append(str(item["text"]))
                    elif "text" in item:
                        parts.append(str(item["text"]))
                elif isinstance(item, str):
                    parts.append(item)
        else:
            parts.append(str(raw))

    for attr in ("reasoning_content", "reasoning"):
        extra = getattr(delta, attr, None)
        if isinstance(extra, str) and extra.strip():
            parts.append(extra)

    return "".join(parts)


def stream_chat(
    base_url: str,
    api_key: str,
    model: str,
    system: str,
    user: str,
    *,
    on_delta: Callable[[str], None] | None = None,
    cancel_event: Event | None = None,
    temperature: float = 0.2,
    extra_body: dict[str, Any] | None = None,
) -> str:
    if not (api_key or "").strip():
        raise ValueError("未配置 API Key")
    client = _client(base_url.strip(), api_key.strip())
    kwargs: dict[str, Any] = dict(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        temperature=temperature,
        stream=True,
    )
    if extra_body:
        kwargs["extra_body"] = extra_body
    stream = client.chat.completions.create(**kwargs)
    parts: list[str] = []
    for chunk in stream:
        if cancel_event is not None and cancel_event.is_set():
            raise PipelineCancelled()
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        if delta is None:
            continue
        content = _text_from_delta(delta)
        if content:
            parts.append(content)
            if on_delta:
                on_delta(content)

    full = "".join(parts).strip()
    if not full:
        raise RuntimeError(
            "流式响应未返回任何可见文本。请检查：模型名、Base URL 是否与厂商文档一致；"
            "部分接口需关闭 stream 或增加兼容参数；也可在「额外 JSON」中查阅厂商要求。"
        )
    return full
