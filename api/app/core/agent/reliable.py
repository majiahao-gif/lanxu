"""Small bounded execution policy shared by native and ReAct calls."""
import asyncio
import json
import re
import httpx

READERS = frozenset({"knowledge_search","web_search","memory_search","datetime"})
CALL_BUDGET = 12
TOOL_TIMEOUT = 15.0


def readonly(tool):
    return tool.name in READERS or bool((getattr(tool,"metadata",None) or {}).get("lantrace_safe_read"))


def json_action(text, tool_map):
    """Only whole, unambiguous read actions are eligible. Never infer a write."""
    match=re.fullmatch(r"\s*(?:\x60\x60\x60(?:json)?\s*)?(\{.*\})(?:\s*\x60\x60\x60)?\s*",text,re.S)
    if not match or len(text)>12000:
        return None
    try:
        item=json.loads(match.group(1))
        name=item.get("name")
        args=item.get("arguments")
        if not isinstance(name,str) or not isinstance(args,dict) or name not in tool_map:
            return None
        if not readonly(tool_map[name]) or set(item)!={"name","arguments"}:
            return None
        return name,args
    except (ValueError,AttributeError,RecursionError):
        return None


def transient(error):
    if isinstance(error,httpx.HTTPStatusError):
        return error.response.status_code in (502,503,504)
    return isinstance(error,(ConnectionError,TimeoutError,httpx.TransportError))


async def invoke(tool,args,stats):
    if not isinstance(args,dict):
        raise ValueError('Invalid tool arguments')
    if len(json.dumps(args,ensure_ascii=False,allow_nan=False))>16000:
        raise ValueError('Tool input too long')
    schema=getattr(tool,"args_schema",None)
    if hasattr(schema,"model_validate"):
        if any(k not in schema.model_fields for k in args):
            raise ValueError("Unexpected tool parameter")
        schema.model_validate(args)
    if tool.name in {"knowledge_search","memory_search","web_search"}:
        q=args.get('query')
        if not isinstance(q,str) or not q.strip() or len(q)>1000:
            raise ValueError("Invalid query")
    attempts=2 if readonly(tool) else 1
    deadline=asyncio.get_running_loop().time()+TOOL_TIMEOUT
    for index in range(attempts):
        stats['attempts']=index+1
        left=deadline-asyncio.get_running_loop().time()
        if left<=0:
            raise TimeoutError()
        try:
            answer=await asyncio.wait_for(tool.ainvoke(args),timeout=left)
            if getattr(answer,"status",None)=="error":
                raise RuntimeError("Tool returned error")
            return answer
        except Exception as error:
            if index+1==attempts or not transient(error):
                raise
            await asyncio.sleep(min(.08,max(0,deadline-asyncio.get_running_loop().time())))
