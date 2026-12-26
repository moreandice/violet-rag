"""Agent 图的离线测试：不连数据库、不调真实 LLM。"""

import asyncio
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from app.agents import (
    AGENT_SYSTEM_PROMPT,
    RetrievedChunk,
    build_agent_graph,
    build_initial_state,
    build_kb_tools,
    run_agent,
    stream_agent,
)


class ScriptedChatModel(BaseChatModel):
    """按脚本依次返回 AIMessage；bind_tools 只记录工具名。"""

    responses: list[AIMessage]
    calls: list[list[BaseMessage]] = Field(default_factory=list)
    bound_tool_names: list[str] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: list[Any], **kwargs: Any) -> "ScriptedChatModel":
        self.bound_tool_names = [tool.name for tool in tools]
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls.append(list(messages))
        if not self.responses:
            raise AssertionError("脚本化的假模型已经没有下一条回复")
        message = self.responses.pop(0)
        return ChatResult(generations=[ChatGeneration(message=message)])


class FakeRetriever:
    def __init__(self, chunks: list[RetrievedChunk]) -> None:
        self._chunks = {chunk.chunk_id: chunk for chunk in chunks}
        self.search_calls: list[tuple[str, int]] = []

    async def search(self, query: str, top_k: int) -> list[RetrievedChunk]:
        self.search_calls.append((query, top_k))
        return list(self._chunks.values())[:top_k]

    async def get_chunk(self, chunk_id: int) -> RetrievedChunk | None:
        return self._chunks.get(chunk_id)


def _tool_call(name: str, args: dict[str, Any], call_id: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}],
    )


def test_search_then_answer_collects_evidence_and_trace() -> None:
    chunk = RetrievedChunk(
        chunk_id=7,
        document_id=1,
        filename="员工手册.md",
        seq=2,
        page_no=3,
        text="正式员工每年享有 5 天带薪年假。",
        score=0.91,
    )
    retriever = FakeRetriever([chunk])
    model = ScriptedChatModel(
        responses=[
            _tool_call("search_kb", {"query": "年假", "top_k": 3}, "call_1"),
            AIMessage(content="正式员工每年有 5 天带薪年假。[chunk:7]"),
        ]
    )
    graph = build_agent_graph(model, build_kb_tools(retriever), max_steps=3)
    state = build_initial_state("年假有几天？", system_prompt=AGENT_SYSTEM_PROMPT)

    result = asyncio.run(run_agent(graph, state))

    assert result.answer == "正式员工每年有 5 天带薪年假。[chunk:7]"
    assert result.steps == 1
    assert [item["chunk_id"] for item in result.evidence] == [7]
    assert result.traces[0]["tool"] == "search_kb"
    assert result.traces[0]["error"] is None
    assert retriever.search_calls == [("年假", 3)]
    assert len(model.calls) == 2
    assert model.bound_tool_names == ["search_kb", "read_chunk"]
    assert any(isinstance(message, ToolMessage) for message in model.calls[1])


def test_max_steps_forces_final_answer() -> None:
    chunk = RetrievedChunk(
        chunk_id=1,
        document_id=1,
        filename="faq.md",
        seq=0,
        text="报销需要发票原件。",
    )
    retriever = FakeRetriever([chunk])
    model = ScriptedChatModel(
        responses=[
            _tool_call("search_kb", {"query": "报销"}, "call_1"),
            _tool_call("search_kb", {"query": "报销 发票"}, "call_2"),
            AIMessage(content="报销需要发票原件。[chunk:1]"),
        ]
    )
    graph = build_agent_graph(model, build_kb_tools(retriever), max_steps=2)
    state = build_initial_state("怎么报销？", system_prompt=AGENT_SYSTEM_PROMPT, max_steps=2)

    result = asyncio.run(run_agent(graph, state))

    assert result.steps == 2
    assert len(retriever.search_calls) == 2
    assert len(result.traces) == 2
    assert result.answer == "报销需要发票原件。[chunk:1]"
    assert "禁止再调用任何工具" in str(model.calls[2][0].content)


def test_direct_answer_without_tools() -> None:
    retriever = FakeRetriever([])
    model = ScriptedChatModel(responses=[AIMessage(content="你好，我是文档问答助手。")])
    graph = build_agent_graph(model, build_kb_tools(retriever), max_steps=3)
    state = build_initial_state("你好", system_prompt=AGENT_SYSTEM_PROMPT)

    result = asyncio.run(run_agent(graph, state))

    assert result.answer == "你好，我是文档问答助手。"
    assert result.steps == 0
    assert result.evidence == []
    assert result.traces == []
    assert retriever.search_calls == []

def test_stream_agent_emits_traces_tokens_and_result() -> None:
    chunk = RetrievedChunk(
        chunk_id=7,
        document_id=1,
        filename="员工手册.md",
        seq=2,
        page_no=3,
        text="正式员工每年享有 5 天带薪年假。",
        score=0.91,
    )
    retriever = FakeRetriever([chunk])
    model = ScriptedChatModel(
        responses=[
            _tool_call("search_kb", {"query": "年假", "top_k": 3}, "call_1"),
            AIMessage(content="正式员工每年有 5 天带薪年假。[chunk:7]"),
        ]
    )
    graph = build_agent_graph(model, build_kb_tools(retriever), max_steps=3)
    state = build_initial_state("年假有几天？", system_prompt=AGENT_SYSTEM_PROMPT)

    async def collect() -> list[dict[str, Any]]:
        return [event async for event in stream_agent(graph, state)]

    events = asyncio.run(collect())
    kinds = [event["type"] for event in events]

    assert kinds.count("trace") == 1
    assert kinds[-1] == "result"
    assert kinds.count("token") >= 1
    streamed = "".join(event["text"] for event in events if event["type"] == "token")
    assert streamed == "正式员工每年有 5 天带薪年假。[chunk:7]"

    result = events[-1]["result"]
    assert result.answer == streamed
    assert result.steps == 1
    assert [item["chunk_id"] for item in result.evidence] == [7]
    assert result.traces[0]["tool"] == "search_kb"