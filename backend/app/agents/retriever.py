"""Agent 与检索实现之间的最小接口。

Agent 只依赖这个 Protocol；pgvector / 测试 fake 都实现同一接口，
这样 Agent 图可以脱离数据库独立测试。
"""

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(slots=True)
class RetrievedChunk:
    chunk_id: int
    document_id: int
    filename: str
    seq: int
    text: str
    page_no: int | None = None
    score: float = 0.0

    def as_search_result(self, snippet_chars: int = 600) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "filename": self.filename,
            "page_no": self.page_no,
            "seq": self.seq,
            "score": round(float(self.score), 4),
            "snippet": self.text[:snippet_chars],
        }

    def as_chunk(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "filename": self.filename,
            "page_no": self.page_no,
            "seq": self.seq,
            "score": round(float(self.score), 4),
            "text": self.text,
        }


class KnowledgeRetriever(Protocol):
    async def search(self, query: str, top_k: int) -> list[RetrievedChunk]:
        """按相关度返回 top_k 个片段。"""

    async def get_chunk(self, chunk_id: int) -> RetrievedChunk | None:
        """按 chunk_id 读取完整片段；不存在时返回 None。"""