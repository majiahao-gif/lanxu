"""Add local vector representation to older text chunks only. Never change IDs or cloud vectors."""
import asyncio
from elasticsearch.helpers import async_scan,async_bulk
from app.db import elastic,redis
from app.core.rag.es_index import ensure_index,CHUNKS_INDEX
from app.core.rag import local_search,lan_models

async def run():
    await ensure_index()
    es=elastic.get_es()
    async def flush(rows):
        vectors=await local_search.infer(lan_models.encode,[r['_source']['content'] for r in rows])
        updates=[dict(_op_type="update",_index=CHUNKS_INDEX,_id=r['_id'],doc={"lan_zh_v1":v}) for r,v in zip(rows,vectors,strict=True)]
        count,_=await async_bulk(es,updates,refresh=True)
        for uid in {r['_source']['user_id'] for r in rows}:
            await local_search.version(uid,bump=True)
        return count
    q={'query':{'bool':{'filter':[{'term':{'chunk_type':'child'}}],
                       'must_not':[{'exists':{'field':'lan_zh_v1'}}]}},'_source':['user_id','content']}
    batch=[];n=0
    try:
        async for r in async_scan(es,index=CHUNKS_INDEX,query=q,size=128):
            batch.append(r)
            if len(batch)>=128:
                n+=await flush(batch)
                batch=[]
        if batch:n+=await flush(batch)
        print('Indexed additional local vectors:',n)
    finally:
        await elastic.close()
        await redis.close()

if __name__=='__main__':
    asyncio.run(run())
