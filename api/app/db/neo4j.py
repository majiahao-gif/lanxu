"""Neo4j 异步驱动连接（单例 + 连接池参数显式化）。"""
from app.db.resources import clients
from neo4j import AsyncDriver, AsyncGraphDatabase

from app.config import settings



def get_driver() -> AsyncDriver:
    resources = clients.get()
    if resources.graph is None:
        resources.graph = AsyncGraphDatabase.driver(
            settings.neo4j_uri,
            auth=(settings.neo4j_user, settings.neo4j_password),
            max_connection_pool_size=settings.neo4j_max_pool_size,
            connection_acquisition_timeout=settings.neo4j_connection_timeout,
        )
    return resources.graph


async def ping() -> bool:
    try:
        await get_driver().verify_connectivity()
        return True
    except Exception:
        return False


async def close() -> None:
    resources = clients.get()
    if resources.graph is not None:
        await resources.graph.close()
        resources.graph = None
