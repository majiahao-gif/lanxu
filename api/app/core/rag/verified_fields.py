"""Short answers require a connected proof. Unknown dates must not default to today's date."""

from __future__ import annotations
from datetime import date, datetime, timedelta
from collections import defaultdict
import calendar
import re

from app.core.rag import proof
from app.core.rag.answer_guard import clean


def extract_date(row, english=False):
    body = row["content"]
    stamp = row.get("event_date")
    if not stamp:
        m = re.search(
            r"(?:会话日期|记录日期|发言日期|session date|recorded on)\s*[:：]?\s*(\d{4}-\d\d-\d\d)",
            body,
            re.I,
        )
        if m:
            stamp = m[1]
    if not stamp:
        return None
    try:
        origin = date.fromisoformat(str(stamp)[:10])
    except ValueError:
        return None
    delta = re.search(
        r"(?<!大)(?:昨天|昨日|yesterday|前天|一周前|last week\b|(\d{1,3})\s*(?:天前|days? ago))",
        body,
        re.I,
    )
    if not delta:
        return None
    offset = (
        int(delta[1])
        if delta[1]
        else {"前天": 2, "一周前": 7, "last week": 7}.get(delta[0].lower(), 1)
    )
    try:
        day = origin - timedelta(days=offset)
    except OverflowError:
        return None
    return f"{day.day} {calendar.month_name[day.month]} {day.year}" if english else day.isoformat()


def answer(q, docs, *, clock=True, connected=True, validate=True):
    purpose = proof.intent(q)
    empty = "unknown" if re.search(r"\bwhen\b", q, re.I) else "资料不足"

    def miss(reason):
        return dict(text=empty, answered=False, cited=[], reason=reason, kind=purpose)

    if purpose == "other":
        return miss("unrecognized_field")
    if not docs:
        return miss("no_evidence")
    attrs = proof.attributes(q)
    rows = [r for r in docs if not proof.BAD.search(r["content"])]
    roots = [r for r in rows if proof.anchor_score(r, attrs) >= 0.9]
    if not roots and not attrs[0]:
        roots = rows
    if not roots:
        return miss("missing_subject_or_edition")
    proposals = defaultdict(list)

    def add(value, *path):
        if value:
            proposals[value.strip()].append(tuple(dict.fromkeys(x["chunk_id"] for x in path)))

    def finish(reason):
        if not proposals:
            return miss(reason)
        if len(proposals) > 1 and validate:
            return miss("contradictory_values")
        value = next(iter(proposals))
        refs = proposals[value][0]
        return dict(text=value, answered=True, cited=list(refs), reason="verified", kind=purpose)

    if purpose in ("framework", "budget"):
        regexp = (
            r"框架\s*(?:为|是|[:：])?\s*(" + proof.CODE + ")"
            if purpose == "framework"
            else r"预算\s*(?:为|是|[:：])?\s*([零一二三四五六七八九十百千万元亿\d.]+)"
        )
        for root in roots:
            for value in re.findall(regexp, root["content"]):
                add(value, root)
        return finish("field_missing")
    if purpose in ("past", "change"):
        cutoff = proof.MONTH.search(q)
        day = int(cutoff[1]) * 12 + int(cutoff[2]) if cutoff and purpose == "past" else 999999
        intentions = []
        exclusions = []
        for root in roots:
            body = root["content"]
            stamp = proof.MONTH.search(body)
            t = (int(stamp[1]) * 12 + int(stamp[2])) if stamp else None
            if t is None and root.get("event_date"):
                moment = date.fromisoformat(root["event_date"])
                t = moment.year * 12 + moment.month
            if purpose == "past" and (t is None or t > day):
                continue

            def span(regex):
                return re.search(regex + r"\s*([^；。！\n，、]{1,42})", body)

            early = span(r"(?:想做|打算(?:做)?|希望(?:做)?|考虑做|初步意向为)")
            late = span(r"(?:排除|放弃|不再考虑|否决|不再接受)")
            if early:
                intentions.append((t or 0, early[1], root))
            if late:
                exclusions.append((t or 0, late[1], root))
        if purpose == "past":
            if not intentions:
                return miss("no_prior_intent")
            for t, value, d in intentions:
                if t == max(r[0] for r in intentions):
                    add(value, d)
        else:
            if not exclusions:
                return miss("no_explicit_correction")
            for t, value, d in exclusions:
                if t != max(x[0] for x in exclusions):
                    continue
                prior = [it for it in intentions if it[0] < t or not t or not it[0]]
                if not prior and re.search("演变|如何变化|先后|两次|改变", q):
                    continue
                if prior:
                    add(value, max(prior, key=lambda a: a[0])[2], d)
                else:
                    add(value, d)
        return finish("missing_intent_history")
    if purpose == "relative":
        if not clock:
            return miss("clock_disabled")
        english = bool(re.search("[A-Za-z]{3,}", q) and not re.search("[\u3400-\u9fff]", q))
        if english:
            from app.core.rag.evidence import terms

            exclude = {
                "went",
                "when",
                "date",
                "did",
                "go",
                "yesterday",
                "the",
                "was",
                "that",
                "where",
                "join",
            }
            subject = set(v.casefold() for v in attrs[0])
            relevant = set(terms(q)) - exclude - subject
            # In English questions, a shared speaker or topic does not identify a particular event.
            overlap = lambda d: len(relevant & set(terms(d["content"])))
            maximum = max(map(overlap, roots), default=0)
            roots = [r for r in roots if overlap(r) == maximum]
        for root in roots:
            if (
                english
                and relevant
                and len(relevant & set(terms(root["content"]))) < min(2, len(relevant))
            ):
                continue
            if not english:
                event = re.search(r"([\u3400-\u9fff]{2}(?:联席会|例会|研讨会|大会))", q)
                if event and event[1] not in root["content"]:
                    continue
            add(extract_date(root, english), root)
        return finish("no_attested_clock_or_event")
    for root in roots:
        first = proof.roles(root)
        if purpose == "revision":
            if "study" not in first:
                continue
            for key in sorted(proof.tokens(root["content"])):
                joins = [r for r in rows if not connected or key in proof.tokens(r["content"])]
                limitations = [
                    r
                    for r in joins
                    if "limit" in proof.roles(r) and r["source_id"] == root["source_id"]
                ]
                for limit in limitations:
                    for r in joins:
                        m = re.search(
                            r"版本(?:号)?\s*(?:[:：为是])?\s*(" + proof.CODE + ")", r["content"]
                        )
                        if m and re.search("修正|修订|更正|更新|解决", r["content"]):
                            add(m[1], root, limit, r)
        elif purpose in ("owner", "repair"):
            if "device" not in first:
                continue
            for key in sorted(proof.tokens(root["content"])):
                for relay in rows:
                    mid = proof.tokens(relay["content"])
                    if connected and key not in mid:
                        continue
                    if "owner" not in proof.roles(relay):
                        continue
                    for owner in sorted(mid - {key}):
                        if purpose == "owner":
                            add(owner, root, relay)
                            continue
                        for final in rows:
                            if connected and owner not in proof.tokens(final["content"]):
                                continue
                            for value in re.findall(
                                r"(?:修复编号|修复号|工单号|补丁号)\s*(?:是|为|[:：])?\s*("
                                + proof.CODE
                                + ")",
                                final["content"],
                            ):
                                add(value, root, relay, final)
    return finish("missing_bridge_or_terminal")
