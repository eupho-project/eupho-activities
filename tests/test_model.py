import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

from llm import ChatModel, Observation, Unavailable
from test_timeline import DEFAULTS, WINDOW, page, record
from timeline import Rejected, browse


def local_model(port, name):
    return ChatModel(f"http://127.0.0.1:{port}/v1", name)


def answer(*activities):
    content = json.dumps({"activities": activities}, ensure_ascii=False)
    return {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}


class ModelTests(unittest.IsolatedAsyncioTestCase):
    async def query(self, *pages, model=None, deadline=None, **settings):
        self.core = AsyncMock(side_effect=pages)
        return await browse(
            WINDOW,
            DEFAULTS | settings,
            parent_id=42,
            user_context="private-handle",
            call_core=self.core,
            model=model,
            deadline=deadline,
        )

    def test_admin_config(self):
        self.assertIsNone(ChatModel.from_config({}))
        self.assertEqual(
            ChatModel.from_config({"llm": {"model": "local", "port": 11434}}),
            local_model(11434, "local"),
        )
        for bad in (
            {"port": True, "model": "x"},
            {"port": 0, "model": "x"},
            {"model": "x", "port": 8080, "url": "http://invalid.test"},
            {"port": 9000, "model": "  "},
        ):
            with self.assertRaises(ValueError):
                ChatModel.from_config({"llm": bad})

    async def test_open_types_and_null_data(self):
        other = record("new_journal", "new", "08:30", "09:00", "我正在写代码")
        other["data"] = None
        motion = record("motion", "m", "10:00", "10:30", "骑行", label="骑行")
        result = await self.query(page(other, cursor="next"), page(motion))
        self.assertEqual(result["sources"], ["motion", "new_journal"])
        self.assertEqual([i["name"] for i in result["items"]], ["编程", "出行"])
        self.assertEqual(result["items"][0]["evidence"][0]["source"], "new_journal")
        for call in self.core.await_args_list:
            self.assertNotIn("type", call.kwargs["arguments"]["filter"])

    async def test_ignore_assistant_and_keep_overlapping_sources(self):
        assistant = record(
            "ai_message", "a", "08:00", "09:00", "我正在写代码", role="assistant"
        )
        left = record("custom_a", "b", "08:00", "09:00", "我正在跑步")
        right = record("custom_b", "c", "08:00", "09:00", "我正在跑步")
        with patch(
            "llm.post", return_value=answer({"label": "运动", "refs": [0, 1]})
        ) as send:
            result = await self.query(
                page(assistant, left, right), model=local_model(1, "test")
            )
            self.assertNotIn("写代码", send.await_args.args[1].decode())
            self.assertEqual(len(result["items"][0]["evidence"]), 2)
        self.assertFalse((await self.query(page(assistant)))["items"])

    async def test_source_preferences(self):
        await self.query(
            page(), record_types="news，location,news, new_v2", use_location=False
        )
        query = self.core.await_args.kwargs["arguments"]["filter"]
        self.assertEqual(query["type"], ["news", "new_v2"])
        result = await self.query(record_types="location", use_location=False)
        self.assertEqual(result["scanned"], 0)
        self.core.assert_not_called()
        for value in ["news,,abc", "BAD", "x" * 65, "bad@", None]:
            with self.assertRaisesRegex(Rejected, "invalid-input"):
                await self.query(record_types=value)
            self.core.assert_not_called()
        with self.assertRaisesRegex(Rejected, "invalid-page"):
            await self.query(
                page(record("location", "m", "12:00", None)), use_location=False
            )

    async def test_real_http_round_trip_on_loopback(self):
        received = []

        async def serve(reader, writer):
            try:
                headers = (await reader.readuntil(b"\r\n\r\n")).decode()
                size = int(
                    next(
                        line.split(":")[1]
                        for line in headers.splitlines()
                        if line.lower().startswith("content-length:")
                    )
                )
                received.append((headers, json.loads(await reader.readexactly(size))))
                body = json.dumps(answer({"label": "阅读", "refs": [0, 1]})).encode()
                writer.write(
                    b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
                    + f"{len(body):x}\r\n".encode()
                    + body
                    + b"\r\n0\r\n\r\n"
                )
                await writer.drain()
            finally:
                writer.close()

        async with await asyncio.start_server(serve, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            one = record(
                "book_event",
                "private-id",
                "11:00",
                "11:05",
                "翻到第七页",
                secret="secret-field",
            )
            two = record("reader_state", "r2", "11:04", "11:10", "继续翻页")
            result = await self.query(
                page(one, cursor="more"), page(two), model=local_model(port, "demo")
            )
        self.assertEqual(result["engine"], "llm")
        self.assertEqual(len(received), 1)
        headers, request = received[0]
        self.assertTrue(headers.startswith("POST /v1/chat/completions "))
        self.assertEqual(request["model"], "demo")
        self.assertIn("翻到第七页", request["messages"][1]["content"])
        for private in ("private-id", "private-handle", "secret-field", "2026-12-21"):
            self.assertNotIn(private, str(request))
        self.assertNotIn("翻到第七页", str(result))
        (row,) = result["items"]
        self.assertEqual(row["name"], "阅读")
        self.assertEqual(row["end"], "2026-12-21T11:10:00+00:00")
        self.assertEqual(
            {e["source"] for e in row["evidence"]}, {"book_event", "reader_state"}
        )

    async def test_failed_or_invalid_model_preserves_rules(self):
        item = record("note", "n", "08:00", "08:02", "我正在开会")
        for reply in [
            answer({"label": "阅读", "refs": [-1]}),
            answer({"label": "阅读", "refs": [True]}),
            answer({"label": "阅读", "refs": [0, 0]}),
            answer({"label": "原文泄露", "refs": [0]}),
            {"choices": []},
            None,
        ]:
            with patch("llm.post", return_value=reply):
                result = await self.query(page(item), model=local_model(1, "test"))
                self.assertEqual(result["engine"], "fallback")
                self.assertEqual(result["items"][0]["name"], "项目讨论")
        with patch("llm.post", side_effect=ConnectionError):
            result = await self.query(page(item), model=local_model(1, "test"))
            self.assertEqual(result["engine"], "fallback")

    async def test_disabled_and_revoked(self):
        model = AsyncMock()
        p = page(record("note", "n", "08:00", "08:02", "我正在开会"))
        result = await self.query(p, model=model, use_llm=False)
        self.assertEqual(result["engine"], "rules")
        with self.assertRaisesRegex(Rejected, "permission-denied"):
            await self.query(
                p | {"next_cursor": "next"}, Rejected("permission-denied"), model=model
            )
        model.classify.assert_not_called()

    async def test_timeout_and_cancellation(self):
        model = AsyncMock()

        async def hang(*args):
            await asyncio.sleep(5)

        model.classify.side_effect = hang
        p = page(record("note", "n", "08:00", "08:02", "我正在开会"))
        result = await self.query(
            p, model=model, deadline=asyncio.get_running_loop().time() + 0.3
        )
        self.assertEqual(result["engine"], "fallback")
        model.classify.side_effect = asyncio.CancelledError
        with self.assertRaises(asyncio.CancelledError):
            await self.query(p, model=model)

    async def test_location_only_supplies_derived_facts(self):
        rows = [
            record(
                "location",
                str(i),
                t,
                None,
                "private-position",
                datum="WGS84",
                latitude=30.12345,
                longitude=115.6789,
                accuracy_m=10,
            )
            for i, t in enumerate(["10:00", "10:03"])
        ]
        with patch("llm.post", return_value=answer()) as send:
            result = await self.query(page(*rows), model=local_model(1, "demo"))
            payload = send.await_args.args[1].decode()
            self.assertIn("停留", payload)
            for text in ("private-position", "30.12345", "115.6789"):
                self.assertNotIn(text, payload)
            self.assertEqual(result["items"], [])

    async def test_batch_references_and_atomic_failure(self):
        obs = [Observation(i, i + 1, "journal", str(i)) for i in range(129)]
        model = local_model(1, "demo")
        reply = answer({"label": "学习", "refs": [0]})
        with patch("llm.post", return_value=reply):
            items = await model.classify(obs, True)
            self.assertEqual(set(items), {0, 128})
            self.assertEqual(items[128].detail, "128")
        with patch("llm.post", side_effect=[reply, OSError()]):
            with self.assertRaises(Unavailable):
                await model.classify(obs, True)
