"""LangGraph StateGraph：把 Agent 循环显式画成状态机。

agent →（有 tool_calls 且未超步数上限）→ tools → agent
agent →（无 tool_calls 或已达上限）→ END

之所以不用 create_agent 黑盒：这里需要可控的步数上限、tool_traces、
evidence 聚合，以及后续接入 SSE / trace 表。
"""

import hashlib
import json
from collections.abc import Sequence
from time import perf_counter
from typing import Any, Literal

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph

from app.agents.messages import message_text
from app.agents.prompts import FINAL_ROUND_INSTRUCTION
from app.agents.state import AgentState, ToolTrace


def build_agent_graph(
    llm: BaseChatModel,
    tools: Sequence[BaseTool],
    *,
    max_steps: int = 3,
):
    """编译一个最多执行 max_steps 轮工具调用的 Agent 图。"""
    if max_steps < 1:
        raise ValueError("max_steps 必须 >= 1")
    tool_list = list(tools)
    tool_map = {tool_obj.name: tool_obj for tool_obj in tool_list}
    llm_with_tools = llm.bind_tools(tool_list) if tool_list else None

    async def call_model(state: AgentState) -> dict[str, Any]:
        steps = int(state.get("steps", 0))
        limit = int(state.get("max_steps", max_steps))
        use_tools = llm_with_tools is not None and steps < limit
        model = llm_with_tools if use_tools else llm
        messages = list(state["messages"])
        if not use_tools and steps >= limit:
            messages = _append_final_instruction(messages)
        response = await model.ainvoke(messages)
        if not isinstance(response, AIMessage):
            response = AIMessage(content=message_text(response))
        return {"messages": [response]}

    def route_after_agent(state: AgentState) -> Literal["tools", "__end__"]:
        steps = int(state.get("steps", 0))
        limit = int(state.get("max_steps", max_steps))
        last = state["messages"][-1]
        if isinstance(last, AIMessage) and last.tool_calls and steps < limit:
            return "tools"
        return END

    async def run_tools(state: AgentState) -> dict[str, Any]:
        last = state["messages"][-1]
        tool_calls = list(getattr(last, "tool_calls", []) or [])
        step_no = int(state.get("steps", 0)) + 1
        new_messages: list[BaseMessage] = []
        traces: list[ToolTrace] = []
        evidence: dict[str, dict[str, Any]] = {}

        for index, call in enumerate(tool_calls):
            name = str(call.get("name") or "")
            raw_args = call.get("args") or {}
            args = dict(raw_args) if isinstance(raw_args, dict) else {"value": raw_args}
            call_id = str(call.get("id") or f"call_{step_no}_{index + 1}")
            tool_obj = tool_map.get(name)
            error: str | None = None
            started = perf_counter()
            try:
                if tool_obj is None:
                    raise KeyError(f"unknown tool: {name}")
                payload = await tool_obj.ainvoke(args)
                if not isinstance(payload, dict):
                    payload = {"result": payload}
            except Exception as exc:  # 工具失败交给 Agent 自己决定重试或拒答
                error = f"{type(exc).__name__}: {exc}"
                payload = {"error": error}
            elapsed_ms = int((perf_counter() - started) * 1000)
            content = json.dumps(payload, ensure_ascii=False, default=str)
            new_messages.append(ToolMessage(content=content, tool_call_id=call_id, name=name))
            traces.append(
                {
                    "step_no": step_no,
                    "tool": name,
                    "args": args,
                    "elapsed_ms": elapsed_ms,
                    "result_chars": len(content),
                    "result_digest": hashlib.sha1(content.encode("utf-8")).hexdigest()[:12],
                    "error": error,
                }
            )
            _collect_evidence(payload, evidence)

        return {
            "messages": new_messages,
            "steps": step_no,
            "tool_traces": traces,
            "evidence": evidence,
        }

    builder = StateGraph(AgentState)
    builder.add_node("agent", call_model)
    builder.add_node("tools", run_tools)
    builder.add_edge(START, "agent")
    builder.add_conditional_edges("agent", route_after_agent, {"tools": "tools", END: END})
    builder.add_edge("tools", "agent")
    return builder.compile()


def _append_final_instruction(messages: list[BaseMessage]) -> list[BaseMessage]:
    """把“最后一轮必须收口”的指令并入首条 system message，兼容性最好。"""
    if messages and isinstance(messages[0], SystemMessage):
        base = message_text(messages[0])
        patched = list(messages)
        patched[0] = SystemMessage(content=f"{base}\n\n{FINAL_ROUND_INSTRUCTION}")
        return patched
    return [SystemMessage(content=FINAL_ROUND_INSTRUCTION), *messages]


def _collect_evidence(payload: dict[str, Any], bucket: dict[str, dict[str, Any]]) -> None:
    results = payload.get("results")
    if isinstance(results, list):
        for item in results:
            if isinstance(item, dict) and "chunk_id" in item:
                key = str(item["chunk_id"])
                bucket[key] = {**bucket.get(key, {}), **item}
    chunk = payload.get("chunk")
    if isinstance(chunk, dict) and "chunk_id" in chunk:
        key = str(chunk["chunk_id"])
        merged = {**bucket.get(key, {}), **chunk}
        merged.pop("snippet", None)
        bucket[key] = merged