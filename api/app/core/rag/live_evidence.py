"""Elasticsearch adapter with a fresh PostgreSQL document scope before every lookup."""

from dataclasses import replace
import asyncio, json, os, time
from sqlalchemy import select

from app.core.rag import local_search as ls, lan_models, rank_accel, evidence as ev
from app.core.rag.lexical import request_body
from app.db.postgres import SessionLocal
from app.models.document_model import Document
from app.models.knowledge_base_model import KnowledgeBase

# Only the isolated lab entry point installs a per-account policy.
pilot: dict[str, ev.Policy] = {}


def auto(q):
    return os.getenv("LAN_EVIDENCE_AUTO", "0") == "1" and ev.linked(q)


async def scope(uid, kbs, chat):
    async with SessionLocal() as db:
        stmt = (
            select(Document.id, Document.kb_id, Document.file_key, Document.updated_at)
            .join(KnowledgeBase, KnowledgeBase.id == Document.kb_id)
            .where(Document.user_id == uid, KnowledgeBase.user_id == uid, Document.status == "done")
        )
        if kbs is not None:
            stmt = stmt.where(Document.kb_id.in_(kbs))
        if chat:
            stmt = stmt.where(KnowledgeBase.chat_enabled.is_(True))
        return sorted(
            (str(i), str(k), ev.digest(f), str(u)) for i, k, f, u in (await db.execute(stmt)).all()
        )


def bound_sources(allowed):
    """File revisions must be bound to the corresponding source and KB, never independent sets."""
    return {
        "bool": {
            "minimum_should_match": 1,
            "should": [
                {
                    "bool": {
                        "filter": [
                            {"term": {"kb_id": kb}},
                            {"term": {"source_id": sid}},
                            {
                                "bool": {
                                    "minimum_should_match": 1,
                                    "should": [
                                        {"bool": {"must_not": [{"exists": {"field": "version"}}]}},
                                        {"term": {"version": v}},
                                    ],
                                }
                            },
                        ]
                    }
                }
                for sid, kb, v, _ in allowed
            ],
        }
    }


async def original(uid, source_id, chunk_id, chat=False):
    allowed = [row for row in await scope(uid, None, chat) if row[0] == source_id]
    if not allowed:
        return None

    def query(ids):
        return {
            "size": len(ids),
            "track_total_hits": False,
            "_source": [
                "content",
                "doc_name",
                "source_id",
                "kb_id",
                "chunk_id",
                "position",
                "version",
                "parent_id",
            ],
            "query": {
                "bool": {
                    "filter": [
                        {"term": {"user_id": str(uid)}},
                        {"terms": {"chunk_id": ids}},
                        {"term": {"source_type": "document"}},
                        bound_sources(allowed),
                    ]
                }
            },
        }

    rows = await ls._es(query([chunk_id]))
    if not rows:
        return None
    item = rows[0]
    if item.get("parent_id"):
        parent = await ls._es(query([item["parent_id"]]))
        if parent:
            item["context"] = parent[0]["content"]
    if allowed != [row for row in await scope(uid, None, chat) if row[0] == source_id]:
        return None
    return item


class IndexUpdated(PermissionError):
    """Fresh vector batch or index refresh. Discard partial work and restart with a fresh scope."""


class Backend:
    def __init__(self, uid, kbs, chat, allowed, revision):
        self.uid, self.kbs, self.chat, self.allowed, self.revision = (
            uid,
            kbs,
            chat,
            allowed,
            revision,
        )
        self.frequencies = {}
        self.profiles = []

    async def check(self):
        if await scope(self.uid, self.kbs, self.chat) != self.allowed:
            raise PermissionError("资料范围已变化，请重试")
        if self.revision and await ls.version(self.uid) != self.revision:
            raise IndexUpdated("索引已刷新，请重试")

    def df(self, term):
        return self.frequencies.get(term, 0)

    async def fetch(self, q, n, visited, vector=False):
        await self.check()
        body = request_body(self.uid, q, n)
        body.pop("collapse")
        body["_source"] += ["kb_id", "parent_id", "version", "position", "created_at"]
        b = body["query"]["bool"]
        b["filter"].append(bound_sources(self.allowed))
        b["must_not"] = [{"terms": {"chunk_id": sorted(visited)}}] if visited else []
        if vector:
            vec = (await ls.infer(lan_models.encode, [q], True))[0]
            body.pop("query")
            body["knn"] = dict(
                field="lan_zh_v1",
                query_vector=vec,
                k=n,
                num_candidates=max(150, 4 * n),
                filter={"bool": {"filter": b["filter"], "must_not": b["must_not"]}},
            )
        result = await ls._es(body)
        for r in result:
            for w in set(ev.terms(r["content"])):
                self.frequencies[w] = self.frequencies.get(w, 0) + 1
        return result

    async def rank(self, q, items):
        values = []
        for i in range(0, len(items), 20):
            pred, profile = await rank_accel.score(
                q, [d["content"] for d in items[i : i + 20]], ls.infer
            )
            self.profiles.append(profile)
            values.extend(pred)
        return values


async def search(uid, q, mode="deep", kbs=None, chat=False, k=None):
    from app.core.rag import evidence_log, transfer_router

    conditional = mode == "transfer"
    if conditional:
        mode = transfer_router.select(q)
    started = time.monotonic()
    for retry in range(3):
        try:
            result = await _search(uid, q, mode, kbs, chat, k, started)
            break
        except IndexUpdated:
            if retry == 2 or time.monotonic() - started >= 5:
                raise
    result["index_retries"] = retry
    if conditional:
        result = dict(result, mode="transfer", route=mode, task_class=transfer_router.selector(q))
    return await evidence_log.append(uid, result, "knowledge_search" if chat else "search")


async def _search(uid, q, mode, kbs, chat, k, started):
    from app.core.rag import round2, verified_runtime

    verifying = mode in verified_runtime.MODES
    paths = mode in round2.MODES
    p = ev.DEEP if mode == "deep" or paths or verifying else ev.Policy()
    hybrid = mode != "lexical_hops" and lan_models.enabled()
    if mode == "hops" and str(uid) in pilot:
        p = pilot[str(uid)]
        hybrid = False
    p = replace(p, k=min(k or p.k, p.k), neural=hybrid)
    allowed = await scope(uid, kbs, chat)
    if not allowed:
        return dict(documents=[], mode=mode, cache="bypass", complete=False)
    rev = await ls.version(uid)
    engine = Backend(uid, kbs, chat, allowed, rev)
    fingerprint = ev.digest(
        json.dumps(
            [
                allowed,
                chat,
                str(p),
                os.getenv("LAN_MODEL_REV", "bge-zh-1.5:mmarco-v1"),
                "evidence-2",
            ]
        )
    )
    if verifying:
        fingerprint += ev.digest(str(verified_runtime.preset(q, mode)) + "-proof-3")
    if paths:
        fingerprint += ev.digest(str(round2.policy(q, mode)) + "-chain-2")
    key = ls.cache_key(uid, q, p.k, mode + fingerprint, kbs, rev)
    start = time.monotonic()
    async with ls._stripes[int(key[-2:], 16)]:
        wait = 1000 * (time.monotonic() - start)
        await engine.check()
        cached = await ls._get(key) if rev else None
        if cached:
            await engine.check()
            return dict(cached, cache="coalesced" if wait > 2 else "hit", wait_ms=wait)
        available = p.timeout - (time.monotonic() - started)
        if available <= 0:
            raise IndexUpdated("检索预算已用完")
        bounded = replace(p, timeout=available)
        if verifying:
            result = await verified_runtime.retrieve(engine, q, mode, p.k, available)
        elif paths:
            result = await round2.retrieve(engine, q, mode, p.k, available)
        else:
            result = await ev.retrieve(engine, q, bounded, "G" if hybrid else "F", engine.rank)
        await engine.check()
        result.update(channel=result["mode"], mode=mode)
        if engine.profiles:
            result["rank_profile"] = engine.profiles[-1]
        trace = result["trace"]
        trace["wait_ms"] = wait
        if hybrid and not any("bge" in d["channels"] for d in result["documents"]):
            result["complete"] = False
        if ev.linked(q) and len(result["documents"]) < 2:
            result["complete"] = False
            if not trace["missing"]:
                trace["missing"].append("缺少可核对的关联片段")
        from app.core.rag.answer_support import check_support

        issue = "" if verifying else check_support(q, result["documents"])
        if issue:
            result["complete"] = False
            if issue not in trace["missing"]:
                trace["missing"].append(issue)
        if not result["documents"] and result["failed"]:
            result["complete"] = False
        if rev and result["complete"] and not result.get("failed"):
            payload = {k: v for k, v in result.items() if k != "rank_profile"}
            raw = json.dumps(payload, ensure_ascii=False)
            if len(raw.encode()) <= 192 * 1024:
                try:
                    await asyncio.wait_for(ls.get_redis().set(key, raw, ex=90), 0.35)
                    ls._remember(key, payload)
                except Exception:
                    pass
        return dict(result, cache="miss" if rev else "bypass", wait_ms=wait)
