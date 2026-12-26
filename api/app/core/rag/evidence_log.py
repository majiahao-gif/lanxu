"""Bounded per-account experiment diagnostics; no question, quote, model output or raw session."""

import asyncio, hashlib, hmac, json, time, uuid
from app.db.redis import get_redis
from app.core.agent.tracing.span_recorder import get_recorder
from app.config import settings


def token(text):
    return hmac.new(settings.jwt_secret.encode(), str(text).encode(), hashlib.sha256).hexdigest()[
        :20
    ]


def diagnosis(tool, trace, kind=None, verified=False):
    if not tool:
        return "tool_skipped"
    if trace.get("failed"):
        return "channel_failure"
    if not trace.get("candidates"):
        return "recall_miss"
    if kind == "wrong_source":
        return "citation_mismatch"
    if kind == "outdated":
        return "memory_stale"
    if trace.get("missing"):
        return "missing_evidence"
    if kind == "incomplete":
        return "review_required"
    if verified:
        return "generation_error"
    return "unlabelled"


async def append(uid, result, source):
    trace = result.get("trace", {})
    rid = uuid.uuid4().hex
    entry = dict(
        id=rid,
        at=int(time.time()),
        category=result.get("mode", "auto"),
        tool=source,
        stop=trace.get("stop", "single_round"),
        cache=result.get("cache", "bypass"),
        rounds=[
            dict(
                round=r["hop"],
                added=[token(c) for c in r["added"]],
                selected=[token(c) for c in r["selected"]],
            )
            for r in trace.get("rounds", [])
        ],
        missing_count=len(trace.get("missing", [])),
        dropped=get_recorder().dropped,
        diagnosis=diagnosis(source, trace),
        **{
            k: trace.get(k)
            for k in (
                "search_ms",
                "score_ms",
                "token_estimate",
                "scored",
                "candidates",
                "truncated",
            )
        },
    )
    try:
        key = "lantrace:feedback:" + token(uid)
        async with get_redis().pipeline() as pipeline:
            pipeline.lpush(key, json.dumps(entry, separators=(",", ":"))).ltrim(key, 0, 127).expire(
                key, 7 * 86400
            )
            await asyncio.wait_for(pipeline.execute(), 0.3)
        result["evidence_id"] = rid
    except Exception:
        get_recorder().dropped += 1
    return result


async def lookup(uid, ref):
    if ref is None:
        return {}
    for line in await get_redis().lrange("lantrace:feedback:" + token(uid), 0, 127):
        r = json.loads(line)
        if r["id"] == ref:
            return r
    raise LookupError("missing trace")
