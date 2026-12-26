"""Versioned memory and private evidence feedback."""
from datetime import date
from typing import Literal
from uuid import UUID
from fastapi import APIRouter,Depends,Query
from pydantic import BaseModel,Field
from app.core.dependencies import get_current_user
from app.core.response import success
from app.core.rag import live_evidence,evidence_log
from app.core.exceptions import BizError
from app.core.memory import timeline as t
from app.core.agent.tracing.span_recorder import get_recorder

router=APIRouter(prefix='/evidence',tags=['evidence'])

class Assertion(BaseModel,extra="forbid"):
    topic:str=Field(min_length=1,max_length=80)
    value:str=Field(min_length=1,max_length=1000)
    event:date
    until:date|None=None
    replaces:str|None=None
    message_id:UUID|None=None

@router.put('/memory')
async def switch(enabled:bool,user=Depends(get_current_user)):
    await t.toggle(user.id,enabled)
    return success({'enabled':enabled})

@router.post('/memory')
async def remember(body:Assertion,user=Depends(get_current_user)):
    try:
        fid=await t.record(user.id,body.topic,body.value,body.event,body.replaces,
                           str(body.message_id) if body.message_id else None,body.until)
    except ValueError as exc:raise BizError(str(exc),status_code=422) from exc
    return success({'id':fid})

@router.delete('/memory/{fid}')
async def remove(fid:UUID,user=Depends(get_current_user)):
    await t.erase(user.id,fid.hex)
    return success({'removed':True})

@router.get('/memory')
async def search(q:str=Query('',max_length=1000),at:date|None=None,user=Depends(get_current_user)):
    try:return success(await t.recall(user.id,q,at))
    except ValueError as exc:raise BizError('请核实日期',status_code=422) from exc

@router.get('/source/{sid}/{chunk}')
async def source(sid:UUID,chunk:UUID|str,user=Depends(get_current_user)):
    cid=chunk.hex if isinstance(chunk,UUID) else chunk
    if not 1<=len(cid)<=80:raise BizError('片段标识无效',status_code=422)
    hit=await live_evidence.original(user.id,str(sid),cid,chat=True)
    if not hit:raise BizError('片段不存在，或已不可访问',status_code=404)
    return success(hit)

@router.post('/feedback')
async def flag(kind:Literal['incomplete','wrong_source','outdated'],ref:UUID|None=None,user=Depends(get_current_user)):
    try:entry=await evidence_log.lookup(user.id,ref.hex if ref else None)
    except LookupError as exc:raise BizError('记录已失效或不属于当前用户',status_code=404) from exc
    category={'incomplete':'review_required','wrong_source':'citation_mismatch','outdated':'memory_stale'}[kind]
    if kind=='incomplete' and entry.get('diagnosis','unlabelled')!='unlabelled':category=entry['diagnosis']
    await t.cypher("""CREATE (:LanIssue {owner:$u,kind:$kind,created:datetime(),verified:false,
                  diagnosis:$category,trace:$ref,mode:$mode})""",u=str(user.id),kind=kind,
                  category=category,ref=entry.get('id',''),mode=entry.get('category','manual'))
    return success({'pending':True,'dropped':get_recorder().dropped})
