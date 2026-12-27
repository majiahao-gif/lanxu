"""Reproduce the README's evidence chain without a model, index or database."""

from app.core.rag.repair_search import verify


def fragment(label: str, text: str) -> dict:
    return dict(source_id=label, chunk_id=label, doc_name=f"{label}.txt", content=text)


question = "《秋河试验》所用框架的负责人处理的故障修复编号是什么？"
project = fragment("项目", "项目《秋河试验》采用框架 NX128。")
handover = fragment("交接", "NX128 由团队 TM334 维护。")
ticket = fragment("票据", "TM334 记录故障，修复编号为 TX788。")
conflict = fragment("补录", "TM334 补丁号为 SE339。")


if __name__ == "__main__":
    for label, docs in [
        ("完整证据", [project, handover, ticket]),
        ("缺少交接", [project, ticket]),
        ("编号冲突", [project, handover, ticket, conflict]),
    ]:
        answer = verify(question, docs)
        print(label, answer["text"], answer["reason"])
        if answer["answered"]:
            index = {doc["chunk_id"]: doc for doc in docs}
            for key in answer["cited"]:
                source = index[key]
                print(f'  {source["doc_name"]} · {source["content"]}')
