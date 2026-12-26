"""Bounded evidence path scoring. All reads use the supplied permission-checked provider."""

from __future__ import annotations
import asyncio
import math
import re
import time
from collections import Counter
from dataclasses import asdict, dataclass
from itertools import zip_longest

from app.core.rag import evidence as ev

_PHRASE = re.compile(r"[《「【“]([^》」】”！？。]{2,24})[》」】”]")
_CHINESE = re.compile(r"[\u3400-\u9fff]{3,}")
_IDENT = re.compile(r"[a-zA-Z][a-zA-Z_-]*\d{2,}|[A-Z]{2,}(?![a-z])")
_COMMON = re.compile(
    "如何|请问|哪一|什么|相关|研究|记录|内容|关联|为什么|分别|哪个|负责|目前|资料|编号|需要|问题|说明|请给|最新|使用|日期|这些|这个|根据|请用|其中|实验|方法|工作|关于|采用"
)
_ORG = re.compile(
    r"[\u3400-\u9fff]{2,8}(?:中心|小组|公司|部门|学院|实验室|团队|研究院|协会|办公室|室|组|处|队|所)"
)
_SLOTS = (
    "采用|所用|选用|挂接|方法|方案|路线",
    "局限|限制|不足|缺陷|问题|例外",
    "后续|修订|更正|复测|修正|调整|改动|补救",
    "承办|接收|签收|负责|处理|移交|交给|办理|经办",
    "编号|代码|单号|凭据|记录|登记",
    "以前|原先|最初|先后|初步|早期|打算",
    "纠正|后来|明确|排除|否决|最新|否定|变更",
    "何时|日期|时间|什么时候|年月日",
)
FEATURES = (
    "lexical",
    "dense",
    "neural",
    "anchor",
    "adjacent",
    "two_step",
    "sibling",
    "slot",
    "novel",
)


@dataclass(frozen=True)
class Weights:
    lexical: float = 0.45
    dense: float = 0.25
    neural: float = 0.55
    anchor: float = 0.85
    adjacent: float = 1.05
    two_step: float = 0.7
    sibling: float = 0.5
    slot: float = 0.35
    novel: float = 0.15

    def __post_init__(self):
        if any(
            type(x) not in (float, int) or not math.isfinite(x) or not 0 <= x <= 3
            for x in asdict(self).values()
        ):
            raise ValueError("coefficient outside bounded range")

    def vector(self):
        return tuple(asdict(self).values())


def route_weights(q):
    """A strong hand-written router used as a control as well as a deployable policy."""
    if re.search(
        "先后|早期|以前|之前|后来|变更|偏好|否决|排除|初衷|前后|历次", q
    ) and not re.search("限制|方法|局限|修订|报告", q):
        return Weights(0.6, 0.35, 1.3, 0.55, 0.25, 0.1, 0.2, 0.3, 0.08)
    return Weights()


def apply_weights(q, weights):
    # Keep the validated temporal expert for dated preferences unless the
    # candidate explicitly learns to outperform it on a new routing study.
    default = route_weights(q)
    return weights if default == Weights() else default


def grams(s):
    s = s[:900]
    return {
        v[i : i + 4]
        for v in _CHINESE.findall(s)
        for i in range(len(v) - 3)
        if not _COMMON.search(v[i : i + 4])
    }


def clues(s):
    """Literal terms only. Suffixes help recover the actual segment after '交给' etc."""
    items = set(_PHRASE.findall(s)) | set(_IDENT.findall(s))
    for m in _ORG.finditer(s):
        term = re.split(r"承办|交给|由|转给|归|至|转交|签收|是|给|为|向", m[0])[-1]
        if 3 <= len(term) <= 10:
            items.add(term)
        if len(term) > 4:
            items.add(term[-4:])
    return items


def slots(s):
    return {i for i, rule in enumerate(_SLOTS) if re.search(rule, s)}


def encode(q, rows):
    if not rows:
        return []
    quoted = set(_PHRASE.findall(q)) | set(_IDENT.findall(q))
    qgram = grams(q)
    texts = [(d.get("doc_name") or "") + " " + d["content"][:1800] for d in rows]
    words = [grams(t) | clues(t) for t in texts]
    counts = Counter(w for ws in words for w in ws)
    n = len(rows)
    relevance = []
    for txt, ws in zip(texts, words):
        hits = ws & qgram
        exact = any(x in txt for x in quoted)
        if quoted:
            relevance.append(float(exact))
        else:
            # A proper name typically yields two or more consecutive matching grams.
            relevance.append(
                min(1.0, sum(1 / math.sqrt(counts[w]) for w in hits if counts[w] <= 5) / 1.2)
            )
    evidence = [set(clues(s)) | {x for x in w if counts[x] <= 2} for s, w in zip(texts, words)]
    links = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i):
            common = (evidence[i] & evidence[j]) - qgram - quoted
            weight = max(
                (
                    min(1, 3 / counts[k])
                    * (
                        1.0
                        if _IDENT.fullmatch(k)
                        else 0.92
                        if _ORG.search(k) or len(k) >= 5
                        else 0.12
                    )
                    for k in common
                ),
                default=0.0,
            )
            if len(common) >= 2:
                weight = max(weight, 0.7)
            if relevance[i] and relevance[j]:
                weight = 0.0
            if weight > 0:
                links[i][j] = links[j][i] = weight
    scores = []
    requested = slots(q)
    if re.search("接手|哪一组|承接|机构|责任单位|谁|哪个部门", q):
        requested.add(3)
    if re.search("编号|代码|号码|凭据|单号|工单", q) and len(q) > 17:
        requested.add(3)
    candidate_slots = [slots(s) for s in texts]
    for i, d in enumerate(rows):
        lexical = d["base"].get("lexical", 0.0)
        dense = d["base"].get("dense", 0.0)
        neural = 1 / (1 + math.exp(-max(-40, min(40, d.get("logit", 0.0) / 2))))
        one = max((links[i][j] * relevance[j] for j in range(n)), default=0.0)
        two = max(
            (
                links[i][j] * links[j][k] * relevance[k]
                for j in range(n)
                if links[i][j]
                for k in range(n)
                if i != k and links[j][k]
            ),
            default=0.0,
        )
        sibling = max(
            (
                relevance[j]
                for j, r in enumerate(rows)
                if i != j and r["source_id"] == d["source_id"]
            ),
            default=0.0,
        )
        hits = requested & candidate_slots[i]
        focus = max(relevance[i], one, two, sibling)
        confidence = 0.23 + 0.77 * focus if max(relevance) >= 0.85 else 1.0
        # Keep direct matches. A connected supporting passage should not need to repeat the subject.
        peer = max(
            (links[i][j] * float(bool(candidate_slots[j] & requested)) for j in range(n)),
            default=0.0,
        )
        utility = min(1.0, (len(hits) + 0.4 * peer) / max(1, len(requested)))
        anchor = relevance[i] * (0.38 + 0.62 * max(utility, peer, neural))
        scores.append(
            dict(
                vector=(
                    lexical * confidence,
                    dense * confidence,
                    neural * confidence,
                    anchor,
                    one * (0.45 + 0.55 * max(peer, utility)),
                    two,
                    sibling,
                    utility * confidence,
                ),
                slots=hits,
            )
        )
    return scores


def choose(rows, features, weights, k):
    coeff = weights.vector()
    base = [sum(x * y for x, y in zip(f["vector"], coeff)) for f in features]
    order = sorted(range(len(rows)), key=lambda i: (-base[i], i))
    result = []
    seen = set()
    count = Counter()
    while order and len(result) < k:

        def utility(i):
            return base[i] + weights.novel * len(features[i]["slots"] - seen)

        i = max(order, key=utility)
        order.remove(i)
        d = rows[i]
        if count[d["source_id"]] >= 3:
            continue
        if any(r["source_id"] == d["source_id"] and r["content"] == d["content"] for r in result):
            continue
        result.append(dict(d, score=round(utility(i), 6)))
        seen.update(features[i]["slots"])
        count[d["source_id"]] += 1
    return result


async def gather(provider, q, rank, timeout=10):
    """The full query gets 14 of 24 slots. Only linked seeds can spend the remainder."""
    start = time.perf_counter()
    rounds = []
    failed = []
    visited = set()
    used = set(_PHRASE.findall(q)) | set(_IDENT.findall(q))
    querygrams = grams(q)
    candidates = []
    estimated = 0
    stop = "limit"
    search_seconds = 0.0
    score_seconds = 0.0

    async def fetch(term, n, dense=False):
        try:
            return await provider.fetch(term, n, visited, dense)
        except (PermissionError, asyncio.CancelledError):
            raise
        except Exception as exc:
            failed.append(("dense_" if dense else "lexical_") + type(exc).__name__)
            return []

    try:
        async with asyncio.timeout(timeout):
            for hop, size in enumerate((14, 6, 4)):
                started = time.perf_counter()
                if hop == 0:
                    a = await fetch(q, 24)
                    b = await fetch(q, 24, True)
                    lex = {x["chunk_id"]: 8 / (8 + i) for i, x in enumerate(a)}
                    dense = {x["chunk_id"]: 8 / (8 + i) for i, x in enumerate(b)}
                    # Reserve lexical matches for rare identifiers even if dense recall disagrees.
                    seed = ev.fuse(a, b)
                    fused = {x["chunk_id"]: x for x in seed}
                    group = [
                        fused[x["chunk_id"]]
                        for pair in zip_longest(a[:5], seed[:14])
                        for x in pair
                        if x
                    ]
                    for d in group:
                        d["base"] = {
                            "lexical": lex.get(d["chunk_id"], 0.0),
                            "dense": dense.get(d["chunk_id"], 0.0),
                        }
                else:
                    priorities = {}
                    for d in candidates:
                        txt = d["content"][:900]
                        explicit = _PHRASE.findall(q)
                        focus = (
                            any(t in txt for t in explicit)
                            if explicit
                            else len(grams(txt) & querygrams) >= 2
                        )
                        base = (
                            4 * focus
                            + 2.6 * int(d["hop"] == hop - 1)
                            + d["base"].get("lexical", 0)
                            + 0.2 * d["base"].get("dense", 0)
                        )
                        for t in sorted(clues(txt)):
                            if t in used or t in q or _COMMON.fullmatch(t):
                                continue
                            s = (
                                base
                                + int(bool(_IDENT.fullmatch(t)))
                                + 0.12 * min(6, len(t))
                                - 0.05 * math.log1p(provider.df(t.casefold()))
                            )
                            if t not in priorities or priorities[t][0] < s:
                                priorities[t] = (s, d["chunk_id"])
                    streams = []
                    for term in sorted(priorities, key=lambda k: (-priorities[k][0], k))[:5]:
                        used.add(term)
                        matches = await fetch(term, 4)
                        stream = [
                            dict(
                                m,
                                parent_evidence=priorities[term][1],
                                via=term,
                                base={
                                    "lexical": lex.get(m["chunk_id"], 0.0),
                                    "dense": dense.get(m["chunk_id"], 0.0),
                                },
                                channels={"bm25": m["score"]},
                            )
                            for m in matches
                            if term in m["content"]
                        ]
                        streams.append(stream)
                    group = [x for bundle in zip_longest(*streams) for x in bundle if x]
                search_seconds += time.perf_counter() - started
                added = []
                for row in group:
                    cid = row["chunk_id"]
                    if cid in visited:
                        continue
                    cost = max(1, len(ev.terms(row["content"])) + len(ev.terms(q)))
                    if estimated + cost > 16000:
                        stop = "token_limit"
                        break
                    estimated += cost
                    visited.add(cid)
                    added.append(
                        dict(
                            row,
                            position=row.get("position") or cid,
                            scope=row.get("kb_id"),
                            hop=hop,
                            version=row.get("version") or ev.digest(row["content"]),
                            retrieval_score=row.get("score"),
                        )
                    )
                    if len(added) >= size:
                        break
                if not added:
                    if stop != "token_limit":
                        stop = "no_clues"
                    break
                candidates.extend(added)
                rounds.append(dict(hop=hop, added=[x["chunk_id"] for x in added], selected=[]))
                if stop == "token_limit":
                    break
            if candidates and rank:
                t = time.perf_counter()
                try:
                    values = await rank(q, candidates)
                    if len(values) != len(candidates) or not all(math.isfinite(v) for v in values):
                        raise ValueError("bad rank")
                    for d, v in zip(candidates, values):
                        d["logit"] = float(v)
                except (PermissionError, asyncio.CancelledError):
                    raise
                except Exception as exc:
                    failed.append("rank_" + type(exc).__name__)
                score_seconds = time.perf_counter() - t
    except TimeoutError:
        stop = "timeout"
        failed.append("deadline")
    return candidates, dict(
        rounds=rounds,
        token_estimate=estimated,
        scored=sum("logit" in d for d in candidates),
        candidates=len(candidates),
        truncated=any(len(d["content"]) > 900 for d in candidates),
        failed=failed,
        stop=stop,
        search_ms=1000 * search_seconds,
        score_ms=1000 * score_seconds,
        ms=1000 * (time.perf_counter() - start),
    )


async def retrieve(provider, q, rank, weights=Weights(), k=5, timeout=10):
    start = time.perf_counter()
    docs, trace = await gather(provider, q, rank, timeout)
    features = encode(q, docs)
    hits = choose(docs, features, weights, k)
    for stage in trace["rounds"]:
        stage["selected"] = [x["chunk_id"] for x in hits if x["hop"] == stage["hop"]]
    trace["missing"] = sorted(
        set(ev.ASPECT.findall(q)) - set(ev.ASPECT.findall(" ".join(x["content"] for x in hits)))
    )
    trace["ms"] = 1000 * (time.perf_counter() - start)
    return dict(
        documents=hits,
        mode="paths",
        trace=trace,
        failed=trace["failed"],
        complete=bool(hits)
        and not trace["failed"]
        and not trace["missing"]
        and trace["stop"] != "token_limit",
    )
