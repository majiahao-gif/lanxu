import asyncio
import json
import unittest
import uuid
from unittest.mock import patch, AsyncMock
from types import SimpleNamespace
from app.core.rag import local_search as ls
from app.core.agent import reliable as tools
from app.core.agent.orchestrator import run_react, run_function_calling
from langchain_core.messages import AIMessageChunk, HumanMessage


class Checks(unittest.IsolatedAsyncioTestCase):
    def test_cache_dimensions(self):
        a = ("a", "关键词", 10, "hybrid", ["b"], 1)
        self.assertEqual(
            len(
                set(
                    ls.cache_key(*args)
                    for args in [
                        a,
                        ("b", *a[1:]),
                        ("a", "另一词", *a[2:]),
                        ("a", "关键词", 5, *a[3:]),
                        (*a[:3], "rerank", *a[4:]),
                        (*a[:4], ["c"], 1),
                        (*a[:5], 2),
                    ]
                )
            ),
            7,
        )

    async def test_no_permitted_kb(self):
        self.assertFalse((await ls.search("test", "abc", 4, kbs=[]))["documents"])

    async def test_redis_outage(self):
        with (
            patch.object(ls, "version", return_value=None),
            patch.object(ls, "_compute", return_value=dict(documents=["ok"])),
        ):
            self.assertEqual((await ls.search("x", "q", 5))["cache"], "bypass")

    async def test_automatic_hybrid(self):
        from app.services.search_service import SearchService
        from app.core.exceptions import BizError

        with (
            patch(
                "app.services.search_service.get_client_for_type",
                side_effect=BizError("none", code=2010),
            ),
            patch.object(ls.models, "enabled", return_value=True),
            patch.object(ls, "search", return_value=dict(documents=[], mode="hybrid")) as run,
        ):
            await SearchService(None).search_all(uuid.uuid4(), "测试")
            self.assertEqual(run.await_args.args[-1], "hybrid")

    def test_fuse(self):
        x, y = {"source_id": "a"}, {"source_id": "b"}
        out = ls.fuse([x, x, y], [y])
        self.assertEqual([i["source_id"] for i in out], ["b", "a"])
        with self.assertRaises(ValueError):
            ls.reranked(out, [float("nan"), 0])

    async def test_rerank_degrade(self):
        async def fake(fn, *args):
            if fn is ls.models.score:
                raise RuntimeError("offline")
            return [[0, 1]]

        with (
            patch.object(ls.rank_accel, "_secret", ""),
            patch.object(ls, "infer", side_effect=fake),
            patch.object(ls, "_es", return_value=[{"source_id": "a", "content": "abc"}]),
        ):
            data = await ls.search("x", "question", 3, cache=False)
            self.assertEqual(data["failed"], ["rerank"])
            self.assertEqual(data["mode"], "hybrid")

    async def test_read_retry(self):
        t = SimpleNamespace(
            name="web_search", ainvoke=AsyncMock(side_effect=[ConnectionError(), "ok"])
        )
        stats = {}
        self.assertEqual(await tools.invoke(t, {"query": "k"}, stats), "ok")
        self.assertEqual(stats["attempts"], 2)

    async def test_write_not_retried(self):
        t = SimpleNamespace(
            name="create_scheduled_task", ainvoke=AsyncMock(side_effect=TimeoutError())
        )
        with self.assertRaises(TimeoutError):
            await tools.invoke(t, {}, {})
        self.assertEqual(t.ainvoke.await_count, 1)
        self.assertIsNone(
            tools.json_action('{"name":"create_scheduled_task","arguments":{}}', {t.name: t})
        )

    async def test_read_timeout(self):
        async def slow(_):
            await asyncio.sleep(0.1)

        with patch.object(tools, "TOOL_TIMEOUT", 0.01):
            with self.assertRaises(TimeoutError):
                await tools.invoke(
                    SimpleNamespace(name="web_search", ainvoke=slow), {"query": "k"}, {}
                )

    async def test_invalid(self):
        f = AsyncMock()
        with self.assertRaises(ValueError):
            await tools.invoke(
                SimpleNamespace(name="knowledge_search", ainvoke=f), {"query": " "}, {}
            )
        f.assert_not_called()

    async def test_duplicate_write(self):
        class Model:
            def bind_tools(self, t):
                return self

            async def astream(self, messages):
                yield AIMessageChunk(
                    content="",
                    tool_calls=[
                        dict(
                            id=str(len(messages)),
                            name="create_scheduled_task",
                            args={"instruction": "test"},
                            type="tool_call",
                        )
                    ],
                )

        tool = SimpleNamespace(
            name="create_scheduled_task", ainvoke=AsyncMock(side_effect=TimeoutError())
        )
        events = [
            e async for e in run_function_calling(Model(), [tool], [HumanMessage(content="test")])
        ]
        self.assertEqual(tool.ainvoke.await_count, 1)
        self.assertFalse(any(e.get("status") == "success" for e in events))

    async def test_cancel(self):
        t = SimpleNamespace(
            name="web_search", ainvoke=AsyncMock(side_effect=asyncio.CancelledError())
        )
        with self.assertRaises(asyncio.CancelledError):
            await tools.invoke(t, {"query": "k"}, {})
        self.assertEqual(t.ainvoke.await_count, 1)
