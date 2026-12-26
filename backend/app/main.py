"""FastAPI 应用入口：uvicorn app.main:app --reload"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, chat, conversations, documents, health
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.db.session import dispose_engine, init_db
from app.services.cache import close_redis

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        configure_logging()
        if cfg.app_env != "test":
            try:
                await init_db()
            except Exception:
                # 允许 API 先启动并给出清晰日志；数据库恢复后需重启容器/进程建表
                logger.exception("数据库初始化失败：请确认 PostgreSQL / pgvector 已启动")
        yield
        await close_redis()
        await dispose_engine()

    app = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        description="Agentic RAG 文档问答 Agent：LangChain + LangGraph + pgvector + SSE",
        lifespan=lifespan,
    )
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(documents.router)
    app.include_router(conversations.router)
    app.include_router(chat.router)
    return app


app = create_app()
