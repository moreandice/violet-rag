"""会话列表、历史消息与删除。"""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.conversation import AgentStep, Conversation, Message
from app.models.user import User
from app.schemas import (
    AgentStepOut,
    CitationOut,
    ConversationMessagesOut,
    ConversationOut,
    MessageOut,
)
from app.services import cache

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


@router.get("", response_model=list[ConversationOut])
async def list_conversations(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ConversationOut]:
    rows = (
        await db.execute(
            select(Conversation)
            .where(Conversation.user_id == current_user.id)
            .order_by(Conversation.updated_at.desc())
            .limit(100)
        )
    ).scalars()
    return [ConversationOut.model_validate(item) for item in rows]


@router.get("/{conversation_id}/messages", response_model=ConversationMessagesOut)
async def get_conversation_messages(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConversationMessagesOut:
    conversation = await _owned_conversation(db, conversation_id, current_user.id)
    messages = list(
        (
            await db.execute(
                select(Message)
                .where(Message.conversation_id == conversation.id)
                .order_by(Message.id.asc())
            )
        ).scalars()
    )
    assistant_ids = [item.id for item in messages if item.role == "assistant"]
    steps_by_message: dict[int, list[AgentStepOut]] = {}
    if assistant_ids:
        steps = list(
            (
                await db.execute(
                    select(AgentStep)
                    .where(AgentStep.message_id.in_(assistant_ids))
                    .order_by(AgentStep.message_id.asc(), AgentStep.step_no.asc(), AgentStep.id.asc())
                )
            ).scalars()
        )
        for step in steps:
            steps_by_message.setdefault(step.message_id, []).append(AgentStepOut.model_validate(step))

    output: list[MessageOut] = []
    for item in messages:
        citations: list[CitationOut] = []
        for raw in item.citations or []:
            try:
                citations.append(CitationOut.model_validate(raw))
            except Exception:
                continue
        output.append(
            MessageOut(
                id=item.id,
                role="assistant" if item.role == "assistant" else "user",
                content=item.content,
                citations=citations,
                steps=steps_by_message.get(item.id, []),
                created_at=item.created_at,
            )
        )
    return ConversationMessagesOut(
        conversation=ConversationOut.model_validate(conversation),
        messages=output,
    )


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    conversation = await _owned_conversation(db, conversation_id, current_user.id)
    await db.delete(conversation)
    await db.commit()
    await cache.clear_history(conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


async def _owned_conversation(db: AsyncSession, conversation_id: int, user_id: int) -> Conversation:
    conversation = (
        await db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if conversation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")
    return conversation
