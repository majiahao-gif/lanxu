"""Elasticsearch 异步客户端（单例 + 连接池/超时/重试参数显式化）。"""
from app.db.resources import clients
from elasticsearch import AsyncElasticsearch

from app.config import settings



def get_es() -> AsyncElasticsearch:
    resources = clients.get()
    if resources.elastic is None:
        auth = None
        if settings.es_username:
            auth = (settings.es_username, settings.es_password)
        resources.elastic = AsyncElasticsearch(
            hosts=[settings.es_host],
            basic_auth=auth,
            max_retries=settings.es_max_retries,
            retry_on_timeout=True,
            request_timeout=settings.es_request_timeout,
            # 连接池：单节点最大连接数
            connections_per_node=settings.es_max_connections,
        )
    return resources.elastic


async def ping() -> bool:
    try:
        return await get_es().ping()
    except Exception:
        return False


async def close() -> None:
    resources = clients.get()
    if resources.elastic is not None:
        await resources.elastic.close()
        resources.elastic = None
