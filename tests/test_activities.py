import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "modules" / name) for name in ("extract", "timeline")]

import itertools

from activities import extract
from processor import OUTPUT, Rejected, check_input
from timeline import Problem, Timeline


def transcribe(text):
    return extract([(text, list(range(0, len(text) * 100, 100)), len(text) * 100)])


def record(key):
    return {
        **OUTPUT,
        "id": key,
        "raw_data_id": "abc01234-00",
        "started_at": "2026-01-01T16:03:00Z",
        "producer": "soundlog.activities.extract",
        "data": transcribe("吃饭")[0],
    }


class ActivityTests(unittest.TestCase):
    def test_multiple(self):
        rows = transcribe(
            "开会讨论项目然后写完了报告，中午吃饭，下午跑步。明天打算去看电影。"
        )
        self.assertEqual(
            [x["activity"] for x in rows], ["会议", "写作", "用餐", "运动"]
        )
        self.assertTrue(
            all(a["end_ms"] <= b["offset_ms"] for a, b in itertools.pairwise(rows))
        )

    def test_exclusions(self):
        for text in (
            "没有跑步。",
            "明天去开会，然后写报告。",
            "准备去吃饭",
            "去跑步？",
            "你好",
            "",
        ):
            self.assertEqual(transcribe(text), [], text)
        self.assertEqual(len(transcribe("我没开会，但是我去跑步了")), 1)

    def test_repeat(self):
        self.assertEqual(len(transcribe("吃饭，吃饭。")), 1)
        self.assertEqual(len(transcribe("吃饭。过了一段很久很久的时间。吃饭。")), 2)

    def test_input(self):
        for mime in ("audio/mp4", "audio/wav", "text/plain"):
            source = {
                "type": "audio",
                "format": None,
                "media_type": mime,
                "file_size_bytes": 2048,
            }
            if mime.startswith("audio"):
                check_input(source)
            else:
                self.assertRaises(Rejected, check_input, source)
            source["file_size_bytes"] = 129 * 1024**2
            self.assertRaises(Rejected, check_input, source)

    def test_pagination_and_local_date(self):
        view = Timeline("load", {"date": "2026-01-02"}, {"show_quote": False})
        self.assertIsNone(view.consume({"items": [record("a")], "next_cursor": "more"}))
        self.assertEqual(view.query["cursor"], "more")
        rows = view.consume({"items": [record("b")], "next_cursor": None})["sheet"][
            "items"
        ]
        self.assertEqual([r["id"] for r in rows], ["a", "b"])
        self.assertIn("00:03:00", rows[0]["text"])
        self.assertNotIn("吃饭", rows[0]["text"])
        marks = Timeline(
            "index",
            {"start_date": "2026-01-01", "end_date": "2026-02-01"},
            {"show_quote": True},
        )
        self.assertEqual(
            marks.consume({"items": [record("a")], "next_cursor": None}),
            {"days": ["2026-01-02"]},
        )

    def test_fail_closed(self):
        view = Timeline("load", {"date": "2026-01-02"}, {"show_quote": True})
        page = {"items": [], "next_cursor": "loop"}
        view.consume(page)
        self.assertRaises(Problem, view.consume, page)
        self.assertRaises(
            Problem,
            view.consume,
            {
                "items": [record("a") | {"producer": "other.app.main"}],
                "next_cursor": None,
            },
        )
