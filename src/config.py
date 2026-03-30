"""应用配置：可扩展模型端点、并行与总结角色。"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any


def _config_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    d = Path(base) / "PaperReaderApp"
    d.mkdir(parents=True, exist_ok=True)
    return d / "config.json"


def _default_models_v2() -> list[dict[str, Any]]:
    return [
        {
            "id": "qwen",
            "display_name": "Qwen",
            "api_key": "",
            "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "model_name": "qwen-plus",
            "extra_body_json": "",
        },
        {
            "id": "hunyuan",
            "display_name": "Hunyuan",
            "api_key": "",
            "base_url": "https://api.hunyuan.cloud.tencent.com/v1/",
            "model_name": "hunyuan-turbos-latest",
            "extra_body_json": '{"enable_enhancement": true}',
        },
        {
            "id": "deepseek",
            "display_name": "DeepSeek",
            "api_key": "",
            "base_url": "https://api.deepseek.com/v1",
            "model_name": "deepseek-chat",
            "extra_body_json": "",
        },
    ]


@dataclass
class ModelEndpoint:
    id: str
    display_name: str
    api_key: str
    base_url: str
    model_name: str
    extra_body_json: str = ""

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ModelEndpoint":
        return cls(
            id=str(d.get("id", "")),
            display_name=str(d.get("display_name", "未命名")),
            api_key=str(d.get("api_key", "")),
            base_url=str(d.get("base_url", "")),
            model_name=str(d.get("model_name", "")),
            extra_body_json=str(d.get("extra_body_json", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_extra_body_json(s: str) -> dict[str, Any] | None:
    s = (s or "").strip()
    if not s:
        return None
    try:
        out = json.loads(s)
        return out if isinstance(out, dict) else None
    except json.JSONDecodeError:
        return None


@dataclass
class AppConfig:
    config_version: int = 2
    models: list[dict[str, Any]] = field(default_factory=_default_models_v2)
    parallel_model_ids: list[str] = field(default_factory=lambda: ["qwen", "hunyuan"])
    summary_model_id: str = "deepseek"
    max_paper_chars: int = 80000
    max_extra_chars: int = 12000
    # 并行分析侧重：default | methods | experiments | matrix（见 prompts.ANALYSIS_FOCUS_PRESETS）
    analysis_focus: str = "default"

    def model_by_id(self, mid: str) -> ModelEndpoint | None:
        for m in self.models:
            if isinstance(m, dict) and str(m.get("id")) == mid:
                return ModelEndpoint.from_dict(m)
        return None

    def parallel_models(self) -> list[ModelEndpoint]:
        out: list[ModelEndpoint] = []
        for mid in self.parallel_model_ids:
            m = self.model_by_id(mid)
            if m and (m.api_key or "").strip():
                out.append(m)
        return out

    def summary_model(self) -> ModelEndpoint | None:
        return self.model_by_id(self.summary_model_id)

    def save(self) -> None:
        path = _config_path()
        data = asdict(self)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls) -> "AppConfig":
        path = _config_path()
        base = cls()
        if not path.is_file():
            return base
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return cls()

        if int(raw.get("config_version", 0) or 0) < 2 or "models" not in raw:
            raw = _migrate_legacy_to_v2(raw)

        known = {f.name for f in fields(cls)}
        for k, v in raw.items():
            if k in known:
                setattr(base, k, v)
        return base


def _migrate_legacy_to_v2(raw: dict[str, Any]) -> dict[str, Any]:
    """从旧版 qwen/hunyuan/deepseek 字段迁移为 v2。"""
    models = _default_models_v2()
    for m in models:
        mid = m["id"]
        if mid == "qwen":
            m["api_key"] = str(raw.get("qwen_api_key", "") or "")
            m["base_url"] = str(raw.get("qwen_base_url", m["base_url"]) or "")
            m["model_name"] = str(raw.get("qwen_model", m["model_name"]) or "")
        elif mid == "hunyuan":
            m["api_key"] = str(raw.get("hunyuan_api_key", "") or "")
            m["base_url"] = str(raw.get("hunyuan_base_url", m["base_url"]) or "")
            m["model_name"] = str(raw.get("hunyuan_model", m["model_name"]) or "")
            if raw.get("hunyuan_enable_enhancement"):
                m["extra_body_json"] = '{"enable_enhancement": true}'
        elif mid == "deepseek":
            m["api_key"] = str(raw.get("deepseek_api_key", "") or "")
            m["base_url"] = str(raw.get("deepseek_base_url", m["base_url"]) or "")
            m["model_name"] = str(raw.get("deepseek_model", m["model_name"]) or "")

    parallel = ["qwen", "hunyuan"]
    summary = "deepseek"
    return {
        "config_version": 2,
        "models": models,
        "parallel_model_ids": parallel,
        "summary_model_id": summary,
        "max_paper_chars": int(raw.get("max_paper_chars", 80000)),
        "max_extra_chars": int(raw.get("max_extra_chars", 12000)),
    }


def new_model_id() -> str:
    return f"m-{uuid.uuid4().hex[:10]}"

