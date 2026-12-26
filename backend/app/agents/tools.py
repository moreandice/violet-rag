"""把检索能力包装成 LangChain Tool（供 Function Calling 使用）。"""

from typing import Any

from langchain_core.tools import BaseTool, tool

from app.agents.retriever import KnowledgeRetriever

MAX_TOP_K = 10


def build_kb_tools(retriever: KnowledgeRetriever) -> list[BaseTool]:
    """构建 search_kb / read_chunk 两个工具。"""

    @tool
    async def search_kb(query: str, top_k: int = 5) -> dict[str, Any]:
        """检索知识库，返回与 query 最相关的文档片段。query 用用户问题的核心关键词或改写后的查询；top_k 取 1-10。"""
        limit = max(1, min(int(top_k), MAX_TOP_K))
        chunks = await retriever.search(query=query, top_k=limit)
        return {"query": query, "results": [chunk.as_search_result() for chunk in chunks]}

    @tool
    async def read_chunk(chunk_id: int) -> dict[str, Any]:
        """读取指定 chunk 的完整原文。search_kb 返回的 snippet 不够判断时用它核对上下文。"""
        chunk = await retriever.get_chunk(chunk_id=int(chunk_id))
        if chunk is None:
            return {"error": f"chunk {chunk_id} 不存在"}
        return {"chunk": chunk.as_chunk()}

    return [search_kb, read_chunk]