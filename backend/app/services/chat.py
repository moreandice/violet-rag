"""聊天上下文读取：Redis 热缓存优先，miss 时回源数据库。"""

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Message
from app.services import cache


async def load_recent_history(
    session: AsyncSession,
    conversation_id: int,
    limit: int,
) -> list[dict[str, str]]:
    if limit <= 0:
        return []
    cached = await cache.get_history(conversation_id, limit)
    if cached is not None:
        return cached[-limit:]
    rows = (
        await session.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.id.desc())
            .limit(limit)
        )
    ).scalars()
    messages = [
        {"role": item.role, "content": item.content}
        for item in reversed(list(rows))
        if item.role in {"user", "assistant"}
    ]
    return messages[-limit:]


def to_langchain_history(history: list[dict[str, str]]) -> list[BaseMessage]:
    result: list[BaseMessage] = []
    for item in history:
        content = str(item.get("content") or "")
        if not content:
            continue
        if item.get("role") == "user":
            result.append(HumanMessage(content=content))
        elif item.get("role") == "assistant":
            result.append(AIMessage(content=content))
    return result
