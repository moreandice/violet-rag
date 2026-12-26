"""文档服务：校验、落盘、异步解析切块、embedding 与幂等辅助。"""

import asyncio
import hashlib
import logging
import re
from pathlib import Path
from uuid import uuid4

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.session import async_session_factory
from app.models.chunk import Chunk
from app.models.document import Document
from app.services.chunking import SUPPORTED_EXTENSIONS, estimate_tokens, split_document
from app.services.embedding import Embedder, build_embedder

logger = logging.getLogger(__name__)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_filename(filename: str) -> str:
    name = (filename or "").replace("\\", "/").split("/")[-1].strip()
    name = re.sub(r'[\x00-\x1f<>:"|?*]', "_", name)
    if not name:
        return "upload.bin"
    suffix = Path(name).suffix[:12]
    stem = name[: -len(suffix)] if suffix else name
    return f"{stem[:100] or 'upload'}{suffix}"


def validate_upload(filename: str, data: bytes, *, settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    suffix = Path(safe_filename(filename)).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError("仅支持 PDF、Markdown（.md/.markdown）和 TXT 文件")
    if not data:
        raise ValueError("文件为空")
    max_bytes = cfg.upload_max_mb * 1024 * 1024
    if len(data) > max_bytes:
        raise ValueError(f"文件超过限制：最大 {cfg.upload_max_mb} MB")


def build_storage_path(user_id: int, filename: str, settings: Settings | None = None) -> Path:
    cfg = settings or get_settings()
    directory = cfg.upload_dir / str(user_id)
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"{uuid4().hex}_{safe_filename(filename)}"


async def write_upload_file(path: Path, data: bytes) -> None:
    await asyncio.to_thread(path.write_bytes, data)


async def remove_stored_file(storage_path: str, settings: Settings | None = None) -> None:
    if not storage_path:
        return
    cfg = settings or get_settings()
    root = cfg.upload_dir.resolve()
    try:
        target = Path(storage_path).resolve()
        target.relative_to(root)
        await asyncio.to_thread(target.unlink, True)
    except (ValueError, OSError):
        logger.warning("跳过不安全或删除失败的存储路径: %s", storage_path)


async def ingest_document(
    session: AsyncSession,
    document: Document,
    embedder: Embedder,
    *,
    settings: Settings | None = None,
) -> int:
    """读取文件 → 切块 → embedding → 替换 chunks。失败时把文档置为 failed 并重新抛出。"""
    cfg = settings or get_settings()
    document_id = document.id
    document.status = "processing"
    document.error = None
    await session.commit()
    try:
        data = await asyncio.to_thread(Path(document.storage_path).read_bytes)
        chunks = await asyncio.to_thread(
            split_document,
            document.filename,
            data,
            settings=cfg,
        )
        vectors = await embedder.embed_documents([item.text for item in chunks])
        if len(vectors) != len(chunks):
            raise ValueError("Embedding 返回数量与切块数量不一致")
        await session.execute(delete(Chunk).where(Chunk.document_id == document_id))
        session.add_all(
            [
                Chunk(
                    document_id=document_id,
                    seq=item.seq,
                    page_no=item.page_no,
                    text=item.text,
                    token_count=estimate_tokens(item.text),
                    embedding=vector,
                )
                for item, vector in zip(chunks, vectors, strict=True)
            ]
        )
        current = await session.get(Document, document_id)
        if current is None:
            raise ValueError("文档记录已不存在")
        current.status = "ready"
        current.error = None
        current.chunk_count = len(chunks)
        await session.commit()
        return len(chunks)
    except Exception as exc:
        await session.rollback()
        current = await session.get(Document, document_id)
        if current is not None:
            current.status = "failed"
            current.error = (str(exc) or type(exc).__name__)[:2000]
            current.chunk_count = 0
            await session.commit()
        raise


async def process_document_background(document_id: int) -> None:
    """FastAPI BackgroundTasks 入口：独立 session，避免请求级 session 提前关闭。"""
    cfg = get_settings()
    async with async_session_factory() as session:
        document = await session.get(Document, document_id)
        if document is None:
            return
        try:
            embedder = build_embedder(cfg)
            await ingest_document(session, document, embedder, settings=cfg)
            logger.info("文档处理完成 document_id=%s", document_id)
        except Exception:
            logger.exception("文档处理失败 document_id=%s", document_id)
            # build_embedder 在 ingest 之前失败时，仍需把文档标为 failed
            await session.rollback()
            current = await session.get(Document, document_id)
            if current is not None and current.status not in {"ready", "failed"}:
                current.status = "failed"
                current.error = "文档处理失败，请检查模型配置与服务日志"
                await session.commit()
