"""Read one device-local time window using the caller's live parent context."""

import json
from datetime import datetime, timedelta

from inference import FORMATS, infer, point, signal

SETTINGS = {
    "type": "object",
    "properties": {
        "show_quote": {
            "type": "boolean",
            "title": "在依据中显示转写和随记摘录",
            "default": False,
        },
        "use_location": {
            "type": "boolean",
            "title": "用定位点辅助判断移动和停留",
            "default": True,
        },
        "gap_minutes": {
            "type": "integer",
            "title": "合并同类活动的最大间隔（分钟）",
            "default": 3,
            "minimum": 0,
            "maximum": 15,
        },
    },
    "additionalProperties": False,
}


class Rejected(Exception):
    pass


def stamp(value):
    if not isinstance(value, str) or "T" not in value:
        raise ValueError
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        raise ValueError
    return result


def window(args, settings):
    try:
        if (
            not isinstance(args, dict)
            or set(args) != {"start", "end"}
            or not isinstance(settings, dict)
            or settings.keys() != SETTINGS["properties"].keys()
            or type(settings["show_quote"]) is not bool
            or type(settings["use_location"]) is not bool
            or type(settings["gap_minutes"]) is not int
            or not 0 <= settings["gap_minutes"] <= 15
        ):
            raise ValueError
        start, end = stamp(args["start"]), stamp(args["end"])
        if not timedelta(0) < end - start <= timedelta(hours=26):
            raise ValueError
        return start, end
    except TypeError, ValueError, OverflowError:
        raise Rejected("invalid-input") from None


async def pages(query, parent_id, user_context, call_core):
    cursors = set()
    while True:
        try:
            page = await call_core(
                method="read_records",
                parent_id=parent_id,
                arguments={"user_context": user_context, "filter": dict(query)},
            )
        except Rejected as exc:
            if str(exc) != "input-too-large" or query["limit"] == 1:
                raise
            query["limit"] //= 2
            continue
        if (
            not isinstance(page, dict)
            or not isinstance(page.get("items"), list)
            or len(page["items"]) > query["limit"]
            or "next_cursor" not in page
        ):
            raise Rejected("invalid-page")
        yield page["items"]
        cursor = page["next_cursor"]
        if cursor is None:
            return
        if (
            not isinstance(cursor, str)
            or not 0 < len(cursor) <= 256
            or not page["items"]
            or cursor in cursors
        ):
            raise Rejected("invalid-page")
        if len(cursors) >= 255:
            raise Rejected("input-too-large")
        cursors.add(cursor)
        query["cursor"] = cursor


async def browse(args, settings, *, parent_id, user_context, call_core):
    start, end = window(args, settings)
    kinds = ["speech", "ambient", "note"]
    if settings["use_location"]:
        kinds.append("location")
    query = {
        **args,
        "type": kinds,
        "time_match": "overlaps",
        "order": "asc",
        "limit": 20,
    }
    seen = set()
    points = {}
    spans = []
    try:
        async for records in pages(query, parent_id, user_context, call_core):
            for record in records:
                kind, key = record["type"], record["id"]
                if kind not in kinds or not isinstance(key, str) or not key:
                    raise ValueError
                if key in seen:
                    continue
                seen.add(key)
                if kind in FORMATS and record["format"] != FORMATS[kind]:
                    continue
                t = stamp(record["started_at"])
                stop = record["ended_at"]
                u = stamp(stop) if stop is not None else t + timedelta(seconds=1)
                if u <= t or t >= end or u <= start:
                    raise ValueError
                data = record["data"] if kind != "note" else {}
                if not isinstance(data, dict):
                    raise TypeError
                if kind == "location":
                    fix = point(data)
                    if fix and data.get("datum") == "WGS84" and start <= t < end:
                        points[t] = fix
                    continue
                item = signal(kind, data, record["content"], settings["show_quote"])
                if item:
                    spans.append((max(t, start), min(u, end), item))
    except KeyError, ValueError, TypeError, OverflowError:
        raise Rejected("invalid-page") from None
    items = infer(spans, points, settings["gap_minutes"])
    result = {"items": items, "scanned": len(seen)}
    if len(json.dumps(result, ensure_ascii=False).encode()) > 240 * 1024:
        raise Rejected("input-too-large")
    return result
