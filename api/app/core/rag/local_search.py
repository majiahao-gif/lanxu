"""Local bilingual retrieval. Cache only isolated, completed document results."""

import asyncio
import os
import hashlib
import json
import logging
import math
import time
import secrets
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

from app.core.rag import lan_models as models, rank_accel
from app.core.rag.lexical import request_body
from app.core.rag.es_index import CHUNKS_INDEX
from app.db.elastic import get_es
from app.db.redis import get_redis

log = logging.getLogger(__name__)
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="lantrace-inference")
_stripes = [asyncio.Lock() for _ in range(256)]
_ttl = 90
_hot = OrderedDict()


def _remember(key, data):
    # Local objects are read-only. The per-owner revision is checked on every read.
    _hot[key] = (time.monotonic() + 15, data)
    _hot.move_to_end(key)
    while len(_hot) > 96:
        _hot.popitem(last=False)


async def infer(fn, *args):
    return await asyncio.get_running_loop().run_in_executor(_pool, fn, *args)


async def version(uid, bump=False):
    key = "lantrace:rev:" + str(uid)
    try:
        r = get_redis()
        if bump:
            await asyncio.wait_for(r.set(key, secrets.token_hex(12)), 0.4)
        value = await asyncio.wait_for(r.get(key), 0.4)
        if value is None:
            await asyncio.wait_for(r.set(key, secrets.token_hex(12), nx=True), 0.4)
            value = await asyncio.wait_for(r.get(key), 0.4)
        return value
    except Exception:
        log.warning("retrieval cache revision unavailable")
        return None


def cache_key(uid, q, k, mode, kbs, revision):
    material = json.dumps(
        [
            os.getenv("LAN_MODEL_REV", "bge-zh-v1.5:mmarco-v1"),
            str(uid),
            q,
            k,
            mode,
            sorted(kbs) if kbs is not None else None,
            revision,
        ],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return "lantrace:doc:v4:" + hashlib.sha256(material.encode()).hexdigest()


async def _get(key):
    if key in _hot:
        expires, data = _hot[key]
        if expires > time.monotonic():
            _hot.move_to_end(key)
            return data
        _hot.pop(key, None)
    try:
        raw = await asyncio.wait_for(get_redis().get(key), 0.35)
        if raw:
            data = json.loads(raw)
            _remember(key, data)
            return data
        return None
    except Exception:
        return None


def fuse(lexical, dense):
    """Document-level weighted reciprocal rank fusion, one vote per stream."""
    entries = {}
    for weight, rows in [(1.0, lexical), (1.15, dense)]:
        seen = set()
        for i, doc in enumerate(rows, 1):
            did = doc["source_id"]
            if did in seen:
                continue
            seen.add(did)
            contribution = weight / (25 + i)
            item = entries.setdefault(did, [0.0, 0.0, doc])
            item[0] += contribution
            if item[1] < contribution:
                item[1:] = [contribution, doc]
    return [
        dict(doc, score=round(total, 7))
        for total, _, doc in sorted(entries.values(), key=lambda entry: -entry[0])
    ]


def reranked(rows, logits):
    if len(rows) != len(logits) or not all(math.isfinite(x) for x in logits):
        raise ValueError("invalid rerank scores")
    return [
        dict(row, score=round(float(score), 5))
        for row, score in sorted(zip(rows, logits), key=lambda item: -item[1])
    ]


async def _es(body):
    response = await asyncio.wait_for(get_es().search(index=CHUNKS_INDEX, body=body), 6)
    if response.get("timed_out") or response.get("_shards", {}).get("failed"):
        raise TimeoutError("partial search")
    return [dict(h["_source"], score=round(h["_score"] or 0, 6)) for h in response["hits"]["hits"]]


async def _compute(uid, q, k, mode, kbs):
    size = max(32, 2 * k)
    body = request_body(uid, q, size)
    filters = body["query"]["bool"]["filter"]
    if kbs is not None:
        filters.append({"terms": {"kb_id": list(kbs)}})

    async def dense():
        vec = (await infer(models.encode, [q], True))[0]
        return await _es(
            {
                "size": size,
                "track_total_hits": False,
                "_source": body["_source"],
                "knn": {
                    "field": "lan_zh_v1",
                    "query_vector": vec,
                    "k": size,
                    "num_candidates": max(150, size * 4),
                    "filter": {"bool": {"filter": filters}},
                },
            }
        )

    if mode == "keyword":
        return {"documents": (await _es(body))[:k], "mode": "keyword"}
    lex, vec = await asyncio.gather(_es(body), dense(), return_exceptions=True)
    if isinstance(lex, BaseException) and isinstance(vec, BaseException):
        raise RuntimeError("Both retrieval channels unavailable")
    if isinstance(lex, BaseException):
        return dict(documents=fuse([], vec)[:k], mode="dense", failed=["keyword"])
    if isinstance(vec, BaseException):
        return dict(documents=lex[:k], mode="keyword", failed=["dense"])
    if not vec:
        return dict(documents=lex[:k], mode="keyword")
    if mode == "dense":
        return dict(documents=fuse([], vec)[:k], mode="dense")
    rows = fuse(lex, vec)
    if mode == "hybrid":
        return dict(documents=rows[:k], mode="hybrid")
    candidates = rows[: max(k, 12)]
    try:
        passages = [(d.get("doc_name") or "")[:70] + " " + d["content"] for d in candidates]
        pred, profile = await rank_accel.score(q, passages, infer)
        return dict(documents=reranked(candidates, pred)[:k], mode="rerank", rank_profile=profile)
    except Exception:
        log.warning("reranker unavailable; returning RRF")
        return dict(documents=rows[:k], mode="hybrid", failed=["rerank"])


async def search(uid, q, k, mode="rerank", kbs=None, cache=True):
    q = q.strip()
    if not q or kbs == []:
        return dict(documents=[], mode=mode, cache="bypass")
    rev = await version(uid) if cache else None
    if rev is None:
        return dict(await _compute(uid, q, k, mode, kbs), cache="bypass")
    key = cache_key(uid, q, k, mode, kbs, rev)
    data = await _get(key)
    if data is not None:
        return dict(data, cache="hit")
    async with _stripes[int(key[-2:], 16)]:
        # The index may have changed while waiting for an identical request.
        latest = await version(uid)
        if latest != rev:
            return dict(await _compute(uid, q, k, mode, kbs), cache="bypass")
        data = await _get(key)
        if data is not None:
            return dict(data, cache="coalesced")
        result = await _compute(uid, q, k, mode, kbs)
        if not result.get("failed"):
            payload = json.dumps(
                {k: v for k, v in result.items() if k != "rank_profile"},
                ensure_ascii=False,
                separators=(",", ":"),
            )
            if len(payload.encode()) <= 192 * 1024:
                try:
                    await asyncio.wait_for(get_redis().set(key, payload, ex=_ttl), 0.4)
                    _remember(key, {k: v for k, v in result.items() if k != "rank_profile"})
                except Exception:
                    log.warning("retrieval cache write failed")
        return dict(result, cache="miss")
