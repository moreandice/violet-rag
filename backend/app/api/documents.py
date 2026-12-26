"""文档列表、上传（幂等 + 后台解析）与删除。"""

import mimetypes
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.db.session import get_db
from app.models.document import Document
from app.models.user import User
from app.schemas import DocumentOut
from app.services import cache
from app.services.documents import (
    build_storage_path,
    process_document_background,
    remove_stored_file,
    safe_filename,
    sha256_bytes,
    validate_upload,
    write_upload_file,
)

router = APIRouter(prefix="/api/documents", tags=["documents"])


@router.get("", response_model=list[DocumentOut])
async def list_documents(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DocumentOut]:
    rows = (
        await db.execute(
            select(Document)
            .where(Document.user_id == current_user.id)
            .order_by(Document.created_at.desc())
            .limit(200)
        )
    ).scalars()
    return [DocumentOut.model_validate(item) for item in rows]


@router.post("", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    response: Response,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentOut:
    settings = get_settings()
    filename = safe_filename(file.filename or "upload.bin")
    content_type = file.content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    max_bytes = settings.upload_max_mb * 1024 * 1024
    data = await file.read(max_bytes + 1)
    await file.close()
    try:
        validate_upload(filename, data, settings=settings)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from None

    content_hash = sha256_bytes(data)
    existing = await _find_document(db, current_user.id, content_hash)
    if existing is not None:
        response.status_code = status.HTTP_200_OK
        return DocumentOut.model_validate(existing)

    lock_key = cache.upload_lock_key(current_user.id, content_hash)
    lock_token = uuid4().hex
    acquired = await cache.acquire_upload_lock(lock_key, lock_token)
    if acquired is False:
        existing = await _find_document(db, current_user.id, content_hash)
        if existing is not None:
            response.status_code = status.HTTP_200_OK
            return DocumentOut.model_validate(existing)
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="相同文件正在上传处理中，请稍后刷新")

    storage_path: Path | None = None
    committed = False
    try:
        storage_path = build_storage_path(current_user.id, filename, settings)
        await write_upload_file(storage_path, data)
        document = Document(
            user_id=current_user.id,
            filename=filename,
            content_type=content_type,
            size_bytes=len(data),
            content_hash=content_hash,
            storage_path=str(storage_path),
            status="pending",
            chunk_count=0,
        )
        db.add(document)
        try:
            await db.commit()
            committed = True
        except IntegrityError:
            await db.rollback()
            existing = await _find_document(db, current_user.id, content_hash)
            if existing is not None:
                response.status_code = status.HTTP_200_OK
                return DocumentOut.model_validate(existing)
            raise
        await db.refresh(document)
        background_tasks.add_task(process_document_background, document.id)
        return DocumentOut.model_validate(document)
    finally:
        if acquired is True:
            await cache.release_upload_lock(lock_key, lock_token)
        if storage_path is not None and not committed:
            await remove_stored_file(str(storage_path), settings)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    document = (
        await db.execute(
            select(Document).where(Document.id == document_id, Document.user_id == current_user.id)
        )
    ).scalar_one_or_none()
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文档不存在")
    storage_path = document.storage_path
    await db.delete(document)
    await db.commit()
    await remove_stored_file(storage_path, get_settings())
    return Response(status_code=status.HTTP_204_NO_CONTENT)


async def _find_document(db: AsyncSession, user_id: int, content_hash: str) -> Document | None:
    return (
        await db.execute(
            select(Document).where(Document.user_id == user_id, Document.content_hash == content_hash)
        )
    ).scalar_one_or_none()
