import asyncio, unittest, uuid
from unittest.mock import patch, AsyncMock
from app.core.rag import (
    chain_rank as c,
    context_paths as cp,
    evidence as ev,
    round2,
    field_verify as field,
)
from app.core.rag.answer_guard import clean
from app.core.rag.live_evidence import Backend


def make(cid, t):
    return dict(chunk_id=cid, source_id=cid, content=t, doc_name="档案", kb_id="kb")


class ChainTests(unittest.IsolatedAsyncioTestCase):
    async def test_boundaries(self):
        data = [
            make("a", "《贺兰》使用 AB293。"),
            make("b", "AB293 由「蓝星小组」接收。"),
            make("c", "蓝星小组的修复号为 RU129。"),
            make("d", "另一处的修复号为 RU889。"),
        ]
        q = "《贺兰》的故障修复号是什么？"
        value = field.guarded(q, "[1]", data)
        self.assertEqual(value["text"], "RU129")
        self.assertEqual(set(value["cited"]), {"a", "b", "c"})
        self.assertFalse(field.guarded(q, "RU889", data[:2] + data[3:])["answered"])
        self.assertFalse(clean("[01][3]"))
        self.assertEqual(clean("正文：2023 年 [1]"), "2023 年")
        self.assertEqual(
            field.anchored("项目岭345X78的措施", [make("x", "《岭345X78》")]),
            "项目岭345X78的措施 《岭345X78》",
        )

    async def test_revoke(self):
        for name in round2.MODES:
            rows = [("v", "kb", "ed", "time")]
            provider = Backend(uuid.uuid4(), ["kb"], True, rows, "rev")
            with (
                patch("app.core.rag.live_evidence.scope", new=AsyncMock(side_effect=[rows, []])),
                patch("app.core.rag.live_evidence.ls.version", return_value="rev"),
                patch(
                    "app.core.rag.live_evidence.ls._es",
                    return_value=[dict(make("v", "航海使用 MK83。"), score=1.0)],
                ),
            ):
                with self.assertRaises(PermissionError):
                    await round2.retrieve(provider, "航海", name, 5, 2)

    async def test_budget_cancel(self):
        for module in (c, cp):

            class Provider:
                def df(self, x):
                    return 1

                async def fetch(self, *args):
                    raise asyncio.CancelledError()

            with self.assertRaises(asyncio.CancelledError):
                await module.gather(Provider(), "海涛", None, 1)
            docs = [make(str(i), f"海涛手册 MH{100+i} 分册") for i in range(60)]

            async def rank(q, rows):
                return [0.1 for x in rows]

            response = await module.retrieve(
                ev.Pool(docs, lambda q: {x["chunk_id"]: 1 for x in docs}), "海涛", rank
            )
            self.assertLessEqual(response["trace"]["scored"], 24)
            self.assertLessEqual(len(response["documents"]), 5)

    def test_weights_guard(self):
        with self.assertRaises(ValueError):
            c.Weights(lexical=float("nan"))
        with self.assertRaises(ValueError):
            cp.Recipe(second=-0.1)
        with self.assertRaises(ValueError):
            round2.policy("test", "upload")
