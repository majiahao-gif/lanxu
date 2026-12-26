"""One client pool set for the API, one per Celery task event loop."""
import asyncio
import logging
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

@dataclass
class Clients:
    elastic: Any = None
    graph: Any = None
    redis: Any = None
    pool: Any = None
    llm: Any = None

clients = ContextVar("lantrace_clients", default=Clients())


async def isolated_task(coro):
    from app.db import elastic, neo4j, redis
    from app.core.llm.client import close_llm_client
    token = clients.set(Clients())
    try:
        return await coro
    finally:
        try:
            for close in (elastic.close, neo4j.close, redis.close, close_llm_client):
                try:
                    await close()
                except Exception:
                    logging.getLogger(__name__).exception("Task resource cleanup failed")
        finally:
            clients.reset(token)


def run_task(coro):
    return asyncio.run(isolated_task(coro))
