import unittest
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace
from uuid import uuid4
from app.controllers.life import preview, Note
from app.services.search_service import SearchService
from app.core.rag.search import _parents, hybrid_search
from app.core.exceptions import BizError


class LifeTests(unittest.IsolatedAsyncioTestCase):
    def test_dates(self):
        data = preview(
            Note(
                notice="2026-02-29 invalid\n2026年12月17日 报销\n12月18日 交材料",
                previous="12月15日 交材料",
            )
        )["data"]
        self.assertEqual(len(data["events"]), 2)
        self.assertEqual(data["events"][0]["line"], 2)
        self.assertTrue(data["events"][1]["inferred"])
        self.assertTrue(data["changes"])

    async def test_batch(self):
        es = AsyncMock()
        es.search.return_value = {
            "hits": {"hits": [{"_source": {"chunk_id": "p", "content": "x"}}]}
        }
        self.assertEqual(
            await _parents(es, "u", {"1": {"parent_id": "p"}, "2": {"parent_id": "p"}}, ["1", "2"]),
            {"p": "x"},
        )
        self.assertEqual(es.search.await_count, 1)
        self.assertEqual(es.search.await_args.kwargs["body"]["size"], 1)
        self.assertIn(
            {"term": {"user_id": "u"}},
            es.search.await_args.kwargs["body"]["query"]["bool"]["filter"],
        )

    async def test_vector_only(self):
        es = AsyncMock()
        es.search.return_value = {"hits": {"hits": []}}
        with patch("app.core.rag.search.get_es", return_value=es):
            await hybrid_search(None, uuid4(), "x", min_vector_score=0.45, query_vector=[0.2])
        self.assertEqual(es.search.await_count, 1)

    async def test_partial(self):
        client = SimpleNamespace(embed_one=AsyncMock(return_value=[0.1]))

        async def branch(*args, **k):
            if k["source_type"] == "image":
                raise TimeoutError()
            return ["doc"]

        with (
            patch("app.services.search_service.get_client_for_type", return_value=client),
            patch("app.services.search_service.hybrid_search", side_effect=branch),
            patch("app.services.search_service.search_memory", return_value=[]) as m,
        ):
            r = await SearchService(None).search_all(uuid4(), "same")
            self.assertEqual(client.embed_one.await_count, 1)
            self.assertEqual(m.await_args.kwargs["query_vector"], [0.1])
            self.assertEqual(r["failed"], ["images"])
            self.assertEqual(r["documents"], ["doc"])
            client.embed_one.side_effect = TimeoutError()
            with self.assertRaises(BizError) as exc:
                await SearchService(None).search_all(uuid4(), "same")
            self.assertEqual(exc.exception.status_code, 503)

    async def test_limit(self):
        from app.controllers.search_controller import search_budget

        with patch("app.controllers.search_controller._admitted") as slots:
            slots.locked.return_value = True
            with self.assertRaises(BizError) as exc:
                await anext(search_budget())
            self.assertEqual(exc.exception.status_code, 429)
