"""Verify a connected evidence chain with two counterexamples, fully offline."""

from app.core.rag.repair_search import verify


def fragment(key: str, text: str) -> dict:
    return dict(source_id=key, chunk_id=key, doc_name="登记册", content=text)


question = "《晨光》故障修复编号是什么？"
project = fragment("项目", "《晨光》采用框架 TB119。")
handover = fragment("交接", "TB119 由团队 NM220 维护。")
ticket = fragment("工单", "NM220 修复编号为 FK771。")
conflict = fragment("补录", "NM220 补丁号为 SE339。")

if __name__ == "__main__":
    for label, docs in [
        ("完整证据", [project, handover, ticket]),
        ("缺少交接", [project, ticket]),
        ("编号冲突", [project, handover, ticket, conflict]),
    ]:
        answer = verify(question, docs)
        print(label, answer["text"] if answer["answered"] else "拒答")
