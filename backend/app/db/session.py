"""异步数据库引擎、会话工厂与启动建表。

注意：这里**不要**注册 ``pgvector.asyncpg.register_vector`` 编解码器。
本项目的向量列使用 ``pgvector.sqlalchemy.Vector``，它在绑定参数时会把 ``list[float]``
序列化成 ``'[0.1,0.2,...]'`` 文本再交给驱动；若同时给 asyncpg 注册了 vector codec，
asyncpg 会要求参数必须是 list / ndarray，直接抛
``DataError: invalid input for query argument ... (expected list or ndarray)``，
表现为 ``search_kb`` 的 cosine_distance 检索全部失败（单行 INSERT 也会失败）。
两者只能选其一：本项目沿用 SQLAlchemy 的文本绑定，读回时由 Vector 的 result_processor
还原成 ``list[float]``。
"""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.db.base import Base

settings = get_settings()
engine = create_async_engine(settings.database_url, pool_pre_ping=True)
async_session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_db():
    async with async_session_factory() as session:
        yield session


async def init_db() -> None:
    # 触发模型注册到 Base.metadata
    from app import models  # noqa: F401

    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        await conn.run_sync(Base.metadata.create_all)


async def dispose_engine() -> None:
    await engine.dispose()
