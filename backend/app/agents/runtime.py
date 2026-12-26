"""执行 Agent 图：提供一次性调用与逐 token / 逐步 trace 的流式调用。"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage

from app.agents.messages import message_text
from app.agents.state import AgentState, ToolTrace


@dataclass(slots=True)
class AgentRunResult:
    answer: str
    steps: int
    evidence: list[dict[str, Any]]
    traces: list[ToolTrace]
    messages: list[BaseMessage]


async def run_agent(graph: Any, state: AgentState) -> AgentRunResult:
    """运行编译后的图，返回回答、证据、步数与 trace。"""
    final_state = await graph.ainvoke(state)
    return _build_result(final_state)


async def stream_agent(graph: Any, state: AgentState) -> AsyncIterator[dict[str, Any]]:
    """通过 LangGraph 的 messages/values 双流模式产出 token、trace 与最终结果。

    事件类型：
    - {"type": "token", "text": "..."}
    - {"type": "trace", "trace": ToolTrace}
    - {"type": "result", "result": AgentRunResult}
    """
    final_state: dict[str, Any] | None = None
    emitted_traces = 0
    async for item in graph.astream(state, stream_mode=["messages", "values"]):
        if not isinstance(item, tuple) or len(item) != 2:
            continue
        mode, payload = item
        if mode == "messages":
            chunk, metadata = payload
            if (metadata or {}).get("langgraph_node") != "agent":
                continue
            if getattr(chunk, "tool_call_chunks", None):
                continue
            text = message_text(chunk)
            if text:
                yield {"type": "token", "text": text}
        elif mode == "values":
            final_state = payload
            traces = list((payload or {}).get("tool_traces", []))
            while emitted_traces < len(traces):
                yield {"type": "trace", "trace": traces[emitted_traces]}
                emitted_traces += 1
    if final_state is None:
        raise RuntimeError("Agent 图未返回最终 state")
    yield {"type": "result", "result": _build_result(final_state)}


def _build_result(final_state: dict[str, Any]) -> AgentRunResult:
    messages = list(final_state.get("messages", []))
    answer = ""
    for message in reversed(messages):
        if isinstance(message, AIMessage) and not message.tool_calls:
            answer = message_text(message)
            break
    return AgentRunResult(
        answer=answer,
        steps=int(final_state.get("steps", 0)),
        evidence=list(final_state.get("evidence", {}).values()),
        traces=list(final_state.get("tool_traces", [])),
        messages=messages,
    )
