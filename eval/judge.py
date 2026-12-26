"""LLM Judge：用独立的裁判提示词判断回答是否正确。

没有配置 CHAT_API_KEY / CHAT_MODEL 时抛出 JudgeUnavailable，
调用方必须把正确率标成「未评测」，禁止伪造指标。
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any

JUDGE_SYSTEM_PROMPT = """你是一名严格的 RAG 答案评审员。
你会看到：问题、参考答案（来自文档）、模型回答。
请判断模型回答是否与参考答案在事实上一致，忽略措辞差异与引用标记 [chunk:数字]。
判分标准：
- correct：核心事实与参考答案一致，没有与参考答案矛盾的陈述；
- partial：答对一部分，但遗漏关键信息或包含不影响主结论的模糊表述；
- incorrect：核心事实错误、答非所问，或参考答案中的关键结论缺失。
只输出一个 JSON 对象，格式：
{"verdict": "correct" | "partial" | "incorrect", "reason": "不超过 50 字的中文理由"}
不要输出任何其他文字。"""

_VERDICTS = {"correct", "partial", "incorrect"}


class JudgeUnavailable(RuntimeError):
    """缺少裁判模型配置。"""


@dataclass(slots=True)
class JudgeVerdict:
    verdict: str
    reason: str


def build_judge_model() -> Any:
    """从环境变量构建独立的裁判模型（ChatOpenAI，OpenAI 兼容）。"""
    api_key = os.getenv("CHAT_API_KEY", "").strip()
    model_name = os.getenv("CHAT_MODEL", "").strip()
    base_url = os.getenv("CHAT_BASE_URL", "").strip()
    if not api_key or not model_name:
        raise JudgeUnavailable("缺少 CHAT_API_KEY / CHAT_MODEL，无法运行 LLM Judge")

    from langchain_openai import ChatOpenAI

    kwargs: dict[str, Any] = {
        "model": model_name,
        "api_key": api_key,
        "temperature": 0,
        "timeout": 60,
        "max_retries": 1,
    }
    if base_url:
        kwargs["base_url"] = base_url
    return ChatOpenAI(**kwargs)


def parse_verdict(text: str) -> JudgeVerdict:
    """从模型输出里解析 JSON 判定；格式异常时按 incorrect 处理并记录原因。"""
    raw = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", raw, re.DOTALL)
    if fence:
        raw = fence.group(1).strip()
    start, end = raw.find("{"), raw.rfind("}")
    if start >= 0 and end > start:
        raw = raw[start : end + 1]
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return JudgeVerdict(verdict="incorrect", reason="裁判输出不是合法 JSON")
    verdict = str(data.get("verdict") or "").strip().lower()
    if verdict not in _VERDICTS:
        verdict = "incorrect"
    reason = str(data.get("reason") or "").strip()[:120]
    return JudgeVerdict(verdict=verdict, reason=reason)


def judge_answer(model: Any, question: str, reference: str, answer: str) -> JudgeVerdict:
    """调用裁判模型判断单个回答。"""
    from langchain_core.messages import HumanMessage, SystemMessage

    cleaned = re.sub(r"\[chunk:\d+\]", "", answer or "").strip()
    human = (
        f"问题：{question}\n"
        f"参考答案：{reference}\n"
        f"模型回答：{cleaned or '（空回答）'}\n"
        "请给出 JSON 判定。"
    )
    response = model.invoke([SystemMessage(content=JUDGE_SYSTEM_PROMPT), HumanMessage(content=human)])
    content = response.content
    if isinstance(content, list):
        content = "".join(
            str(part.get("text", "")) if isinstance(part, dict) else str(part) for part in content
        )
    return parse_verdict(str(content))
