import unittest, asyncio
from app.core.rag import (
    proof as p,
    repair_search as rs,
    verified_fields as v,
    verified_runtime as vr,
)


def doc(x, txt, **meta):
    return dict(source_id=x, chunk_id=x, content=txt, doc_name="登记册", **meta)


class Checks(unittest.IsolatedAsyncioTestCase):
    def test_revision(self):
        q = "《墨竹》的研究限制后来哪个版本修正？"
        a = doc("a", "《墨竹》方法采用拟合，研究索引 XA119。")
        b = doc("b", "XA119 的限制是样本偏小。")
        c = doc("c", "XA119 后续修订版本号 BR333。")
        self.assertFalse(rs.verify(q, [a, b, c])["answered"])
        b["source_id"] = a["source_id"]
        self.assertEqual(rs.verify(q, [a, b, c])["text"], "BR333")

    def test_wrong_path(self):
        q = "《晨光》故障修复编号是什么？"
        docs = [
            doc("a", "《晨光》采用框架 TB119。"),
            doc("b", "TB119 由团队 NM220 维护。"),
            doc("c", "NM220 修复编号为 FK771。"),
            doc("d", "NM22 修复编号为 ST998。"),
        ]
        result = rs.verify(q, docs)
        self.assertEqual((result["text"], result["cited"]), ("FK771", ["a", "b", "c"]))
        self.assertFalse(rs.verify(q, [docs[i] for i in (0, 1, 3)])["answered"])
        self.assertFalse(rs.verify(q, docs + [doc("e", "NM220 补丁号为 SE339。")])["answered"])

    def test_calendar(self):
        q = "When did Alicia join the violin meetup?"
        a = doc("u", "I joined the violin meetup yesterday.", event_date="2024-03-01")
        a["doc_name"] = "Alicia"
        self.assertEqual(rs.verify(q, [a])["text"], "29 February 2024")
        a["content"] = "I attended a violin meetup last weekend."
        self.assertFalse(rs.verify(q, [a])["answered"])
        a["content"] = "I joined the violin meetup yesterday."
        del a["event_date"]
        self.assertFalse(rs.verify(q, [a])["answered"])

    def test_negative(self):
        self.assertFalse(
            rs.verify(
                "《柳池》预算是多少？",
                [doc("x", "《柳池》预算为三万。"), doc("y", "《柳池》预算为六万。")],
            )["answered"]
        )
        self.assertFalse(
            rs.verify(
                "截至2025年5月我在《柳池》想做什么？",
                [doc("z", "2026年2月我在《柳池》想做数据标注。")],
            )["answered"]
        )
        with self.assertRaises(ValueError):
            rs.Strategy(semantic=float("nan"))
        with self.assertRaises(ValueError):
            vr.preset("q", "unknown")

    async def test_scope(self):
        class Fake:
            rank = None

            async def fetch(self, *args):
                raise PermissionError("scope changed")

        for mode in vr.MODES:
            with self.assertRaises(PermissionError):
                await vr.retrieve(Fake(), "《航站》的故障修复编号", mode, 5, 3)

    async def test_cancellation(self):
        class Fake:
            async def fetch(self, *args):
                raise asyncio.CancelledError()

        with self.assertRaises(asyncio.CancelledError):
            await p.gather(Fake(), "scope", None)
