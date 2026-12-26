"""Stable, content-only router. No IDs, labels or corpus names in the routing policy."""

from __future__ import annotations
import re
from app.core.rag.context_paths import DATE

MOTIFS = ("document", "history", "final", "handoff", "lookup")
EXPERTS = ("paths", "time_paths", "paths_rsi", "time_rsi")


def motif(q):
    if re.search("限制|修正|局限|后续|方法|方案|技术路线|缺陷|复测", q):
        return "document"
    if re.search("曾经|早期|最新|否决|会议|偏好|先后|以前|初步|排除|变更", q):
        return "history"
    if re.search("出具|开出|签发|提交|办结|修复|故障|处理后|代码|凭据", q) and re.search(
        "单位|交接|机构|部门|移交|负责|人员|处理|经办", q
    ):
        return "final"
    if re.search("经办|接收|负责|承担|承办|接手|哪家|所属|哪个|转交", q):
        return "handoff"
    return "lookup"


def selector(q):
    return ("dated" if DATE.search(q) else "other") + "-" + motif(q)


KEYS = tuple(prefix + "-" + k for prefix in ("dated", "other") for k in MOTIFS)


def route(q, config):
    if set(config) != set(KEYS) or any(v not in EXPERTS for v in config.values()):
        raise ValueError("only the fixed allowlist of read-only retrieval policies is permitted")
    return config[selector(q)]


def manual(q):
    mode = selector(q)
    if mode == "dated-final":
        return "time_rsi"
    return "time_paths" if mode.startswith("dated") else "paths"
