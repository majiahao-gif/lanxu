"""Global document search: one best passage per document, with title evidence."""

import asyncio
import re
from app.core.exceptions import BizError
from app.core.rag.es_index import CHUNKS_INDEX, CHUNK_TYPE_CHILD
from app.db.elastic import get_es


def request_body(user_id, query: str, top_k: int) -> dict:
    # Preserve IK terms (including technical identifiers) and use word stemming
    # only on Latin text. Unmigrated chunks still match the original field.
    clauses = [
        {"match": {"content": {"query": query, "boost": 0.6}}},
        {"match": {"doc_name.words": {"query": query, "boost": 1.4}}},
    ]
    if re.search("[a-zA-Z]{3}", query):
        clauses.append(
            {
                "multi_match": {
                    "query": query,
                    "type": "most_fields",
                    "fields": ["content.en", "doc_name.en^1.6"],
                }
            }
        )
    return {
        "size": top_k,
        "track_total_hits": False,
        "_source": ["chunk_id", "content", "doc_name", "source_id", "source_type"],
        "collapse": {"field": "source_id"},
        "query": {
            "bool": {
                "should": clauses,
                "minimum_should_match": 1,
                "filter": [
                    {"term": {"user_id": str(user_id)}},
                    {"term": {"chunk_type": CHUNK_TYPE_CHILD}},
                    {"term": {"source_type": "document"}},
                ],
            }
        },
    }


async def lookup(user_id, query: str, top_k: int):
    try:
        response = await asyncio.wait_for(
            get_es().search(index=CHUNKS_INDEX, body=request_body(user_id, query, top_k)), timeout=6
        )
        if response.get("timed_out") or response.get("_shards", {}).get("failed"):
            raise TimeoutError("incomplete search")
        return [
            {**hit["_source"], "score": round(hit["_score"] or 0, 4)}
            for hit in response["hits"]["hits"]
        ]
    except Exception as error:
        raise BizError("全文检索服务暂时不可用", status_code=503) from error
