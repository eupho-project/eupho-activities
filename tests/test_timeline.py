import json
import unittest
from unittest.mock import AsyncMock

from inference import FORMATS
from timeline import SETTINGS, Rejected, browse

DEFAULTS = {k: v["default"] for k, v in SETTINGS["properties"].items()}
WINDOW = {"start": "2026-12-21T00:00:00Z", "end": "2026-12-22T00:00:00Z"}


def record(kind, key, start, end, text="", **data):
    if kind == "speech":
        data["text"] = text
    if kind == "ambient":
        data.update(label=text, score=0.9)
    return {
        "id": key,
        "type": kind,
        "format": FORMATS.get(kind),
        "content": text,
        "data": data,
        "started_at": f"2026-12-21T{start}:00Z",
        "ended_at": f"2026-12-21T{end}:00Z" if end else None,
        "raw_data_id": "source-" + key,
    }


def page(*rows, cursor=None):
    return {"items": list(rows), "next_cursor": cursor}


class TimelineTests(unittest.IsolatedAsyncioTestCase):
    async def run_query(self, *pages, window=WINDOW, **settings):
        self.callback = AsyncMock(side_effect=pages)
        return await browse(
            window,
            DEFAULTS | settings,
            parent_id=74,
            user_context="local-test",
            call_core=self.callback,
        )

    async def test_break_and_resume_across_sources(self):
        result = await self.run_query(
            page(
                record("note", "a", "08:00", "11:00", "我在实验室写代码"), cursor="next"
            ),
            page(
                record("speech", "b", "09:00", "09:10", "我们正在讨论项目"),
                record("speech", "c", "10:55", "11:00", "喂，你好"),
            ),
        )
        rows = result["items"]
        self.assertEqual(
            [r["name"] for r in rows], ["编程", "项目讨论", "编程", "通话"]
        )
        self.assertEqual(rows[2]["start"], "2026-12-21T09:10:00+00:00")
        self.assertEqual(rows[2]["end"], rows[3]["start"])
        self.assertNotIn("实验室", str(result))
        self.assertNotIn("source-", str(result))
        for call in self.callback.await_args_list:
            self.assertEqual(call.kwargs["parent_id"], 74)
            self.assertEqual(call.kwargs["arguments"]["user_context"], "local-test")
        self.assertEqual(
            self.callback.await_args.kwargs["arguments"]["filter"]["cursor"], "next"
        )

    async def test_recalled_planned_negative_and_questions(self):
        for phrase in (
            "我在办公室说昨天晚上去吃了火锅",
            "我现在没有开会",
            "明天我们在开会吗？",
            "我正在考虑去跑步",
            "我刚才在打电话",
            "明天我打算去吃饭",
            "我正在讨论昨天的火锅",
        ):
            result = await self.run_query(
                page(record("speech", "a", "11:00", "11:03", phrase))
            )
            self.assertEqual(result["items"], [], phrase)

    async def test_no_speech(self):
        def location(key, t):
            return record(
                "location",
                key,
                t,
                None,
                latitude=30.12345,
                longitude=116,
                accuracy_m=10,
                datum="WGS84",
            )

        sound = record("ambient", "b", "12:01", "12:02", "Chewing, mastication")
        result = await self.run_query(
            page(location("a", "12:00"), sound, location("c", "12:05"))
        )
        self.assertEqual(result["items"][0]["name"], "用餐")
        self.assertEqual(len(result["items"][0]["evidence"]), 2)
        self.assertNotIn("30.12345", json.dumps(result))
        result = await self.run_query(page(sound), use_location=False)
        self.assertEqual(
            ["location"],
            self.callback.await_args.kwargs["arguments"]["filter"]["exclude_type"],
        )
        self.assertFalse(result["items"])

    async def test_typing_is_not_proof_of_programming(self):
        sound = record("ambient", "1", "10:00", "10:05", "Typing")
        task = record("speech", "2", "10:00", "10:05", "我正在调试程序")
        result = await self.run_query(page(sound))
        self.assertEqual(result["items"][0]["name"], "键盘操作")
        result = await self.run_query(page(sound, task), show_quote=True)
        self.assertEqual(result["items"][0]["name"], "编程")
        self.assertIn("正在调试", str(result))

    async def test_gap_dedup_and_clipping(self):
        a = record("ambient", "a", "09:50", "10:01", "Typing")
        b = record("ambient", "b", "10:03", "10:30", "Typing")
        bounds = {"start": "2026-12-21T10:00:00Z", "end": "2026-12-21T10:10:00Z"}
        result = await self.run_query(page(a, a, b), window=bounds)
        self.assertEqual(result["scanned"], 2)
        self.assertEqual(len(result["items"]), 1)
        self.assertTrue(result["items"][0]["end"].endswith("10:10:00+00:00"))
        self.assertEqual(
            len((await self.run_query(page(a, b), gap_minutes=0))["items"]), 2
        )

    async def test_oversize_and_expired_permission(self):
        await self.run_query(Rejected("input-too-large"), page())
        self.assertEqual(
            self.callback.await_args.kwargs["arguments"]["filter"]["limit"], 10
        )
        rows = page(record("speech", "a", "11:00", "11:03", "现在开会"), cursor="abc")
        with self.assertRaisesRegex(Rejected, "permission-denied"):
            await self.run_query(rows, Rejected("permission-denied"))
        with self.assertRaisesRegex(Rejected, "invalid-page"):
            await self.run_query(rows, rows)

    async def test_untrusted_input(self):
        for args in (
            WINDOW | {"user_context": "forged"},
            WINDOW | {"start": "2026-12-18T00:00:00Z"},
            WINDOW | {"end": WINDOW["start"]},
        ):
            with self.assertRaisesRegex(Rejected, "invalid-input"):
                await self.run_query(window=args)
            self.callback.assert_not_called()
        with self.assertRaisesRegex(Rejected, "invalid-input"):
            await self.run_query(show_quote=1)
        with self.assertRaisesRegex(Rejected, "invalid-page"):
            await self.run_query({"items": []})
