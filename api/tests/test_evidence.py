import asyncio, uuid, unittest
from unittest.mock import AsyncMock, patch
from app.core.rag.evidence import Policy, Pool, retrieve
from app.core.rag import live_evidence as live
from app.core.memory.timeline import resolve


def row(i, s, t):
    return dict(chunk_id=i, source_id=s, content=t, kb_id="scope")


class EvidenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_complement(self):
        pool = Pool(
            [row("2", "paper", "海潮方法采用全量估计"), row("9", "paper", "局限是低温失效")]
        )
        result = await retrieve(pool, "海潮研究的方法和局限")
        self.assertEqual({d["chunk_id"] for d in result["documents"]}, {"2", "9"})

    async def test_bridge(self):
        pool = Pool([row("a", "1", "紫荆采用 VX301。"), row("b", "2", "VX301 归晨曦组。")])
        result = await retrieve(pool, "紫荆由谁负责？")
        edge = next(d for d in result["documents"] if d["chunk_id"] == "b")
        self.assertEqual(edge["parent_evidence"], "a")
        self.assertEqual(edge["hop"], 1)

    async def test_revoked_before_expansion(self):
        docs = [("ok", "kb1", "live", "date")]
        engine = live.Backend(uuid.uuid4(), ["kb1"], True, docs, "rev")
        with (
            patch.object(live, "scope", new=AsyncMock(side_effect=[docs, []])),
            patch.object(live.ls, "version", return_value="rev"),
            patch.object(live.ls, "_es", return_value=[row("a", "ok", "海潮采用 Pax89。")]) as es,
        ):
            with self.assertRaises(PermissionError):
                await retrieve(engine, "海潮由谁负责")
            self.assertEqual(es.await_count, 1)
            body = es.await_args.args[0]
            self.assertNotIn("collapse", body)
            for key in ("user_id", "kb_id", "source_id", "version"):
                self.assertIn(key, str(body["query"]["bool"]["filter"]))

    async def test_empty_scope(self):
        with patch.object(live, "scope", return_value=[]), patch.object(live.ls, "_es") as es:
            self.assertFalse((await live.search(uuid.uuid4(), "查", kbs=[]))["documents"])
            es.assert_not_awaited()

    async def test_partial(self):
        async def fail(q, items):
            raise TimeoutError()

        r = await retrieve(Pool([row("1", "1", "海潮")]), "海潮", Policy(neural=True), "G", fail)
        self.assertEqual(len(r["documents"]), 1)
        self.assertEqual(r["failed"], ["dense_RuntimeError", "rank_TimeoutError"])
        self.assertFalse(r["complete"])

    async def test_cancel(self):
        provider = AsyncMock()
        provider.fetch.side_effect = asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):
            await retrieve(provider, "test")

    async def test_revision_retry(self):
        with (
            patch.object(
                live, "_search", side_effect=[live.IndexUpdated(), {"documents": []}]
            ) as search,
            patch("app.core.rag.evidence_log.append", side_effect=lambda uid, r, s: r),
        ):
            result = await live.search(uuid.uuid4(), "跨文档")
            self.assertEqual((search.await_count, result["index_retries"]), (2, 1))
        with patch.object(live, "_search", side_effect=PermissionError()) as denied:
            with self.assertRaises(PermissionError):
                await live.search(uuid.uuid4(), "跨文档")
            self.assertEqual(denied.await_count, 1)

    def test_grounding(self):
        from app.core.rag.answer_support import check_support, source_block

        records = [row("p", "p", "航灯预算为九万。"), row("q", "p", "另一次记录预算为十万。")]
        self.assertIn("矛盾", check_support("航灯预算是多少？", records))
        self.assertIn("无法核实", check_support("《北极星》作者是谁？", records))
        self.assertIn("修复编号", check_support("故障修复编号是什么？", records))
        self.assertEqual(
            check_support("VX302 的修复号是什么？", [row("z", "d", "VX302 修复号 R903。")]), ""
        )
        text = source_block([row(str(i), "d", "研究方法" * 2000) for i in range(10)])
        self.assertLessEqual(len(text), 5400)
        self.assertTrue(all(f"[{i}]" in text for i in range(10)))

    def test_time(self):
        a = dict(topic="方向", recorded="1", event="2025-01-01", end="2026-01-01", value="算法")
        b = dict(a, event="2026-01-01", end=None, value="排除算子")
        self.assertEqual(resolve([a, b], "2025-12-31")[0]["facts"], [a])
        self.assertEqual(resolve([a, b], "2026-01-01")[0]["facts"], [b])
        self.assertTrue(resolve([b, dict(b, value="系统")], "2026-03-01")[0]["conflict"])
        self.assertFalse(resolve([a, dict(b, deleted=True)], "2026-02-01"))
