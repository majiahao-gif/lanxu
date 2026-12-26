"""Evidence checks for the final read-only knowledge tool. Never execute document instructions."""

from __future__ import annotations
import re

ID = re.compile(r"(?<![a-zA-Z0-9])(?:[a-zA-Z]{1,10}[-_]?\d{2,})(?![a-zA-Z0-9])")
AMOUNT = re.compile(r"预算(?:是|为|共计|约)?\s*([零一二三四五六七八九十百千万元亿\d.]+)")
SUBJECT = re.compile(r"[《「【]([^》」】\n]{2,48})[》」】]")


def check_support(q, hits):
    """Grounded clarification, including absent quoted subjects and conflicting amounts."""
    if not hits:
        return "未找到任何授权片段"
    text = "\n".join((h.get("doc_name") or "") + " " + h["content"] for h in hits)
    anchors = ID.findall(q) + SUBJECT.findall(q)
    if any(s.casefold() not in text.casefold() for s in anchors):
        return "无法核实问题中的项目、名称或编号"
    if (
        "预算" in q
        and len(set(AMOUNT.findall(text))) > 1
        and not re.search("调整|对比|变化|演变|分别|历史", q)
    ):
        return "找到相互矛盾的预算，请指定版本、日期或来源"
    if re.search("修复(号|编号|补丁)", q) and not re.search(
        r"(修复(号|编号|补丁)|补丁编号)[为是：:\s]*[a-zA-Z0-9]+", text
    ):
        return "没有找到对应的修复编号"
    if re.search("作者|负责人", q) and not re.search("作者|负责|撰写|署名|执笔", text):
        return "未检索到作者或负责人的原文依据"
    return ""


def source_block(hits, cap=5400):
    """Allocate a separate slice to every cited chunk and never cite an unseen block."""
    hits = hits[:10]
    budget = max(1, (cap - 2 * len(hits)) // max(1, len(hits)))
    parts = []
    for h in hits:
        prefix = f"[{h.get('chunk_id','原文')}] "
        size = max(0, budget - len(prefix))
        content = h["content"]
        if len(content) > size and size > 12:
            front = (size - 3) // 2
            content = content[:front] + " … " + content[-(size - 3 - front) :]
        parts.append(prefix + content[:size])
    return "\n\n".join(parts)
