"""Serving-only constraints added after the original evaluation was sealed."""

import re

from . import proof, repair_search

# A status must be a standalone tag. Do not suppress a report merely for
# mentioning a pending resolution somewhere in the body.
_STATUS = r"(?:有待|尚未|仍待|等待|待|未)(?:完成)?(?:表决|投票|批准|签批|审议)"
_PENDING = re.compile(
    r"(?:^|[。\n；])\s*" + _STATUS + r"\s*(?:[。\n；]|$)"
    r"|(?:【" + _STATUS + r"】|（" + _STATUS + r"）|\[" + _STATUS + r"\])"
)
_DISTRICT = re.compile(r"([\u3400-\u9fff]{2})区")


def outside_title(s):
    return proof.QUOTED.sub(" ", s)


def eligible_rows(q, docs, *, district=True, pending=True):
    required = set(_DISTRICT.findall(outside_title(q))) if district else set()
    result = []
    for d in docs:
        body = d["content"]
        if pending and _PENDING.search(body):
            continue
        if required:
            subject = outside_title(body + " " + (d.get("doc_name") or ""))
            explicit = set(_DISTRICT.findall(subject))
            if explicit and not required.issubset(explicit):
                continue
        result.append(d)
    return result


def verify(q, docs, **options):
    return repair_search.verify(q, eligible_rows(q, docs, **options))
