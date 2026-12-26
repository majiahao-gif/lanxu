"""Populate new analysis fields on existing chunks. Safe to repeat.
Execute explicitly after ensure_index. No source data or IDs are replaced.
"""
import asyncio
from app.db.elastic import get_es
from app.core.rag.es_index import CHUNKS_INDEX, ensure_index

async def run():
    es = get_es()
    try:
        await ensure_index()
        mapping = await es.indices.get_mapping(index=CHUNKS_INDEX)
        props = mapping[CHUNKS_INDEX]['mappings']['properties']
        if 'en' not in props['content'].get('fields',{}):
            raise RuntimeError("Missing subfields")
        query = {'bool':{'filter':[{'exists':{'field':'doc_name'}}],
                         'must_not':[{'exists':{'field':'doc_name.words'}}]}}
        result = await es.options(request_timeout=300).update_by_query(
            index=CHUNKS_INDEX, query=query, conflicts="proceed", refresh=True,
            scroll_size=300,requests_per_second=1500)
        print({k:result[k] for k in ('total','updated','version_conflicts')})
        if result.get('failures') or result.get('timed_out'):
            raise RuntimeError("Incomplete indexing")
    finally:
        await es.close()

if __name__=='__main__':
    asyncio.run(run())
