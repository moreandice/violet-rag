"""pgvector 检索实现：所有查询强制带 user_id，避免跨用户越权检索。"""

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.retriever import RetrievedChunk
from app.models.chunk import Chunk
from app.models.document import Document
from app.services.embedding import Embedder

SNIPPET_CHARS = 600


class PgVectorRetriever:
    def __init__(
        self,
        session: AsyncSession,
        embedder: Embedder,
        *,
        user_id: int,
        document_ids: Iterable[int] | None = None,
    ) -> None:
        self.session = session
        self.embedder = embedder
        self.user_id = user_id
        self.document_ids: list[int] | None = (
            sorted({int(item) for item in document_ids}) if document_ids is not None else None
        )

    async def search(self, query: str, top_k: int) -> list[RetrievedChunk]:
        if self.document_ids is not None and not self.document_ids:
            return []
        query_vector = await self.embedder.embed_query(query)
        distance = Chunk.embedding.cosine_distance(query_vector).label("distance")
        stmt = (
            select(Chunk, Document.filename, distance)
            .join(Document, Chunk.document_id == Document.id)
            .where(Document.user_id == self.user_id, Document.status == "ready")
        )
        if self.document_ids is not None:
            stmt = stmt.where(Chunk.document_id.in_(self.document_ids))
        stmt = stmt.order_by(distance).limit(max(1, min(int(top_k), 20)))
        rows = (await self.session.execute(stmt)).all()
        results: list[RetrievedChunk] = []
        for chunk, filename, raw_distance in rows:
            score = max(0.0, 1.0 - float(raw_distance))
            results.append(
                RetrievedChunk(
                    chunk_id=chunk.id,
                    document_id=chunk.document_id,
                    filename=filename,
                    seq=chunk.seq,
                    text=chunk.text,
                    page_no=chunk.page_no,
                    score=score,
                )
            )
        return results

    async def get_chunk(self, chunk_id: int) -> RetrievedChunk | None:
        stmt = (
            select(Chunk, Document.filename)
            .join(Document, Chunk.document_id == Document.id)
            .where(
                Chunk.id == int(chunk_id),
                Document.user_id == self.user_id,
                Document.status == "ready",
            )
        )
        if self.document_ids is not None:
            if not self.document_ids:
                return None
            stmt = stmt.where(Chunk.document_id.in_(self.document_ids))
        row = (await self.session.execute(stmt)).first()
        if row is None:
            return None
        chunk, filename = row
        return RetrievedChunk(
            chunk_id=chunk.id,
            document_id=chunk.document_id,
            filename=filename,
            seq=chunk.seq,
            text=chunk.text,
            page_no=chunk.page_no,
            score=1.0,
        )
