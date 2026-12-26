import asyncio
import json
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

from app.core.exceptions import BizError
from app.core.rag.lexical import request_body
from app.controllers.life import Snapshot
from app.controllers.search_controller import search_budget
from app.db.resources import clients, isolated_task
from app.services.search_service import SearchService


class LantraceTests(unittest.IsolatedAsyncioTestCase):
    def test_search_filter_and_collapse(self):
        uid = uuid.uuid4()
        body = request_body(uid, "压力检测", 7)
        self.assertIn({"term": {"user_id": str(uid)}}, body["query"]["bool"]["filter"])
        self.assertEqual(body["collapse"]["field"], "source_id")
        self.assertEqual(body["size"], 7)
        self.assertEqual(len(body["query"]["bool"]["should"]), 2)
        self.assertIn("content.en", str(request_body(uid, "scientific quality", 10)))

    async def test_worker_resource_isolation(self):
        original = clients.get()

        async def work():
            pool = clients.get()
            pool.elastic = AsyncMock()
            await asyncio.sleep(0.005)
            self.assertIs(clients.get(), pool)
            return pool.elastic

        handles = await asyncio.gather(*(isolated_task(work()) for _ in range(8)))
        self.assertEqual(len(set(map(id, handles))), 8)
        for handle in handles:
            handle.close.assert_awaited_once()
        self.assertIs(clients.get(), original)

    async def test_exception_cleanup(self):
        original = clients.get()
        handle = AsyncMock()

        async def fail():
            clients.get().elastic = handle
            raise ValueError("test failure")

        with self.assertRaises(ValueError):
            await isolated_task(fail())
        handle.close.assert_awaited_once()
        self.assertIs(clients.get(), original)

    async def test_snapshot_refresh(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "index.json"
            p.write_text("[1]")
            seen = []

            def read():
                seen.append(1)
                return json.loads(p.read_text())

            cache = Snapshot(p, read)
            result = await asyncio.gather(*(cache.response() for _ in range(24)))
            self.assertTrue(all(r.body == b"[1]" for r in result))
            self.assertEqual(len(seen), 1)
            p.write_text("[1,2]")
            cache.next_check = 0
            self.assertEqual((await cache.response()).body, b"[1,2]")

    async def test_release_session_before_lookup(self):
        session = AsyncMock()

        async def query(*args):
            session.close.assert_awaited_once()
            return []

        with (
            patch("app.services.search_service.lan_models.enabled", return_value=False),
            patch(
                "app.services.search_service.get_client_for_type",
                side_effect=BizError("none", code=2010),
            ),
            patch("app.services.search_service.lookup", side_effect=query),
        ):
            result = await SearchService(session).search_all(uuid.uuid4(), "wafer")
            self.assertEqual(result["mode"], "keyword")

    async def test_cancel_restores_budget(self):
        sem = asyncio.Semaphore(1)
        with patch("app.controllers.search_controller._running", sem):
            g = search_budget()
            await anext(g)
            self.assertTrue(sem.locked())
            wait = asyncio.create_task(anext(search_budget()))
            await asyncio.sleep(0)
            wait.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await wait
            await g.aclose()
            self.assertFalse(sem.locked())
