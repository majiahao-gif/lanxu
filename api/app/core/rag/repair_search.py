"""Proof-directed retrieval, with evidence quality features separated from the immutable answer rules."""

from __future__ import annotations
from dataclasses import dataclass, asdict
from functools import lru_cache
import math, re, time
from . import proof, verified_fields

FAMILIES = ("plain", "number", "study", "clock", "opinion")
FIELDS = ("semantic", "lineage", "status", "diverse", "ordering", "negative")
BOUNDS = ((0.0, 2.0), (0.0, 3.0), (0.0, 3.0), (0.0, 2.0), (0.0, 3.0), (0.0, 3.0))
POSITIVE = re.compile(
    r"现行|已批准|已签发|已通过|生效|有效|执行中|正式|已核准|采纳|完成审批|审批通过|批准|施行|签发执行"
)
NEGATIVE = re.compile(
    r"讨论|草案|仅供|模拟|旧档|撤销|作废|废止|待审|暂拟|撤回|样例|演练|存档|尚待|提议|研讨|旧期|过期|不再执行|失效|历史留样|已被.+替代|培训|演习|用例|表决中"
)


def family(q):
    intent = proof.intent(q)
    if intent in ("owner", "repair", "framework"):
        return "number"
    if intent == "revision":
        return "study"
    if intent == "relative":
        return "clock"
    if intent in ("change", "past"):
        return "opinion"
    return "plain"


@dataclass(frozen=True)
class Strategy:
    semantic: float = 0.5
    lineage: float = 1.5
    status: float = 1.0
    diverse: float = 0.8
    ordering: float = 1.0
    negative: float = 1.0

    def __post_init__(self):
        for v, (low, high) in zip(asdict(self).values(), BOUNDS, strict=True):
            if type(v) not in (int, float) or not math.isfinite(v) or not low <= v <= high:
                raise ValueError("policy bound")

    def vector(self):
        return tuple(asdict(self).values())

    def recipe(self):
        x = self.semantic
        return proof.Recipe(
            (0.38 * x, 0.31 * x, x, 1.15, 0.45, 0.25, 1.2, 0.8, self.lineage, 0.38),
            self.diverse,
            0.12,
        )

    def offset(self, d):
        t = d["content"]
        return self.status * bool(POSITIVE.search(t)) - self.negative * bool(NEGATIVE.search(t))


HUMANS = {
    "typed": Strategy(0.8, 1.0, 0, 0.65, 0, 0),
    "hand_join": Strategy(0.15, 2.2, 1.0, 1.25, 1.5, 1.8),
    "balanced": Strategy(1.0, 0.7, 1.6, 0.65, 1.2, 1.0),
    "authority": Strategy(0.25, 1.3, 2.45, 1.0, 1.8, 2.45),
    "neural_first": Strategy(1.9, 0.5, 0.9, 0.2, 0.6, 0.9),
}


def hand_router(q):
    m = family(q)
    return HUMANS[
        "hand_join" if m == "number" else "authority" if m in ("study", "opinion") else "balanced"
    ]


def eligible(doc):
    """Only a literal, active passage may be used for a deterministic field."""
    t = doc["content"]
    return not proof.BAD.search(t) and not NEGATIVE.search(t)


def rank(q, candidates, features, cfg, signal=None, limit=5):
    policy = cfg.recipe()
    scores = []
    for d, f in zip(candidates, features, strict=True):
        delta = cfg.offset(d) + (signal(d) if signal else 0.0)
        # Keep the calibration outside the field extraction layer.
        scores.append(dict(f, x=(*f["x"], delta)))
    weights = (*policy.weights, 1.0)
    base = [sum(i * j for i, j in zip(f["x"], weights)) for f in scores]
    pending = [i for i, f in enumerate(scores) if not f["bad"]]
    out = []
    seen = set()
    counts = {}
    while pending and len(out) < limit:

        def total(i):
            doc = candidates[i]
            return (
                base[i]
                + policy.diversity * len(scores[i]["role"] - seen)
                - policy.balance * counts.get(doc["source_id"], 0)
            )

        ix = max(pending, key=total)
        pending.remove(ix)
        d = candidates[ix]
        if counts.get(d["source_id"], 0) >= 3:
            continue
        out.append(dict(d, score=round(total(ix), 5)))
        counts[d["source_id"]] = counts.get(d["source_id"], 0) + 1
        seen |= scores[ix]["role"]
    return out


async def collect(provider, q, rank_fn, cfg, signal=None, timeout=10, follow=True):
    def modifier(d):
        return min(3.0, max(-3.0, cfg.ordering * (cfg.offset(d) + (signal(d) if signal else 0.0))))

    candidates, log = await proof.gather(
        provider, q, rank_fn, timeout, follow=follow, modifier=modifier
    )
    return candidates, proof.columns(q, candidates), log


def verify(q, docs, **options):
    # Never arbitrate two conflicting active records by a learned score.
    # Where no formal revision is present we keep ambiguity visible.
    rows = [d for d in docs if eligible(d)]
    if any(POSITIVE.search(d["content"]) for d in rows):
        rows = [
            d for d in rows if not re.search("上期|上版|前版|上轮|旧稿|往期|过往样本", d["content"])
        ]
    return verified_fields.answer(q, rows, **options)


async def retrieve(provider, q, rank_fn, timeout=10, k=5, cfg=None):
    start = time.perf_counter()
    cfg = cfg or hand_router(q)
    docs, features, trace = await collect(provider, q, rank_fn, cfg, timeout=timeout)
    chosen = rank(q, docs, features, cfg, limit=min(k, 5))
    answer = verify(q, chosen)
    missing = []
    if not answer["answered"]:
        missing.append(
            {
                "contradictory_values": "不同来源给出不同结果，请核对有效版本",
                "no_attested_clock_or_event": "缺少会话锚点日期或匹配的事件",
                "no_prior_intent": "缺少指定时点之前的明确表述",
                "missing_bridge_or_terminal": "缺少可核对的中间环节或末跳依据",
                "missing_subject_or_edition": "缺少匹配主体、地区或时间的原文",
            }.get(answer["reason"], "证据不足，请补充资料")
        )
    for r in trace["rounds"]:
        r["selected"] = [d["chunk_id"] for d in chosen if d["hop"] == r["hop"]]
    trace.update(
        missing=missing, ms=1000 * (time.perf_counter() - start), answer_state=answer["reason"]
    )
    ok = bool(answer["answered"] and not trace["failed"] and trace["stop"] != "token_limit")
    return dict(documents=chosen, trace=trace, mode="proof", failed=trace["failed"], complete=ok)
