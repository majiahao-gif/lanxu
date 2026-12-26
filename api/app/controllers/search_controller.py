"""全局搜索路由：联合检索文档/图片/记忆，分组返回。"""

import asyncio
from app.core.exceptions import BizError
from fastapi import Request, APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.core.response import success
from app.db.postgres import get_session
from app.models.user_model import User
from app.services.search_service import SearchService

router = APIRouter(tags=["search"])


# Queue requests before opening an auth/database session. Short bursts
# wait in FIFO order; bound both the number of waiters and their wait time.
_admitted = asyncio.Semaphore(160)
_running = asyncio.Semaphore(16)


async def search_budget(request: Request = None):
    if _admitted.locked():
        raise BizError("检索请求过多，请稍后重试", status_code=429)
    async with _admitted:
        try:
            import time

            start = time.perf_counter()
            heavy = request is not None and request.query_params.get("mode") == "rerank"
            await asyncio.wait_for(_running.acquire(), timeout=5.0 if heavy else 2.0)
            if request is not None:
                request.state.queue_ms = round(1000 * (time.perf_counter() - start), 2)
        except TimeoutError as exc:
            raise BizError("检索等待超时，请稍后重试", status_code=429) from exc
        try:
            yield
        finally:
            _running.release()


@router.get("/search", dependencies=[Depends(search_budget)])
async def global_search(
    request: Request,
    q: str = Query(..., min_length=1, max_length=1000, description="搜索关键词"),
    top_k: int = Query(default=8, ge=1, le=20),
    mode: str = Query(
        default="auto",
        pattern="^(auto|fast|deep|hops|lexical_hops|verify|verify_rsi|verify_versions|verify_versions_rsi|transfer|paths|paths_rsi|time_paths|time_rsi|keyword|hybrid|dense|rerank)$",
    ),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    data = await SearchService(session).search_all(user.id, q, top_k, mode)
    data.setdefault("timing_ms", {})["queue"] = getattr(request.state, "queue_ms", 0)
    return success(data)
