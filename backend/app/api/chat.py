"""SSE 聊天入口：Agent 自主检索 → 逐 token 输出 → 引用与 trace 落库。"""

import asyncio
import logging
from datetime import datetime, timezone
from time import perf_counter
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import (
    AGENT_SYSTEM_PROMPT,
    build_agent_graph,
    build_chat_model,
    build_initial_state,
    build_kb_tools,
    stream_agent,
)
from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.db.session import async_session_factory, get_db
from app.models.conversation import AgentStep, Conversation, Message
from app.models.user import User
from app.schemas import ChatRequest
from app.services import cache
from app.services.chat import load_recent_history, to_langchain_history
from app.services.embedding import build_embedder
from app.services.retrieval import PgVectorRetriever
from app.services.sse import build_citations, sse_event

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.post("/stream")
async def stream_chat(
    payload: ChatRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="问题不能为空")

    if payload.conversation_id is not None:
        conversation = (
            await db.execute(
                select(Conversation).where(
                    Conversation.id == payload.conversation_id,
                    Conversation.user_id == current_user.id,
                )
            )
        ).scalar_one_or_none()
        if conversation is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")
    else:
        conversation = Conversation(user_id=current_user.id, title=question[:60] or "新对话")
        db.add(conversation)
        await db.commit()
        await db.refresh(conversation)

    document_ids = (
        sorted({int(item) for item in payload.document_ids})
        if payload.document_ids
        else None
    )
    settings = get_settings()
    request_id = getattr(request.state, "request_id", "")

    generator = _stream_generator(
        settings=settings,
        user_id=current_user.id,
        conversation_id=conversation.id,
        question=question,
        document_ids=document_ids,
        request_id=request_id,
    )
    return StreamingResponse(
        generator,
        media_type="text/event-stream; charset=utf-8",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


async def _stream_generator(
    *,
    settings: Settings,
    user_id: int,
    conversation_id: int,
    question: str,
    document_ids: list[int] | None,
    request_id: str,
):
    started = perf_counter()
    history_limit = max(2, settings.chat_history_messages)
    async with async_session_factory() as session:
        history = await load_recent_history(session, conversation_id, history_limit)
        user_message = Message(
            conversation_id=conversation_id,
            role="user",
            content=question,
            citations=[],
        )
        session.add(user_message)
        conversation = await session.get(Conversation, conversation_id)
        if conversation is not None:
            conversation.updated_at = datetime.now(timezone.utc)
        await session.commit()
        user_message_id = user_message.id

        yield sse_event(
            "meta",
            {
                "conversation_id": conversation_id,
                "user_message_id": user_message_id,
                "model": settings.chat_model,
            },
        )

        try:
            embedder = build_embedder(settings)
            chat_model = build_chat_model(settings)
            retriever = PgVectorRetriever(
                session,
                embedder,
                user_id=user_id,
                document_ids=document_ids,
            )
            graph = build_agent_graph(
                chat_model,
                build_kb_tools(retriever),
                max_steps=settings.agent_max_steps,
            )
            state = build_initial_state(
                question,
                system_prompt=AGENT_SYSTEM_PROMPT,
                history=to_langchain_history(history),
                max_steps=settings.agent_max_steps,
            )

            result = None
            traces: list[dict[str, Any]] = []
            first_token_ms: int | None = None
            async for event in stream_agent(graph, state):
                event_type = event.get("type")
                if event_type == "token":
                    if first_token_ms is None:
                        first_token_ms = int((perf_counter() - started) * 1000)
                    yield sse_event("token", {"text": event["text"]})
                elif event_type == "trace":
                    trace = event["trace"]
                    traces.append(trace)
                    yield sse_event("trace", {"trace": trace})
                elif event_type == "result":
                    result = event["result"]
            if result is None:
                raise RuntimeError("Agent 未返回最终结果")

            citations = build_citations(result.answer, result.evidence)
            assistant_message = Message(
                conversation_id=conversation_id,
                role="assistant",
                content=result.answer,
                citations=citations,
            )
            session.add(assistant_message)
            await session.flush()
            for trace in result.traces:
                session.add(
                    AgentStep(
                        message_id=assistant_message.id,
                        step_no=int(trace.get("step_no") or 0),
                        tool=str(trace.get("tool") or ""),
                        args=dict(trace.get("args") or {}),
                        result_digest=str(trace.get("result_digest") or ""),
                        elapsed_ms=int(trace.get("elapsed_ms") or 0),
                        error=trace.get("error"),
                    )
                )
            conversation = await session.get(Conversation, conversation_id)
            if conversation is not None:
                conversation.updated_at = datetime.now(timezone.utc)
            await session.commit()
            assistant_message_id = assistant_message.id

            await cache.append_history(
                conversation_id,
                [
                    {"role": "user", "content": question},
                    {"role": "assistant", "content": result.answer},
                ],
                history_limit,
            )
            elapsed_ms = int((perf_counter() - started) * 1000)
            yield sse_event("citations", {"citations": citations})
            yield sse_event(
                "done",
                {
                    "conversation_id": conversation_id,
                    "message_id": assistant_message_id,
                    "steps": result.steps,
                    "trace_count": len(result.traces),
                    "citation_count": len(citations),
                    "first_token_ms": first_token_ms,
                    "elapsed_ms": elapsed_ms,
                    "answer": result.answer,
                },
            )
        except asyncio.CancelledError:
            raise
        except ValueError as exc:
            logger.warning("chat configuration error request_id=%s: %s", request_id, exc)
            yield sse_event(
                "error",
                {
                    "code": "configuration_error",
                    "message": str(exc) or "模型配置不完整，请检查 .env",
                    "request_id": request_id,
                },
            )
        except Exception:
            logger.exception(
                "chat stream failed",
                extra={
                    "request_id": request_id,
                    "conversation_id": conversation_id,
                },
            )
            yield sse_event(
                "error",
                {
                    "code": "internal_error",
                    "message": f"服务端处理失败，请查看后端日志（request_id={request_id or 'unknown'}）",
                    "request_id": request_id,
                },
            )
