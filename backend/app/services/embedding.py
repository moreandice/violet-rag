"""Embedding 适配层：业务层只依赖 Embedder 协议，评测/测试可替换。"""

from collections.abc import Sequence
from typing import Protocol

from app.agents.llm import build_embedding_model
from app.core.config import Settings, get_settings


class Embedder(Protocol):
    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    async def embed_query(self, text: str) -> list[float]: ...


class LangChainEmbedder:
    """用 LangChain OpenAIEmbeddings 批量向量化，并校验维度与建表维度一致。"""

    def __init__(self, settings: Settings | None = None, batch_size: int = 64) -> None:
        self.settings = settings or get_settings()
        self.batch_size = batch_size
        self._model = build_embedding_model(self.settings)

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = list(texts[start : start + self.batch_size])
            batch_vectors = await self._model.aembed_documents(batch)
            self._check_dimensions(batch_vectors)
            vectors.extend([[float(value) for value in vector] for vector in batch_vectors])
        return vectors

    async def embed_query(self, text: str) -> list[float]:
        vector = await self._model.aembed_query(text)
        self._check_dimensions([vector])
        return [float(value) for value in vector]

    def _check_dimensions(self, vectors: Sequence[Sequence[float]]) -> None:
        expected = self.settings.embed_dimension
        for vector in vectors:
            if len(vector) != expected:
                raise ValueError(
                    f"Embedding 维度不匹配：模型返回 {len(vector)}，EMBED_DIMENSION={expected}。"
                    "请修改 .env 的 EMBED_DIMENSION 并确保 chunks 表按该维度重建。"
                )


def build_embedder(settings: Settings | None = None) -> LangChainEmbedder:
    return LangChainEmbedder(settings)
