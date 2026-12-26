"""Validated static presets. Do not load experiment files into a live service."""

import os
from contextvars import ContextVar
from contextlib import contextmanager

_active = ContextVar("current_passages", default=None)


@contextmanager
def capture_context(destination):
    key = _active.set(destination)
    try:
        yield
    finally:
        _active.reset(key)


def capture(docs):
    target = _active.get()
    if target is not None:
        target[:] = docs[:5]


from app.core.rag import chain_rank, context_paths

MODES = ("paths", "paths_rsi", "time_paths", "time_rsi")
PRIMARY = chain_rank.Weights(
    lexical=0.47754,
    dense=0.25906,
    neural=0.5748,
    anchor=0.3316,
    adjacent=1.34333,
    two_step=0,
    sibling=0,
    slot=0.72333,
    novel=0.27787,
)
VERSION = context_paths.Recipe(
    anchor=0.01684,
    path=0.49883,
    second=1.31465,
    neural=0.05377,
    lexical=0.26907,
    sibling=0.34562,
    role=0.87201,
    version=0.26985,
    novel=1.30657,
)
MANUAL = context_paths.Recipe(0.5, 1.75, 1.55, 0.15, 0.1, 0.0, 1.45, 0.15, 0.45)


def chain_citations(q, docs, result):
    """Recover only edges supported by a shared literal, with an explicit root."""
    from .answer_guard import SUBJECT, _CODE
    import re

    if not result["answered"]:
        return []
    anchors = SUBJECT.findall(q) + re.findall(r"“([^”]{2,48})”", q) + _CODE.findall(q)
    if not anchors:
        return result["cited"]

    def literals(text):
        return set(_CODE.findall(text)) | chain_rank.clues(text) | context_paths.orgs(text)

    queue = [
        (i, [d["chunk_id"]]) for i, d in enumerate(docs) if any(a in d["content"] for a in anchors)
    ]
    edges = [literals(d["content"]) for d in docs]
    wanted = set(result["cited"])
    visited = set()
    output = []
    while queue:
        i, path = queue.pop(0)
        if i in visited:
            continue
        visited.add(i)
        if docs[i]["chunk_id"] in wanted:
            output += path
        if len(path) >= 3:
            continue
        for j, d in enumerate(docs):
            if j in visited:
                continue
            if any(t in d["content"] for t in edges[i]) or any(
                t in docs[i]["content"] for t in edges[j]
            ):
                queue.append((j, [*path, d["chunk_id"]]))
    return list(dict.fromkeys(output))


def policy(q, mode):
    if mode == "paths":
        return chain_rank.Weights()
    if mode == "paths_rsi":
        return chain_rank.apply_weights(q, PRIMARY)
    if mode == "time_paths":
        return MANUAL
    if mode == "time_rsi":
        return VERSION
    raise ValueError("unknown preset")


def configured(q):
    """Opt in per instance. User may explicitly choose a strategy for one request."""
    for prefix, mode in [
        ("路径检索", "paths"),
        ("时序检索", "time_paths"),
        ("实验路径", "paths_rsi"),
        ("实验时序", "time_rsi"),
    ]:
        if q.startswith(prefix):
            return mode
    mode = os.getenv("LAN_PATH_MODE", "")
    if mode not in MODES:
        return None
    from app.core.rag.evidence import linked

    return mode if linked(q) else None


async def retrieve(engine, q, mode, k, timeout):
    impl = context_paths if mode.startswith("time_") else chain_rank
    return await impl.retrieve(engine, q, engine.rank, policy(q, mode), k, timeout)
