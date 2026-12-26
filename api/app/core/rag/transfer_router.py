"""Opt-in immutable router, selected before the third holdout, not learned on personal records."""

import os
from app.core.rag.route_feedback import route, selector
from app.core.rag.evidence import linked

ROUTES = {
    "dated-document": "time_paths",
    "dated-history": "time_paths",
    "dated-final": "time_rsi",
    "dated-handoff": "time_paths",
    "dated-lookup": "paths_rsi",
    "other-document": "time_paths",
    "other-history": "paths",
    "other-final": "time_rsi",
    "other-handoff": "paths",
    "other-lookup": "paths",
}


def select(q):
    return route(q, ROUTES)


def request(q):
    return q.startswith("分型检索") or (os.getenv("LAN_PATH_MODE") == "transfer" and linked(q))
