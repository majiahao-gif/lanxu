import asyncio
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
from app.core.agent.grounded import explicit_question, choose_document_tool, grounded
from app.core.rag import rank_accel as rank


class ConcurrentChecks(unittest.IsolatedAsyncioTestCase):
    def test_explicit(self):
        self.assertEqual(
            explicit_question("请先查我的知识库再回答。问题：何时开会？"), "何时开会？"
        )
        self.assertEqual(explicit_question("根据知识库：测试"), "测试")
        self.assertIsNone(explicit_question("不要查询知识库"))
        self.assertIsNone(explicit_question("这是一条普通问题"))

    async def test_tool_off(self):
        model = AsyncMock()
        result = [v async for v in grounded(model, [], "test", "test", {}, [])]
        self.assertIn("没有启用", result[0]["text"])
        model.ainvoke.assert_not_called()

    async def test_optout(self):
        model = AsyncMock()
        result = await choose_document_tool(
            model, [NS(name="knowledge_search")], "不要检索上传文档"
        )
        self.assertIsNone(result)
        model.ainvoke.assert_not_called()

    async def test_cpu_when_disabled(self):
        with patch.object(rank, "_secret", ""):
            infer = AsyncMock(return_value=[0.2])
            values, details = await rank.score("x", ["1"], infer)
            self.assertEqual(values, [0.2])
            self.assertEqual(details["device"], "cpu")

    async def test_gpu_contract(self):
        fake = NS(
            post=AsyncMock(
                return_value=NS(
                    raise_for_status=lambda: None,
                    json=lambda: dict(scores=[0.2, 0.1], batch=3, queue_ms=2, gpu_batch_ms=70),
                )
            )
        )
        with (
            patch.object(rank, "_http", fake),
            patch.object(rank, "_secret", "test"),
            patch.object(rank, "_backoff", 0),
        ):
            infer = AsyncMock()
            values, details = await rank.score("a", ["x", "y"], infer)
            self.assertEqual(values, [0.2, 0.1])
            self.assertEqual(details["device"], "gpu")
            infer.assert_not_called()

    async def test_bad_gpu_answer(self):
        fake = NS(
            post=AsyncMock(
                return_value=NS(
                    raise_for_status=lambda: None, json=lambda: dict(scores=[float("nan")])
                )
            )
        )
        with (
            patch.object(rank, "_http", fake),
            patch.object(rank, "_secret", "test"),
            patch.object(rank, "_backoff", 0),
        ):
            infer = AsyncMock(return_value=[1.0])
            for _ in range(2):
                scores, details = await rank.score("a", ["x"], infer)
                self.assertEqual(scores, [1.0])
                self.assertEqual(details["device"], "cpu")
            self.assertEqual(fake.post.await_count, 1)

    async def test_cancelled(self):
        fake = NS(post=AsyncMock(side_effect=asyncio.CancelledError()))
        with (
            patch.object(rank, "_http", fake),
            patch.object(rank, "_secret", "test"),
            patch.object(rank, "_backoff", 0),
        ):
            infer = AsyncMock()
            with self.assertRaises(asyncio.CancelledError):
                await rank.score("x", ["doc"], infer)
            infer.assert_not_called()
