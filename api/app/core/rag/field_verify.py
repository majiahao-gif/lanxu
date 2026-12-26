"""Treat unquoted mixed-script entity numbers as anchors for live citation checks."""

import re
from .answer_guard import decide, clean, connected
from .round2 import chain_citations


def anchored(q, docs):
    identifiers = set(re.findall(r"(?<![a-zA-Z0-9])\d{3,}[a-zA-Z]+\d+(?![a-zA-Z0-9])", q))
    if not identifiers:
        return q
    exact = set()
    for d in docs:
        for literal in re.findall(r"[《「【“]([^》」】”！？。]{2,48})[》」】”]", d["content"]):
            if literal in q and any(i in literal for i in identifiers):
                exact.add(literal)
    return q + " " + "".join("《" + k + "》" for k in sorted(exact or identifiers))


def guarded(q, raw, docs):
    query = anchored(q, docs)
    state = decide(query, raw, docs)
    verified = chain_citations(query, docs, state)
    if state["answered"] and not verified:
        return dict(
            text="资料不足。无法从原问题追溯到回答依据。", answered=False, cited=[], reason="orphan"
        )
    return dict(state, cited=verified)
