"""Redis 异步客户端（显式连接池 + 健康检查）。"""
from app.db.resources import clients
from redis import asyncio as aioredis

from app.config import settings



def get_redis() -> aioredis.Redis:
    resources = clients.get()
    if resources.redis is None:
        resources.pool = aioredis.ConnectionPool.from_url(
            settings.redis_url,
            decode_responses=True,
            max_connections=settings.redis_max_connections,
            health_check_interval=30,
        )
        resources.redis = aioredis.Redis(connection_pool=resources.pool)
    return resources.redis


async def ping() -> bool:
    try:
        return await get_redis().ping()
    except Exception:
        return False


async def close() -> None:
    resources = clients.get()
    if resources.redis is not None:
        await resources.redis.aclose()
        resources.redis = None
    if resources.pool is not None:
        await resources.pool.disconnect()
        resources.pool = None
