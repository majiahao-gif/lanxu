"""知识库检索工具：检索文档/图片片段并收集引用。"""
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.core.agent.tools.base import ToolBuildContext, ToolSpec, register_tool

KEY = "knowledge_search"


class _QueryInput(BaseModel):
    query: str = Field(..., description="检索的问题或关键词")


async def _build(ctx: ToolBuildContext) -> StructuredTool:
    session = ctx.session
    user_id = ctx.user_id
    citations = ctx.citations
    stats_holder = ctx.stats_holder
    kb_ids = ctx.kb_ids

    async def _run(query: str) -> str:
        from app.core.rag.search import hybrid_search

        from app.core.rag import lan_models, local_search
        from app.core.llm.resolver import get_optional_client_for_type
        from app.core.rag import live_evidence,round2
        result = {}
        from app.core.rag import transfer_router,verified_runtime
        chosen='transfer' if transfer_router.request(query) else round2.configured(query)
        verification=verified_runtime.selected(query)
        if verification:
            import re
            query=re.sub(r'^(?:版本核验实验|版本核验|证据核验|核验实验)[ ：]+','',query)
            chosen=verification
        if verification or (chosen and str(user_id) not in live_evidence.pilot):
            result=await live_evidence.search(user_id,query,chosen,kb_ids,chat=True,k=5)
            hits=result["documents"]
        elif live_evidence.auto(query) or query.startswith("深度检索"):
            result=await live_evidence.search(user_id,query,"deep" if query.startswith("深度检索") else "hops",kb_ids,chat=True)
            hits=result["documents"]
        elif lan_models.enabled() and not await get_optional_client_for_type(session,user_id,"embedding"):
            result=await local_search.search(user_id,query,5,kbs=kb_ids)
            hits=result["documents"]
        else:
            hits = await hybrid_search(session, user_id, query, top_k=5, kb_ids=kb_ids)
        from app.core.rag.answer_support import check_support,source_block
        hits=hits[:10]
        output=result.get('verified_field')
        issue=check_support(query,hits) if not output else ''
        if output and not output['answered']:
            issue='、'.join(result['trace']['missing']) or '缺少可核实的证据'
        if output and output['answered']:
            hits=[x for x in hits if x['chunk_id'] in output['cited']]
        if issue and hits:
            trace=dict(result.get("trace",{}))
            trace["missing"]=list(dict.fromkeys([*trace.get("missing",[]),issue]))
            result["trace"]=trace
        # Two same-name sources are distinct, as are disjoint sections of a single source.
        doc_keys = {h.get("source_id") for h in hits if h}
        stats_holder[KEY] = {
            "hit_count": len(hits),
            "verifier": verification,
            "clarification": issue,
            "evidence": result.get("trace", {}),
            "evidence_id": result.get("evidence_id"),
            "doc_count": len([k for k in doc_keys if k]),
        }
        if not hits:
            return "知识库中没有检索到相关内容。"
        if chosen:
            # Only the requesting coroutine can receive the raw snippets. They are
            # not placed in stats, traces, Redis feedback or the proposal history.
            from app.core.rag.round2 import capture
            capture(hits)
        seen = {(c.get("source_id"), c.get("chunk_id")) for c in citations}
        parts=[source_block(hits)]
        for h in hits:
            sid = h.get("source_id")
            key = (sid,h.get("chunk_id"))
            if sid and key not in seen:
                seen.add(key)
                citations.append({
                    "source_id": sid,
                    **{k:h.get(k) for k in ("chunk_id","version","position","hop","via","parent_evidence","kb_id")},
                    "source_type": h.get("source_type"),
                    "doc_name": h.get("doc_name"),
                    "score": h.get("score"),
                })
        if result.get("trace",{}).get("missing"):
            parts.append("未核实的方面，请说明缺口："+"、".join(result["trace"]["missing"]))
        if output and output['answered']:
            parts.insert(0,'已核验的目标字段：'+output['text'])
        return "检索到以下知识库内容：\n\n" + "\n\n".join(parts)

    return StructuredTool.from_function(
        coroutine=_run,
        name=KEY,
        description="从用户的个人知识库（文档、图片）中检索相关内容。当问题涉及用户上传的资料、文档、笔记时使用。",
        args_schema=_QueryInput,
    )


register_tool(
    ToolSpec(
        key=KEY,
        name="知识库检索",
        description="从你的文档、图片知识库中检索相关内容并带引用来源。",
        icon="🔍",
        builder=_build,
        default_enabled=True,
    )
)
