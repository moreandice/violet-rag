"""异步数据库引擎、会话工厂与启动建表。"""

import logging

from pgvector.asyncpg import register_vector
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.db.base import Base

logger = logging.getLogger(__name__)

settings = get_settings()
engine = create_async_engine(settings.database_url, pool_pre_ping=True)
async_session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


@event.listens_for(engine.sync_engine, "connect")
def _register_pgvector_codec(dbapi_connection, _connection_record) -> None:
    """让 asyncpg 能把 list[float] 直接绑定为 pgvector 的 vector。"""
    try:
        dbapi_connection.run_async(register_vector)
    except Exception:  # 扩展还没建时由 init_db 兜底；不让连接本身失败
        logger.warning("pgvector 类型编解码器注册失败（若首次启动请确认扩展已启用）", exc_info=True)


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
