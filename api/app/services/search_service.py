"""全局搜索业务服务：并行联合检索文档 / 图片 / 记忆，按类型分组返回。

三路并发（asyncio.gather）：
- 文档：ES 混合检索 source_type=document
- 图片：ES 混合检索 source_type=image
- 记忆：Neo4j 图谱混合检索（实体 + 关系）
共享向量生成失败时向上报告错误；独立检索分支失败时保留其余结果。
"""
import asyncio
import uuid
import time
from app.core.rag import lan_models, local_search

# Bound outstanding paid work per API process.
from app.core.rag.lexical import lookup
_slots = asyncio.Semaphore(8)

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.exceptions import BizError
from app.core.llm.resolver import get_client_for_type
from app.core.logging import get_logger
from app.core.memory.retrieval.searcher import search_memory
from app.core.rag.search import hybrid_search

logger = get_logger(__name__)


class SearchService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def _branch(self, name, operation):
        try:
            return await asyncio.wait_for(operation, timeout=12)
        except Exception as exc:
            logger.warning("全局搜索分支失败 branch=%s error=%s", name, type(exc).__name__)
            return None

    async def search_all(self, user_id: uuid.UUID, query: str, top_k: int = 8, mode: str = "auto") -> dict:
        query = (query or "").strip()
        if not query:
            return {"documents": [], "images": [], "memories": []}
        start = time.perf_counter()
        from app.core.rag import live_evidence,round2,transfer_router,verified_runtime
        if mode=="auto" and str(user_id) not in live_evidence.pilot:
            mode=verified_runtime.selected(query) or ("transfer" if transfer_router.request(query) else round2.configured(query) or mode)
        if mode in (*round2.MODES,*verified_runtime.MODES,"transfer","deep","hops","lexical_hops") or (mode=="auto" and live_evidence.auto(query)):
            try:
                result=await live_evidence.search(user_id,query,"hops" if mode=="auto" else mode,k=top_k)
            except PermissionError as e:
                raise BizError("访问范围已变化，请重试",status_code=409) from e
            return {**result, "images":[], "memories":[],
                    "timing_ms":{"prepare":0,"retrieval":round(1000*(time.perf_counter()-start),1)}}
        if mode=="fast":mode="hybrid" if lan_models.enabled() else "keyword"
        try:
            client = await get_client_for_type(self.session, user_id, "embedding")
        except BizError as exc:
            if exc.code != 2010:
                raise
            client = None
        finally:
            # Read-only endpoint. Do not hold a Postgres connection while
            # waiting for the remote model, queue or search engine.
            if self.session is not None:
                await self.session.close()
        if (client is None and lan_models.enabled()) or mode!="auto":
            selected = "hybrid" if mode=="auto" else mode
            split = time.perf_counter()
            try:
                result=await asyncio.wait_for(local_search.search(user_id,query,top_k,selected),timeout=15)
                return {**result,"images":[],"memories":[],
                        "timing_ms":{"prepare":round(1000*(split-start),1),
                                     "retrieval":round(1000*(time.perf_counter()-split),1)}}
            except Exception as exc:
                logger.warning("Local retrieval fallback: %s",type(exc).__name__)
                docs=await lookup(user_id,query,top_k)
                return dict(documents=docs,images=[],memories=[],mode="keyword",failed=["local"])
        if client is None:
            split = time.perf_counter()
            docs = await lookup(user_id,query,top_k)
            return {"documents":docs,"images":[],"memories":[],"mode":"keyword",
                    "timing_ms":{"prepare":round((split-start)*1000,1),
                                 "retrieval":round((time.perf_counter()-split)*1000,1)}}

        try:
            await asyncio.wait_for(_slots.acquire(), timeout=1.25)
        except TimeoutError as exc:
            raise BizError("模型检索等待超时，请稍后重试", status_code=429) from exc
        try:
            return await self._semantic(user_id,query,top_k,client,start)
        finally:
            _slots.release()

    async def _semantic(self,user_id,query,top_k,client,start):
        try:
            vector = await asyncio.wait_for(client.embed_one(query), timeout=12)
        except Exception as exc:
            logger.warning("全局搜索向量服务失败 error=%s", type(exc).__name__)
            raise BizError("搜索向量服务暂时不可用，请稍后重试", status_code=503) from exc

        split = time.perf_counter()
        def content(kind: str):
            return hybrid_search(
                self.session, user_id, query, top_k=top_k, source_type=kind,
                min_vector_score=settings.global_search_min_vector_score,
                query_vector=vector,
            )

        memory = search_memory(
            embed_client=client, user_id=user_id, query=query, top_k=top_k,
            min_vector_score=settings.memory_search_min_vector_score,
            query_vector=vector,
        )
        documents, images, memories = await asyncio.gather(
            self._branch("document", content("document")),
            self._branch("image", content("image")),
            self._branch("memory", memory),
        )
        parts = {"documents": documents, "images": images, "memories": memories}
        failed = [name for name, value in parts.items() if value is None]
        if len(failed) == 3:
            raise BizError("检索服务暂时不可用", status_code=503)
        return {**{k: v or [] for k,v in parts.items()}, "failed": failed,
                "timing_ms": {"prepare": round(1000*(split-start),1),
                              "retrieval": round(1000*(time.perf_counter()-split),1)}}
