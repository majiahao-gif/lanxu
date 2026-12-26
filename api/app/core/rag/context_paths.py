"""Conjunctive date/name matching and local relation propagation. No static entity graph."""

from __future__ import annotations
import re, math, asyncio, time
from dataclasses import dataclass, asdict
from app.core.rag import chain_rank as base
from app.core.rag import evidence as ev

YEAR = re.compile(r"(?:19|20)\d{2}年?")
DATE = re.compile(r"(?:19|20)\d{2}年?(?:春季|夏季|秋季|冬季|\d{1,2}月)?")
TOKEN = re.compile(r"[A-Za-z]{1,15}[-_]?\d{2,}")
ORG = re.compile(
    r"[\u3400-\u9fff]{3,8}(?:中心|学院|总局|工作室|检验所|站|所|部|科|队|组|院|处|室)(?=的|提交|经办|负责|」|】|。|，|$)"
)
ROLE = [
    r"登记|索引|使用|移交|挂接|编号簿|存档|注册",
    r"负责|归属|接收|转交|经办|哪个|承办|责任|团队|机构|办理",
    r"回执|证明|签发|编号|代码|结案|批复|底单|处理单|处置|工单|凭据|修复号",
    r"限制|局限|方法|方案|适用|评估|路线|缺陷",
    r"修订|修正|复测|措施|改动|加测|后续",
    r"会议|前后|最终|意见|最初|偏好|替代|否定|后来|排除",
]
NEG = re.compile("未经|作废|草案|尚未|不适用|旧版|无效|失效|已撤销|已被取代")


@dataclass(frozen=True)
class Recipe:
    anchor: float = 1.0
    path: float = 1.0
    second: float = 0.9
    neural: float = 0.55
    lexical: float = 0.4
    sibling: float = 0.25
    role: float = 0.5
    version: float = 0.6
    novel: float = 0.2

    def __post_init__(self):
        if not all(
            type(x) in (int, float) and math.isfinite(x) and 0 <= x <= 3
            for x in asdict(self).values()
        ):
            raise ValueError("invalid path policy")

    def vector(self):
        return tuple(asdict(self).values())


def roles(txt):
    return {i for i, x in enumerate(ROLE) if re.search(x, txt)}


def orgs(txt):
    found = set()
    for m in ORG.finditer(txt):
        piece = re.split("办理|转交给|负责|交给|由|是|转至|关于|来自", m[0])[-1]
        if len(piece) >= 3:
            found.add(piece)
    return found


def facets(q, txt):
    name = base._PHRASE.findall(q)
    y = DATE.findall(q)
    labels = set(base.grams(q))
    terms = set(ev.terms(q))
    terms = {w for w in terms if len(w) >= 2 and not w.isdigit() and not base._COMMON.search(w)}
    relevance = sum(w in txt for w in terms) / max(1, len(terms))
    if name:
        entity = sum(w in txt for w in name) / len(name)
    elif labels:
        entity = min(1, sum(w in txt for w in labels) / 2)
    else:
        entity = relevance
    context = 0.0
    # Never infer chronology from ingestion order.
    if y and YEAR.search(txt):
        context = 1 if all(d in txt for d in y) else -1
    if NEG.search(txt):
        context -= 1
    score = 0.54 * entity + 0.46 * relevance
    if y:
        score *= 1.25 if context > 0 else 0.22 if context < 0 else 0.68
    return min(1, score), context


def features(q, docs):
    texts = [d["content"][:1400] for d in docs]
    evidence = [set(TOKEN.findall(t)) | orgs(t) | set(base._PHRASE.findall(t)) for t in texts]
    wanted = roles(q)
    seen = [roles(t + " " + d.get("doc_name", "")) for d, t in zip(docs, texts)]
    direct = [facets(q, t) for t in texts]
    scores = [a for a, _ in direct]
    # Per-query rarity is computed only from scoped candidates.
    counts = {k: sum(k in t for t in texts) for keys in evidence for k in keys if k not in q}
    graph = [{} for _ in docs]
    for i, keys in enumerate(evidence):
        for k in keys:
            if k not in counts or counts[k] > 6:
                continue
            for j, t in enumerate(texts):
                if i == j or k not in t:
                    continue
                score = min(1, 3 / counts[k]) * (1 if TOKEN.fullmatch(k) else 0.95)
                graph[i][j] = graph[j][i] = max(score, graph[i].get(j, 0.0))
    result = []
    for i, d in enumerate(docs):
        a, v = direct[i]
        first = max((scores[j] * weight for j, weight in graph[i].items()), default=0.0)
        second = max(
            (scores[k] * w * z for j, w in graph[i].items() for k, z in graph[j].items() if k != i),
            default=0.0,
        )
        sibling = max(
            (scores[j] for j, y in enumerate(docs) if j != i and y["source_id"] == d["source_id"]),
            default=0.0,
        )
        request = seen[i] & wanted
        rel = len(request) / max(1, len(wanted))
        factor = 0.35 + 0.65 * max(a, first, second, sibling)
        neural = 1 / (1 + math.exp(-d.get("logit", 0.0) / 2))
        lex = d["base"].get("lexical", 0.0) * 0.7 + d["base"].get("dense", 0.0) * 0.3
        result.append(
            dict(
                vector=(
                    a,
                    first,
                    second,
                    neural * factor,
                    lex * factor,
                    sibling,
                    rel * factor,
                    v * max(0.15, a),
                ),
                slots=request,
            )
        )
    return result


async def gather(provider, q, rank, timeout):
    """Use exact identifiers of scoped seeds and exact organisation strings for the second join."""
    since = time.perf_counter()
    candidates = []
    log = []
    visited = set()
    used = set()
    errors = []
    ms = 0.0
    estimated = 0
    stop = "candidate_limit"

    async def fetch(text, limit, dense=False):
        try:
            return await provider.fetch(text, limit, visited, dense)
        except (PermissionError, asyncio.CancelledError):
            raise
        except Exception as e:
            errors.append(("dense" if dense else "lexical") + "_" + type(e).__name__)
            return []

    try:
        async with asyncio.timeout(timeout):
            for hop, n in enumerate((12, 8, 4)):
                if not hop:
                    lex = await fetch(q, 24)
                    vec = await fetch(q, 24, True)
                    left = {x["chunk_id"]: 8 / (8 + i) for i, x in enumerate(lex)}
                    right = {x["chunk_id"]: 8 / (8 + i) for i, x in enumerate(vec)}
                    merged = ev.fuse(lex, vec)
                    batch = sorted(
                        merged,
                        key=lambda d: -(facets(q, d["content"][:1400])[0] + min(1, 7 * d["score"])),
                    )
                else:
                    terms = {}
                    for d in candidates:
                        raw = d["content"][:700]
                        anchor = max(facets(q, raw)[0], d.get("signal", 0.0) * 0.98)
                        for k in sorted(orgs(raw) | set(TOKEN.findall(raw)) | base.clues(raw)):
                            if k in q or k in used or len(k) < 3:
                                continue
                            value = (
                                anchor
                                + 0.15 * bool(TOKEN.fullmatch(k))
                                + 0.2 * int(d["hop"] == hop - 1)
                            )
                            if k not in terms or value > terms[k][0]:
                                terms[k] = (value, d["chunk_id"], anchor)
                    batch = []
                    for k in sorted(terms, key=lambda w: -terms[w][0])[:6]:
                        used.add(k)
                        related = await fetch(k, 8)
                        for d in related:
                            if k not in d["content"]:
                                continue
                            batch.append(
                                dict(
                                    d,
                                    via=k,
                                    parent_evidence=terms[k][1],
                                    signal=terms[k][2],
                                    channels=dict(bm25=d["score"]),
                                )
                            )
                    batch.sort(
                        key=lambda d: -(d["signal"] + 0.06 * len(roles(q) & roles(d["content"])))
                    )
                added = []
                for d in batch:
                    cid = d["chunk_id"]
                    if cid in visited:
                        continue
                    size = len(ev.terms(q)) + len(ev.terms(d["content"]))
                    if estimated + size > 16000:
                        stop = "token_limit"
                        break
                    estimated += size
                    visited.add(cid)
                    added.append(cid)
                    candidates.append(
                        dict(
                            d,
                            hop=hop,
                            base=dict(lexical=left.get(cid, 0.0), dense=right.get(cid, 0.0)),
                            scope=d.get("kb_id"),
                            version=d.get("version") or ev.digest(d["content"]),
                            position=d.get("position") or cid,
                            retrieval_score=d["score"],
                        )
                    )
                    if len(added) == n:
                        break
                if added:
                    log.append(dict(hop=hop, added=added, selected=[]))
                if stop == "token_limit" or not added:
                    if not added:
                        stop = "no_new_evidence"
                    break
            search = time.perf_counter()
            if candidates and rank:
                try:
                    values = await rank(q, candidates)
                    if len(values) != len(candidates) or not all(math.isfinite(x) for x in values):
                        raise ValueError("rank")
                    for d, v in zip(candidates, values):
                        d["logit"] = float(v)
                except (PermissionError, asyncio.CancelledError):
                    raise
                except Exception as exc:
                    errors.append("rank_" + type(exc).__name__)
            ms = 1000 * (time.perf_counter() - search)
    except TimeoutError:
        errors.append("deadline")
        stop = "timeout"
    return candidates, dict(
        rounds=log,
        token_estimate=estimated,
        stop=stop,
        failed=errors,
        candidates=len(visited),
        scored=sum("logit" in d for d in candidates),
        truncated=any(len(d["content"]) > 700 for d in candidates),
        search_ms=1000 * (time.perf_counter() - since) - ms,
        score_ms=ms,
    )


async def retrieve(provider, q, rank, recipe=Recipe(), k=5, timeout=10):
    start = time.perf_counter()
    candidates, trace = await gather(provider, q, rank, timeout)
    f = features(q, candidates)
    chosen = base.choose(candidates, f, recipe, k)
    for entry in trace["rounds"]:
        entry["selected"] = [d["chunk_id"] for d in chosen if d["hop"] == entry["hop"]]
    trace.update(
        ms=1000 * (time.perf_counter() - start),
        missing=sorted(
            set(ev.ASPECT.findall(q))
            - set(ev.ASPECT.findall(" ".join(d["content"] for d in chosen)))
        ),
    )
    return dict(
        documents=chosen,
        mode="context_paths",
        trace=trace,
        failed=trace["failed"],
        complete=bool(chosen)
        and not trace["failed"]
        and not trace["missing"]
        and trace["stop"] != "token_limit",
    )
