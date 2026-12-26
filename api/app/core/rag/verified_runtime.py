"""Opt-in proof policies, selected before the third-round holdouts. No production file loader."""

from __future__ import annotations
import os
from . import proof, repair_search, scoped_fields

MODES = ("verify", "verify_rsi", "verify_versions", "verify_versions_rsi")
WEIGHTS = {
    "regular": {
        "plain": [0.5, 1.5, 1.0, 0.8, 1.0, 1.0],
        "number": [0.5, 1.5, 1.3491, 0.8, 1.0621, 0.8139],
        "study": [0.5, 1.5, 1.1235, 0.8, 0.9103, 0.9567],
        "clock": [0.5, 1.5, 1.0765, 0.8, 1.0593, 0.9104],
        "opinion": [0.5, 1.5, 1.0972, 0.8, 1.068, 1.0247],
    },
    "competing": {
        "plain": [0.5, 1.5, 1.0, 0.8, 1.0, 1.0],
        "number": [0.5, 1.5, 1.0791, 0.8, 0.9575, 1.0709],
        "study": [0.5, 1.5, 1.184, 0.8, 0.8773, 1.161],
        "clock": [0.5, 1.5, 1.0544, 0.8, 1.1654, 1.0494],
        "opinion": [0.5, 1.5, 1.0668, 0.8, 1.0019, 1.0577],
    },
}


def selected(q):
    for prefix, mode in (
        ("核验实验", "verify_rsi"),
        ("证据核验", "verify"),
        ("版本核验", "verify_versions"),
        ("版本核验实验", "verify_versions_rsi"),
    ):
        if q.startswith(prefix + " ") or q.startswith(prefix + "："):
            return mode
    chosen = os.getenv("LAN_VERIFY_MODE", "")
    if chosen in MODES and proof.intent(q) != "other":
        return chosen
    return None


def preset(q, mode):
    if mode not in MODES:
        raise ValueError("invalid evidence verifier")
    panel = "competing" if mode.startswith("verify_versions") else "regular"
    if mode.endswith("_rsi"):
        return repair_search.Strategy(*WEIGHTS[panel][repair_search.family(q)])
    if panel == "competing":
        return repair_search.HUMANS["authority"]
    return None


def verify(q, docs):
    # District constraints identify the project record. A bridge, limitation
    # or receipt can describe coverage of an area without assigning ownership.
    anchors = proof.attributes(q)[0]
    evidence = []
    for d in docs:
        source = d["content"] + " " + (d.get("doc_name") or "")
        root = any(name.casefold() in source.casefold() for name in anchors)
        evidence.extend(scoped_fields.eligible_rows(q, [d], district=root))
    return repair_search.verify(q, evidence)


async def retrieve(engine, q, mode, k, timeout):
    cfg = preset(q, mode)
    if cfg is not None:
        result = await repair_search.retrieve(engine, q, engine.rank, timeout, min(k, 5), cfg)
    else:
        import time

        started = time.perf_counter()
        candidates, trace = await proof.gather(engine, q, engine.rank, timeout)
        hits = proof.order(candidates, proof.columns(q, candidates), proof.Recipe(), min(k, 5))
        for stage in trace["rounds"]:
            stage["selected"] = [h["chunk_id"] for h in hits if h["hop"] == stage["hop"]]
        trace.update(ms=1000 * (time.perf_counter() - started), missing=[])
        result = dict(
            mode="proof",
            documents=hits,
            trace=trace,
            failed=trace["failed"],
            complete=not trace["failed"] and trace["stop"] != "token_limit",
        )
    output = verify(q, result["documents"])
    if output["answered"] and not result["failed"]:
        result["complete"] = result["trace"].get("stop") != "token_limit"
        result["trace"]["missing"] = []
    if not output["answered"]:
        result["complete"] = False
        messages = {
            "contradictory_values": "同一范围存在多个答案，需核实有效记录",
            "missing_bridge_or_terminal": "缺少中间交接或最终凭据",
            "no_attested_clock_or_event": "缺少原会话日期或目标事件",
            "unrecognized_field": "目前仅核验明确的编号、版本、偏好和日期字段",
        }
        msg = messages.get(output["reason"], "缺少可核实的原文依据")
        result["trace"]["missing"] = [msg]
    if result["failed"]:
        output = dict(
            text="资料不足", answered=False, cited=[], reason="partial_search", kind=proof.intent(q)
        )
        result["trace"]["missing"] = ["检索通道未完整返回，请重试"]
    result["trace"]["answer_state"] = output["reason"]
    result["verified_field"] = output
    return result
