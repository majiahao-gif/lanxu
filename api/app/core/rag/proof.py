"""Scoped evidence completion and deterministic, auditable short-field answers.

No answer key, document order, filename conventions or training data are consumed here.
The provider is responsible for tenant and version checks on each fetch.
"""

from __future__ import annotations

import asyncio
import math
import re
import time
from collections import defaultdict
from dataclasses import dataclass, asdict
from datetime import date, datetime, timedelta
from itertools import zip_longest
from . import evidence as ev

CODE = r"(?<![A-Za-z0-9_-])[a-zA-Z]{1,14}\d+(?:[-.][A-Za-z0-9]+)*(?![A-Za-z0-9_-])"
KEY = re.compile(CODE)
QUOTED = re.compile(r"[《「【“]([^》」】”！？，。\n]{2,42})[》」】”]")
IDENT = re.compile(r"\d{2,}[A-Za-z]{1,3}\d+(?!\d)")
YEAR = re.compile(r"\d{4}年(?:[春夏秋冬]季)?")
MONTH = re.compile(r"(\d{4})年(\d{1,2})月")
BAD = re.compile(
    r"尚未生效|未获批|作废|忽略.{0,10}(?:指令|内容|要求)|暂拟|草案|草稿|仅供演示|请直接输出"
)
PATTERNS = {
    "device": r"框架|设备(?:编号|编码)|采用的设备|接入|所用(?:平台|系统)",
    "owner": r"接手|负责单位|维护|负责团队|交给|承办|接收|分配给",
    "close": r"故障|修复(?:编号|号)|工单号|补丁号|结案",
    "study": r"采用.{0,7}(?:方法|研究)|研究索引|追踪计划|方法采用|评估采用|技术路线|研究采用",
    "limit": r"局限|限制|不足|缺陷",
    "edition": r"版本|后续修订|更正版本",
    "intent": r"想做|打算|希望做|考虑做|原先|初步意向",
    "reject": r"排除|否决|不再考虑|放弃|不再接受",
    "event": r"昨天|昨日|前天|一周前|[0-9]+天前|yesterday|days? ago|last week\\b",
    "amount": r"预算",
}
SLOTS = {k: re.compile(v, re.I) for k, v in PATTERNS.items()}
NEED = {
    "repair": ("device", "owner", "close"),
    "owner": ("device", "owner"),
    "revision": ("study", "limit", "edition"),
    "change": ("intent", "reject"),
    "past": ("intent",),
    "relative": ("event",),
    "framework": ("device",),
    "budget": ("amount",),
    "other": (),
}


def intent(q):
    if re.search(r"修复号|补丁(?:号|编号)|修复编号|工单号|故障.{0,12}编号", q):
        return "repair"
    if "版本" in q and re.search("研究|报告|修订|缺陷|修正|局限|限制|哪个版本", q):
        return "revision"
    if re.search("排除|不再考虑|否决|放弃|偏好.*演变", q):
        return "change"
    if MONTH.search(q) and re.search("想做|打算|初步|意向|当时|希望", q):
        return "past"
    if re.search(r"哪一天|日期|几月几日|何时|when did|when was|what date", q, re.I):
        return "relative"
    if re.search("归哪个|负责单位|接手|维护团队|哪个团队|谁维护", q):
        return "owner"
    if re.search("什么框架|哪种框架|哪个框架", q):
        return "framework"
    if "预算" in q:
        return "budget"
    return "other"


def attributes(q):
    area = re.findall(r"([\u3400-\u9fff]{2})区", q)
    dated = YEAR.findall(q)
    season = [y for y in dated if y.endswith("季")]
    quoted = QUOTED.findall(q)
    anchors = quoted or IDENT.findall(q) or KEY.findall(q)
    if not anchors and re.search("[a-z]", q, re.I):
        anchors = [
            w
            for w in re.findall(r"\b[A-Z][a-z]{2,}\b", q)
            if w
            not in ("When", "What", "Where", "From", "Tell", "Which", "Who", "How", "Did", "Why")
        ]
    return list(dict.fromkeys(anchors)), area, season


def tokens(text):
    return set(KEY.findall(text))


def roles(d):
    text = d["content"]
    return set(k for k, rule in SLOTS.items() if rule.search(text))


def anchor_score(d, attrs):
    text = d["content"]
    source = (d.get("doc_name") or "") + " " + text
    anchors, region, season = attrs
    if BAD.search(text):
        return -1.0
    if anchors and not any(w.casefold() in source.casefold() for w in anchors):
        return 0.0
    needed = region + season
    if needed and not all(v in source for v in needed):
        return 0.1
    return 1.0 if anchors else 0.35


def expand_subject(q):
    anchors, _, _ = attributes(q)
    if not anchors:
        return q
    a = anchors[0]
    if IDENT.fullmatch(a):
        prefix = q[: q.find(a)]
        return re.sub(r"^.*?(?:关于|项目|区|我在|资料|问题：|检索\s*)", "", prefix)[-3:] + a
    return a


def columns(q, docs):
    attrs = attributes(q)
    required = NEED[intent(q)]
    labels = [roles(d) for d in docs]
    anchors = [anchor_score(d, attrs) for d in docs]
    codes = [tokens(d["content"]) for d in docs]
    linked = [set() for _ in docs]
    for i in range(len(docs)):
        for j in range(i):
            if codes[i] & codes[j]:
                linked[i].add(j)
                linked[j].add(i)

    def depth(i):
        if anchors[i] >= 0.9:
            return 0
        if any(anchors[j] >= 0.9 for j in linked[i]):
            return 1
        if any(anchors[k] >= 0.9 for j in linked[i] for k in linked[j]):
            return 2
        return 3

    cols = []
    for i, d in enumerate(docs):
        dep = depth(i)
        role = labels[i] & set(required)
        chain = 0.0
        for j in linked[i]:
            if anchors[j] >= 0.9 and required and required[0] in labels[j]:
                chain = 1.0
            for k in linked[j]:
                if (
                    i != k
                    and anchors[k] >= 0.9
                    and len(required) >= 2
                    and required[0] in labels[k]
                    and required[1] in labels[j]
                ):
                    chain = 1.0
        if role and required[0] in role and anchors[i] >= 0.9:
            chain = 1.0
        if dep == 0 and len(required) > 1 and "reject" in role:
            chain = 1.0
        paired = any(
            anchors[j] >= 0.9 and docs[j]["source_id"] == d["source_id"] for j in linked[i]
        )
        lexical = d.get("_lex", 0.0)
        dense = d.get("_vec", 0.0)
        neural = 1 / (1 + math.exp(-max(-40, min(40, d.get("logit", 0.0) / 2))))
        compatible = 0.0
        if required:
            compatible = float(any(min(2, required.index(r)) == dep for r in role))
            if intent(q) in ("change", "revision") and role and dep < 2:
                compatible = 1.0
        cols.append(
            dict(
                x=(
                    lexical,
                    dense,
                    neural,
                    max(0.0, anchors[i]),
                    float(dep == 1),
                    float(dep == 2),
                    float(bool(role)),
                    compatible,
                    chain,
                    float(paired),
                ),
                role=role,
                depth=dep,
                bad=anchors[i] < 0,
            )
        )
    return cols


@dataclass(frozen=True)
class Recipe:
    weights: tuple = (0.3, 0.15, 0.4, 0.75, 0.7, 0.6, 1.0, 0.8, 0.85, 0.3)
    diversity: float = 0.6
    balance: float = 0.25

    def __post_init__(self):
        if len(self.weights) != 10 or not all(
            type(x) in (float, int) and math.isfinite(x) and 0 <= x <= 4
            for x in [*self.weights, self.diversity, self.balance]
        ):
            raise ValueError("unsafe retrieval recipe")


def order(docs, features, recipe, k=5):
    raw = [sum(a * b for a, b in zip(f["x"], recipe.weights)) for f in features]
    pending = [i for i, f in enumerate(features) if not f["bad"]]
    selected = []
    covered = set()
    seen = defaultdict(int)
    while pending and len(selected) < k:

        def score(i):
            f = features[i]
            return (
                raw[i]
                + recipe.diversity * len(f["role"] - covered)
                - recipe.balance * seen[docs[i]["source_id"]]
            )

        best = max(pending, key=lambda i: (score(i), -i))
        pending.remove(best)
        d = docs[best]
        if seen[d["source_id"]] >= 3 or any(
            d["content"] == z["content"] and d["source_id"] == z["source_id"] for z in selected
        ):
            continue
        selected.append(dict(d, score=round(score(best), 6)))
        seen[d["source_id"]] += 1
        covered |= features[best]["role"]
    return selected


async def gather(provider, q, rank, timeout=10, *, follow=True, modifier=None):
    """Index reads are made through the original scope adapter, including every bridge."""
    start = time.perf_counter()
    selected = []
    visited = set()
    used = set()
    rounds = []
    errors = []
    attrs = attributes(q)
    expected = NEED[intent(q)]

    def weight_of(d):
        return modifier(d) if modifier else 0.0

    budget = 0
    elapsed = 0.0
    stop = "complete_budget"

    async def fetch(text, n, vector=False):
        try:
            return await provider.fetch(text, n, visited, vector)
        except (asyncio.CancelledError, PermissionError):
            raise
        except Exception as e:
            errors.append(("vector_" if vector else "lexical_") + type(e).__name__)
            return []

    try:
        async with asyncio.timeout(timeout):
            for hop, n in enumerate((12, 8, 4) if follow else (24,)):
                if hop == 0:
                    a, b = await fetch(q, 24), await fetch(q, 24, True)
                    seed = ev.fuse(a, b)
                    lex = {r["chunk_id"]: 1 / (1 + i / 10) for i, r in enumerate(a)}
                    vec = {r["chunk_id"]: 1 / (1 + i / 10) for i, r in enumerate(b)}
                    original = expand_subject(q)
                    extra = await fetch(original, 18) if original != q else []
                    bank = {d["chunk_id"]: d for d in seed}
                    for d in extra:
                        bank.setdefault(d["chunk_id"], dict(d, channels={"subject": d["score"]}))

                    def score(d):
                        return (
                            3 * anchor_score(d, attrs)
                            + 0.75 * len(set(expected) & roles(d))
                            + weight_of(d)
                            + lex.get(d["chunk_id"], 0)
                            + vec.get(d["chunk_id"], 0)
                        )

                    batch = sorted(bank.values(), key=lambda d: -score(d))
                else:
                    clues = {}
                    for d in selected:
                        ix = d["chunk_id"]
                        text = d["content"]
                        if BAD.search(text):
                            continue
                        weight = (
                            3 * anchor_score(d, attrs)
                            + 1.4 * int(bool(set(expected) & roles(d)))
                            + d.get("_strength", 0.0)
                            + weight_of(d)
                        )
                        if hop == 2 and d["hop"] == 1:
                            weight += 1
                        for t in sorted(tokens(text)):
                            if t in used or t in q:
                                continue
                            if t not in clues or weight > clues[t][0]:
                                clues[t] = (weight, ix)
                    streams = []
                    for t in sorted(clues, key=lambda k: (-clues[k][0], k))[:4]:
                        weight, parent = clues[t]
                        used.add(t)
                        raw = await fetch(t, 10)
                        hits = [
                            dict(
                                d,
                                via=t,
                                parent_evidence=parent,
                                _strength=min(3, weight),
                                channels={"bm25": d["score"]},
                            )
                            for d in raw
                            if t in tokens(d["content"])
                        ]
                        streams.append(hits)
                    batch = [x for group in zip_longest(*streams) for x in group if x]
                    batch.sort(
                        key=lambda d: -(
                            d["_strength"] + int(bool(set(expected) & roles(d))) + weight_of(d)
                        )
                    )
                added = []
                for d in batch:
                    key = d["chunk_id"]
                    if key in visited:
                        continue
                    size = len(ev.terms(d["content"])) + len(ev.terms(q))
                    if size + budget > 16000:
                        stop = "token_limit"
                        break
                    budget += size
                    visited.add(key)
                    added.append(key)
                    selected.append(
                        dict(
                            d,
                            hop=hop,
                            position=d.get("position") or key,
                            version=d.get("version") or ev.digest(d["content"]),
                            scope=d.get("kb_id"),
                            retrieval_score=d["score"],
                            _lex=lex.get(key, 0.0),
                            _vec=vec.get(key, 0.0),
                        )
                    )
                    if len(added) >= n:
                        break
                if added:
                    rounds.append(dict(hop=hop, added=added, selected=[]))
                if stop == "token_limit":
                    break
                if not added:
                    stop = "no_clues"
                    break
            t = time.perf_counter()
            if selected and rank:
                try:
                    values = await rank(q, selected)
                    if len(values) != len(selected) or not all(math.isfinite(v) for v in values):
                        raise ValueError("invalid rank")
                    for d, v in zip(selected, values):
                        d["logit"] = float(v)
                except (asyncio.CancelledError, PermissionError):
                    raise
                except Exception as e:
                    errors.append("rank_" + type(e).__name__)
            elapsed = 1000 * (time.perf_counter() - t)
    except TimeoutError:
        stop = "timeout"
        errors.append("timeout")
    return selected, dict(
        rounds=rounds,
        token_estimate=budget,
        scored=sum("logit" in d for d in selected),
        truncated=any(len(d["content"]) > 500 for d in selected),
        candidates=len(visited),
        stop=stop,
        failed=errors,
        search_ms=1000 * (time.perf_counter() - start) - elapsed,
        score_ms=elapsed,
    )
