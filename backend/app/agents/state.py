"""LangGraph 的状态定义与 reducer。"""

import operator
from collections.abc import Sequence
from typing import Annotated, Any, TypedDict

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langgraph.graph.message import add_messages


class ToolTrace(TypedDict):
    step_no: int
    tool: str
    args: dict[str, Any]
    elapsed_ms: int
    result_chars: int
    result_digest: str
    error: str | None


def merge_evidence(
    left: dict[str, dict[str, Any]] | None,
    right: dict[str, dict[str, Any]] | None,
) -> dict[str, dict[str, Any]]:
    """同一 chunk 被多次检索时，用新结果合并旧结果（read_chunk 可补全 text）。"""
    merged = dict(left or {})
    for key, value in (right or {}).items():
        merged[key] = {**merged.get(key, {}), **value}
    return merged


class AgentState(TypedDict, total=False):
    messages: Annotated[list[BaseMessage], add_messages]
    steps: int
    max_steps: int
    evidence: Annotated[dict[str, dict[str, Any]], merge_evidence]
    tool_traces: Annotated[list[ToolTrace], operator.add]


def build_initial_state(
    question: str,
    *,
    system_prompt: str,
    history: Sequence[BaseMessage] | None = None,
    max_steps: int = 3,
) -> AgentState:
    """构造一次问答的初始状态。

    history 只放纯文本的 user/assistant 历史消息；不要把上一轮的
    AIMessage.tool_calls / ToolMessage 塞进来，避免污染当前轮的工具配对。
    """
    if max_steps < 1:
        raise ValueError("max_steps 必须 >= 1")
    messages: list[BaseMessage] = [SystemMessage(content=system_prompt)]
    if history:
        messages.extend(history)
    messages.append(HumanMessage(content=question))
    return {
        "messages": messages,
        "steps": 0,
        "max_steps": max_steps,
        "evidence": {},
        "tool_traces": [],
    }