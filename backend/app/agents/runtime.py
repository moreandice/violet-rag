"""执行 Agent 图并把 LangGraph 的最终 state 整理成业务层好用的结果。"""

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