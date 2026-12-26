"""Budgeted, query-time evidence retrieval. Providers must enforce scope before ranking."""

from __future__ import annotations

import asyncio
import hashlib
import itertools
import math
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, replace

IGNORE = set(
    "about after again also among and are been before between both can did does for from had has have his how its may not one she than that the their them then there these they this was were what when where which who whom will with would you your".split()
)
ZH_STOP = set(
    "什么 哪个 哪些 如何 为何 为什么 分别 是谁 是否 以及 请问 依据 目前 现在 之前 关于 之后 使用 这个 其中".split()
)
WORD = re.compile(r"[a-zA-Z0-9][\w.-]*[a-zA-Z0-9]|[a-zA-Z0-9]|[\u3400-\u9fff]+", re.ASCII)
BRIDGE = re.compile(
    r"[A-Z][a-z]+(?: [A-Z][a-z]+){1,3}|[A-Za-z][A-Za-z0-9_.-]*\d[\w.-]*|[A-Z]{2,}\w*|[《「【“]([^》」】”\n]{2,25})[》」】”]",
    re.ASCII,
)
LINK = re.compile(
    r"关联|以及|分别|演变|对比|跨文档|修正|变化|后来|局限|维护|故障|证据|原因|依据|导致|团队|经过|变更|纠正|前后|与.+的|从.+到|谁.+谁|whose|\b(?:and|both|which|who|of the)\b",
    re.I,
)
ASPECT = re.compile(
    "代号|框架|团队|维护|故障|修复|方法|结论|局限|修正|偏好|日期|负责人|版本|成本|时间|原因|地点|作者|影响|结果|预算|实验|算法|算子"
)


def terms(text):
    out = []
    for m in WORD.finditer(text.casefold()):
        w = m[0].strip(".-")
        if not w:
            continue
        if "\u3400" <= w[0] <= "\u9fff":
            out.extend(w[j : j + 2] for j in range(len(w) - 1) if w[j : j + 2] not in ZH_STOP)
        elif (len(w) > 1 or w.isdigit()) and w not in IGNORE:
            out.append(w)
    return out


def linked(q):
    return bool(LINK.search(q))


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()[:24]


@dataclass(frozen=True)
class Policy:
    limit: int = 30
    hops: int = 1
    width: int = 5
    k: int = 5
    per_source: int = 3
    context: int = 1600
    tokens: int = 16000
    timeout: float = 6.0
    dense: float = 1.15
    contextual: bool = True
    screen: bool = True
    early: bool = True
    doc_first: bool = False
    neural: bool = False
    seed_count: int = 4
    bridge: float = 1.0

    def __post_init__(self):
        if not (
            1 <= self.limit <= 100
            and 0 <= self.hops <= 2
            and 1 <= self.width <= 15
            and 1 <= self.k <= 20
            and 1 <= self.per_source <= 10
            and 0 <= self.context <= 4000
            and 1 <= self.tokens <= 64000
            and 0 < self.timeout <= 12
            and 0 <= self.dense <= 2
            and 1 <= self.seed_count <= 10
            and 0 <= self.bridge <= 3
        ):
            raise ValueError("invalid retrieval budget")


DEEP = Policy(limit=100, hops=2, width=15, k=10, tokens=48000, timeout=11, seed_count=8)


class Pool:
    """An in-memory BM25 index over an already authorized corpus, also used for distractor evaluation."""

    def __init__(self, docs, dense=None):
        self.docs = {d["chunk_id"]: d for d in docs}
        self.post = defaultdict(list)
        self.length = {}
        self.dense = dense
        for cid, d in self.docs.items():
            words = terms(d.get("doc_name", "") + " " + d["content"])
            self.length[cid] = len(words)
            for word, n in Counter(words).items():
                self.post[word].append((cid, n))
        self.avg = max(1, sum(self.length.values()) / max(1, len(self.docs)))

    def df(self, word):
        return len(self.post.get(word, ()))

    async def fetch(self, q, n, visited, vector=False):
        if vector:
            if self.dense is None:
                raise RuntimeError("missing vector channel")
            scores = self.dense(q)
        else:
            scores = Counter()
            for word in set(terms(q)):
                idf = math.log((len(self.docs) + 1) / (self.df(word) + 0.5))
                for cid, tf in self.post.get(word, ()):
                    scores[cid] += (
                        idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * self.length[cid] / self.avg))
                    )
        ids = sorted((cid for cid in scores if cid not in visited), key=lambda x: (-scores[x], x))
        return [dict(self.docs[c], score=float(scores[c])) for c in ids[:n]]


def fuse(lex, dense, weight=1.15, by_doc=False):
    acc = {}
    for channel, rows, w in (("bm25", lex, 1.0), ("bge", dense, weight)):
        seen = set()
        for pos, d in enumerate(rows, 1):
            k = d["source_id" if by_doc else "chunk_id"]
            if k in seen:
                continue
            seen.add(k)
            vote = w / (25 + pos)
            a = acc.setdefault(k, [0.0, 0.0, d, {}])
            a[0] += vote
            a[3][channel] = d.get("score", 0.0)
            if vote > a[1]:
                a[1:3] = [vote, d]
    return [
        dict(d, score=v, channels=c) for v, _, d, c in sorted(acc.values(), key=lambda a: -a[0])
    ]


def select(rows, p):
    counts = Counter()
    kept = []
    seen = defaultdict(list)
    for d in sorted(rows, key=lambda r: -r["score"]):
        sid = d["source_id"]
        if counts[sid] >= (1 if p.doc_first else p.per_source):
            continue
        t = set(terms(d["content"])) or {d["content"]}
        if any(len(t & u) / len(t | u) > 0.84 for u in seen[sid]):
            continue
        counts[sid] += 1
        seen[sid].append(t)
        kept.append(d)
        if len(kept) >= p.k:
            break
    return kept


def activate(q, seeds, used, p, provider):
    choices = {}
    for i, d in enumerate(seeds[: p.seed_count]):
        text = d["content"][:1200]
        explicit = {m[1] or m[0] for m in BRIDGE.finditer(text)}
        words = Counter(terms(text))
        for term in sorted(set(words) | explicit):
            key = term.casefold()
            if key in used or key in q.casefold() or len(key) < 2:
                continue
            freq = provider.df(key)
            if (
                p.screen
                and term not in explicit
                and (
                    key.isdigit()
                    and len(key) != 4
                    or re.search(r"[的了和是在有及就于为与把]", key)
                    or freq > max(6, len(getattr(provider, "docs", ())) * 0.35)
                )
            ):
                continue
            utility = (1 + min(2, max(0, d["score"]))) / (1 + i * 0.3)
            if p.screen:
                utility *= (
                    (6 if term in explicit else 1)
                    * (1 + math.log1p(words[term]))
                    / (1 + math.log1p(freq))
                )
                if freq >= 2:
                    utility *= 2
            if key not in choices or choices[key][0] < utility:
                choices[key] = (utility, term, d["chunk_id"])
    return sorted(choices.values(), key=lambda t: (-t[0], t[1]))[: p.width]


async def retrieve(provider, q, p=Policy(), mode="F", rank=None):
    """F never requests vectors. G uses fragment RRF. D preserves document fusion."""
    start = time.monotonic()
    end = start + p.timeout
    visited = set()
    used = set(terms(q))
    rows = []
    selected = []
    log = []
    errors = []
    meta = dict(
        scored=0,
        token_estimate=0,
        truncated=False,
        search_ms=0.0,
        score_ms=0.0,
        rounds=log,
        failed=errors,
    )
    reason = "hop_limit"
    qwords = set(terms(q))
    facets = set(ASPECT.findall(q))

    async def fetch(text, n, vector=False):
        try:
            async with asyncio.timeout(max(0, end - time.monotonic())):
                return await provider.fetch(text, n, visited, vector)
        except (PermissionError, asyncio.CancelledError):
            raise
        except Exception as exc:
            errors.append(("dense" if vector else "lexical") + "_" + type(exc).__name__)
            return []

    for hop in range(p.hops + 1):
        if time.monotonic() >= end:
            reason = "timeout"
            break
        remaining = p.limit - len(visited)
        if remaining < 1:
            reason = "candidate_limit"
            break
        t = time.monotonic()
        n = max(1, remaining // (p.hops + 1 - hop))
        if not hop:
            depth = max(32, n) if mode in ("C", "D") and p.doc_first else n
            lex = await fetch(q, depth) if mode != "B" else []
            dense = await fetch(q, depth, True) if mode in ("B", "C", "D", "G") else []
            if mode in ("C", "D") and p.doc_first:
                # ES collapse retains only the first lexical passage per source.
                first = {}
                for d in lex:
                    first.setdefault(d["source_id"], d)
                lex = list(first.values())
            batch = fuse(lex, dense, p.dense, p.doc_first or mode == "D")[:n]
        else:
            keys = activate(q, selected, used, p, provider)
            if not keys:
                reason = "no_clues"
                break
            streams = []
            for _, term, parent in keys:
                used.add(term.casefold())
                matches = await fetch(term, min(n, 5))
                streams.append(
                    [
                        dict(d, via=term, parent_evidence=parent, channels={"bm25": d["score"]})
                        for d in matches
                    ]
                )
                if time.monotonic() >= end:
                    break
            batch = [d for group in itertools.zip_longest(*streams) for d in group if d]
        meta["search_ms"] += (time.monotonic() - t) * 1000
        added = []
        for d in batch:
            cid = d["chunk_id"]
            if cid in visited:
                continue
            estimate = max(1, len(terms(d["content"])) + len(qwords))
            if meta["token_estimate"] + estimate > p.tokens:
                reason = "token_limit"
                break
            meta["token_estimate"] += estimate
            visited.add(cid)
            item = dict(
                d,
                hop=hop,
                position=d.get("position") or cid,
                version=d.get("version") or digest(d["content"]),
                scope=d.get("kb_id"),
                retrieval_score=d["score"],
            )
            added.append(item)
            if len(added) >= n:
                break
        if not added:
            if reason != "token_limit":
                reason = "no_new_evidence"
            break
        t = time.monotonic()
        if mode not in ("A", "B", "C"):
            if p.neural and rank:
                try:
                    async with asyncio.timeout(max(0.001, end - time.monotonic())):
                        pred = await rank(q, added)
                    if len(pred) != len(added) or not all(math.isfinite(v) for v in pred):
                        raise ValueError()
                    for d, v in zip(added, pred):
                        d["logit"] = v
                except Exception as exc:
                    errors.append("rank_" + type(exc).__name__)
            context = (
                "\n".join(d["content"] for d in (selected or added[:1])) if p.contextual else ""
            )
            meta["truncated"] |= len(context) > p.context
            context = context[: p.context]
            ctx = set(terms(context))
            covered = set(ASPECT.findall(context))
            for j, d in enumerate(added):
                text = d["content"]
                words = set(terms(text + " " + (d.get("doc_name") or "")))
                overlap = len(qwords & words) / max(1, len(qwords))
                missing = len((facets - covered) & set(ASPECT.findall(text))) if p.contextual else 0
                novelty = len(words - ctx) / max(1, len(words))
                link = len((words & ctx) - qwords)
                gain = (0.35 * min(link, 2) * novelty + 0.6 * missing) if p.contextual else 0
                base = 1 / (j + 1) + overlap
                if "logit" in d:
                    base = 2 / (1 + math.exp(-max(-40, d["logit"])))
                d["score"] = base + p.bridge * (gain + (0.32 if hop and link else 0))
                d["context_gain"] = gain
                meta["scored"] += 1
        rows.extend(added)
        before = {d["chunk_id"] for d in selected}
        selected = select(rows, p)
        meta["score_ms"] += (time.monotonic() - t) * 1000
        log.append(
            dict(
                hop=hop,
                added=[d["chunk_id"] for d in added],
                selected=[d["chunk_id"] for d in selected],
            )
        )
        if reason == "token_limit":
            break
        if time.monotonic() > end:
            reason = "timeout"
            break
        if (
            p.early
            and len(facets) >= 2
            and facets <= set(ASPECT.findall(" ".join(d["content"] for d in selected)))
        ):
            reason = "aspects_present"
            break
        if p.early and hop and not set(log[-1]["selected"]) - before:
            reason = "low_gain"
            break
    missing = sorted(facets - set(ASPECT.findall(" ".join(d["content"] for d in selected))))
    meta.update(
        stop=reason, missing=missing, candidates=len(visited), ms=1000 * (time.monotonic() - start)
    )
    return dict(
        documents=selected,
        mode=mode,
        failed=errors,
        trace=meta,
        complete=bool(selected) and not (missing or errors or reason in ("timeout", "token_limit")),
    )
