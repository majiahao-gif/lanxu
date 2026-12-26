"""Local personal workspace. Library contains public materials only."""

import asyncio
import difflib
import json
from time import monotonic
from fastapi.responses import JSONResponse, Response
import re
from datetime import date, datetime
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from app.core.dependencies import get_current_user
from app.core.exceptions import BizError
from app.core.response import success
from app.core.rag.es_index import CHUNKS_INDEX
from app.db.elastic import get_es
from app.db.postgres import get_session
from app.models.document_model import Document

router = APIRouter(prefix="/life", tags=["life"])
root = Path("/library")


def today():
    return datetime.now(ZoneInfo("Asia/Shanghai")).date()


class Note(BaseModel):
    notice: str = Field(min_length=1, max_length=5000)
    previous: str = Field(default="", max_length=5000)


@router.post("/preview")
def preview(item: Note, user=Depends(get_current_user)):
    pattern = r"(?<!\d)(?:(20\d\d)[年./-])?(\d{1,2})[月./-](\d{1,2})(?:日)?(?!\d)"
    events = []
    for n, line in enumerate(item.notice.splitlines(), 1):
        for m in re.finditer(pattern, line):
            y, mo, d = m.groups()
            try:
                due = date(int(y or today().year), int(mo), int(d))
            except ValueError:
                continue
            title = re.sub(pattern, "", line).strip(" ，,。:：-")[:100]
            events.append(
                dict(
                    title=title or "未命名事项",
                    due=str(due),
                    line=n,
                    source=line[:500],
                    inferred=not y,
                )
            )
    changes = (
        list(
            difflib.unified_diff(
                item.previous.splitlines(),
                item.notice.splitlines(),
                "上次记录",
                "本次记录",
                n=1,
                lineterm="",
            )
        )
        if item.previous
        else []
    )
    return success(dict(events=events[:50], changes=changes, more=len(events) > 50))


class Event(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    source: str = Field(min_length=1, max_length=500)
    due: date


@router.post("/items")
async def save(item: Event, user=Depends(get_current_user), db=Depends(get_session)):
    title = " ".join(item.title.split())
    if not title:
        raise BizError("请输入事项名称")
    r = await db.execute(
        text("""INSERT INTO life_items(id,owner,title,source,due)
        VALUES(:id,:owner,:title,:source,:due)
        ON CONFLICT(owner,title,due) DO UPDATE SET state='active',source=excluded.source
        RETURNING id"""),
        dict(id=uuid4(), owner=user.id, title=title, due=item.due, source=item.source),
    )
    key = r.scalar_one()
    await db.commit()
    return success(str(key))


@router.get("/items")
async def items(user=Depends(get_current_user), db=Depends(get_session)):
    result = await db.execute(
        text("""SELECT id,title,due,source,state,
        count(*) FILTER (WHERE state='active') OVER(PARTITION BY title)>1 AS conflict
        FROM life_items WHERE owner=:owner ORDER BY (state='active') DESC,due,created DESC LIMIT 250"""),
        {"owner": user.id},
    )
    return success(dict(today=today(), items=[dict(i) for i in result.mappings()]))


@router.patch("/items/{key}")
async def change(
    key: UUID,
    state: str = Query(pattern="^(active|done|cancelled)$"),
    user=Depends(get_current_user),
    db=Depends(get_session),
):
    r = await db.execute(
        text("UPDATE life_items SET state=:state WHERE id=:id AND owner=:owner RETURNING id"),
        dict(id=key, state=state, owner=user.id),
    )
    if r.scalar_one_or_none() is None:
        raise BizError("事项不存在", status_code=404)
    await db.commit()
    return success()


def corpus():
    path = root / "catalog.json"
    if not path.exists():
        return []
    return json.loads(path.read_text("utf-8-sig"))


# Only public, read-only, shared research artifacts may be cached.
class Snapshot:
    def __init__(self, path, reader):
        self.path, self.reader = path, reader
        self.lock = asyncio.Lock()
        self.next_check, self.version, self.body = 0, None, None

    def read(self):
        try:
            st = self.path.stat()
        except FileNotFoundError:
            raise BizError("资料文件尚未就绪", status_code=503)
        version = (st.st_mtime_ns, st.st_size, st.st_ino)
        if self.version == version:
            return version, self.body
        return version, JSONResponse(self.reader()).body

    async def response(self):
        if monotonic() >= self.next_check:
            async with self.lock:
                if monotonic() >= self.next_check:
                    self.version, self.body = await asyncio.to_thread(self.read)
                    self.next_check = monotonic() + 2
        return Response(content=self.body, media_type="application/json")


@router.get("/library")
async def library(user=Depends(get_current_user)):
    return await _catalog.response()


@router.get("/paper/{key}")
def paper(key: str, user=Depends(get_current_user)):
    row = next((r for r in corpus() if r["id"] == key), None)
    if not row or not row.get("file"):
        raise BizError("仅有来源链接", status_code=404)
    p = (root / row["file"]).resolve()
    if not p.is_relative_to(root) or p.suffix.lower() != ".pdf" or not p.is_file():
        raise BizError("全文不可用", status_code=404)
    return FileResponse(p, filename=p.name, media_type="application/pdf")


def _read_secom():
    p = root / "06-实验" / "secom-rolling.json"
    if not p.is_file():
        raise BizError("未找到公开数据实验记录", status_code=404)
    data = json.loads(p.read_text("utf-8-sig"))
    return success(
        [
            dict(
                window=w["id"],
                total=w["test_n"],
                fail=w["test_failures"],
                name=c["id"],
                status=c["replication_status"],
                valid=c["later"]["n"],
                valid_fail=c["later"]["failures"],
                rho=c["later"].get("rho"),
                reason=("窗口失败数不足" if w["test_failures"] < 5 else "量测有效样本不足")
                if c["replication_status"] == "insufficient_samples"
                else (
                    "通过候选复核，尚非根因"
                    if c["replication_status"] == "retained"
                    else "关联较弱，降低优先级"
                ),
            )
            for w in data["windows"]
            for c in w["candidates"]
        ]
    )


_catalog = Snapshot(root / "catalog.json", lambda: success(corpus()))
_trials = Snapshot(root / "06-实验" / "secom-rolling.json", _read_secom)


@router.get("/secom")
async def secom(user=Depends(get_current_user)):
    return await _trials.response()


@router.get("/diagnose")
async def diagnose(user=Depends(get_current_user), db=Depends(get_session)):
    docs = list(
        (
            await db.scalars(
                select(Document)
                .where(Document.user_id == user.id)
                .order_by(Document.updated_at.desc())
                .limit(50)
            )
        ).all()
    )
    counts = {}
    if docs:
        try:
            result = await asyncio.wait_for(
                get_es().search(
                    index=CHUNKS_INDEX,
                    body={
                        "size": 0,
                        "query": {
                            "bool": {
                                "filter": [
                                    {"term": {"user_id": str(user.id)}},
                                    {"term": {"source_type": "document"}},
                                    {"terms": {"source_id": [str(d.id) for d in docs]}},
                                ]
                            }
                        },
                        "aggs": {"files": {"terms": {"field": "source_id", "size": 50}}},
                    },
                ),
                timeout=4,
            )
            counts = {b["key"]: b["doc_count"] for b in result["aggregations"]["files"]["buckets"]}
        except Exception:
            counts = None
    out = []
    for d in docs:
        n = counts.get(str(d.id), 0) if counts is not None else None
        hint = {
            "failed": "解析失败，检查文件格式与模型配置后重试",
            "parsing": "解析中，观察进度变化",
            "pending": "等待处理，检查解析队列",
        }.get(d.status)
        if not hint:
            hint = (
                "索引服务不可用，稍后重试"
                if n is None
                else (
                    "暂无索引记录，稍后复查或重新入库"
                    if n == 0
                    else "已有索引，检查关键词、检索范围与相关度阈值"
                )
            )
        out.append(
            dict(
                name=d.file_name,
                status=d.status,
                progress=d.progress,
                indexed=n,
                hint=hint,
                updated=d.updated_at,
            )
        )
    return success(out)
