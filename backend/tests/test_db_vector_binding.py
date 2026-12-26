"""护栏测试：pgvector 参数绑定只能走一条路（SQLAlchemy 文本绑定 *或* asyncpg codec）。

`pgvector.sqlalchemy.Vector` 会把 list[float] 序列化成 '[0.1,0.2,...]' 文本再交给驱动；
如果同时在 asyncpg 连接上注册 `pgvector.asyncpg.register_vector` 编解码器，asyncpg 会
因为参数是 str 而抛 `DataError: invalid input for query argument ... (expected list or ndarray)`，
线上表现为 `/api/chat/stream` 里 search_kb 检索全部失败（单行 INSERT 也会失败）。

真实回归由 Docker + 真实 LLM 端到端评测兜底；这里用最轻的方式钉住"不能两条路一起走"。
"""

from pathlib import Path

from sqlalchemy.dialects import postgresql

from app.models.chunk import Chunk


def test_embedding_binds_as_pgvector_text() -> None:
    bind = Chunk.__table__.c.embedding.type.bind_processor(postgresql.dialect())
    assert bind is not None
    assert bind([0.5, -0.25]) == "[0.5,-0.25]"


def test_session_does_not_register_asyncpg_vector_codec() -> None:
    source = (
        Path(__file__).resolve().parents[1] / "app" / "db" / "session.py"
    ).read_text(encoding="utf-8")
    assert "from pgvector.asyncpg import" not in source
    assert "register_vector(" not in source