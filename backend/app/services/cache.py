"""Redis 缓存：会话最近上下文 + 上传幂等锁；Redis 故障时全部降级，不阻断主链路。"""

import json
import logging
from typing import Any

from redis.asyncio import Redis

from app.core.config import get_settings

logger = logging.getLogger(__name__)
_redis: Redis | None = None
HISTORY_TTL_SECONDS = 24 * 3600


def get_redis() -> Redis:
    global _redis
    if _redis is None:
        _redis = Redis.from_url(get_settings().redis_url, decode_responses=True)
    return _redis


async def close_redis() -> None:
    global _redis
    if _redis is not None:
        try:
            await _redis.aclose()
        except Exception:
            logger.warning("关闭 Redis 连接失败", exc_info=True)
        _redis = None


def history_key(conversation_id: int) -> str:
    return f"violet:chat:history:{conversation_id}"


def upload_lock_key(user_id: int, content_hash: str) -> str:
    return f"violet:upload:lock:{user_id}:{content_hash}"


async def acquire_upload_lock(key: str, token: str, ttl_seconds: int = 90) -> bool | None:
    try:
        acquired = await get_redis().set(key, token, nx=True, ex=ttl_seconds)
        return bool(acquired)
    except Exception as exc:
        logger.warning("Redis 上传锁不可用，降级为仅数据库唯一约束：%s", exc)
        return None


async def release_upload_lock(key: str, token: str) -> None:
    script = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end"
    try:
        await get_redis().eval(script, 1, key, token)
    except Exception:
        pass


async def get_history(conversation_id: int, limit: int) -> list[dict[str, Any]] | None:
    try:
        raw_items = await get_redis().lrange(history_key(conversation_id), -limit, -1)
        if not raw_items:
            return None
        return [json.loads(item) for item in raw_items if item]
    except Exception:
        return None


async def append_history(
    conversation_id: int,
    messages: list[dict[str, str]],
    limit: int,
) -> None:
    if not messages:
        return
    key = history_key(conversation_id)
    try:
        client = get_redis()
        await client.rpush(key, *[json.dumps(item, ensure_ascii=False) for item in messages])
        await client.ltrim(key, -limit, -1)
        await client.expire(key, HISTORY_TTL_SECONDS)
    except Exception as exc:
        logger.warning("Redis 会话缓存写入失败，已降级到数据库历史：%s", exc)


async def clear_history(conversation_id: int) -> None:
    try:
        await get_redis().delete(history_key(conversation_id))
    except Exception:
        pass
