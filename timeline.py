"""Read one device-local time window using the caller's live parent context."""

import asyncio
import json
import re
from datetime import datetime, timedelta

from inference import FORMATS, infer, location_signals, point, signal
from llm import Observation, Unavailable

SETTINGS = {
    "type": "object",
    "properties": {
        "show_quote": {
            "type": "boolean",
            "title": "在依据中显示记录摘录",
            "default": False,
        },
        "use_location": {
            "type": "boolean",
            "title": "用定位点辅助判断移动和停留",
            "default": True,
        },
        "use_llm": {
            "type": "boolean",
            "title": "允许使用模型推断活动",
            "description": "本机模型自动运行。远程分析需单独点击并授权外发。关闭后只使用规则。",
            "default": True,
        },
        "record_types": {
            "type": "string",
            "title": "参与推断的记录类型",
            "description": "留空自动使用全部类型，或输入类型名，用逗号分隔。关闭定位始终排除 location。",
            "default": "",
            "maxLength": 1024,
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
            or type(settings["use_llm"]) is not bool
            or not isinstance(settings["record_types"], str)
            or len(settings["record_types"]) > 1024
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


TYPE = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*")


def valid_type(value):
    return isinstance(value, str) and len(value) <= 64 and TYPE.fullmatch(value)


def type_filter(settings):
    raw = settings["record_types"].strip()
    if not raw:
        # Core includes future types when "type" is absent. Never enumerate a
        # hard-coded catalog, or query location after the user opts out.
        return {} if settings["use_location"] else {"exclude_type": ["location"]}
    kinds = list(dict.fromkeys(k.strip() for k in re.split("[,，]", raw)))
    if not all(map(valid_type, kinds)) or len(kinds) > 100:
        raise Rejected("invalid-input")
    if not settings["use_location"] and "location" in kinds:
        kinds.remove("location")
    return {"type": kinds}


async def browse(
    args, settings, *, parent_id, user_context, call_core, model=None, deadline=None
):
    start, end = window(args, settings)
    filters = type_filter(settings)
    if filters.get("type") == []:
        return {"items": [], "scanned": 0, "sources": [], "engine": "empty"}
    query = {**args, **filters, "time_match": "overlaps", "order": "asc", "limit": 20}
    seen, sources = set(), set()
    points, spans, observations = {}, [], []
    use_model = settings["use_llm"] and model is not None
    show = settings["show_quote"]

    def observe(t, u, kind, text, label=""):
        if use_model:
            item = Observation(
                (t - start).total_seconds(),
                (u - start).total_seconds(),
                kind,
                text[:384],
                label[:48],
            )
            observations.append((t, u, item))

    try:
        async for records in pages(query, parent_id, user_context, call_core):
            for record in records:
                kind, key = record["type"], record["id"]
                if (
                    not valid_type(kind)
                    or not isinstance(key, str)
                    or not key
                    or ("type" in filters and kind not in filters["type"])
                    or (kind == "location" and not settings["use_location"])
                ):
                    raise ValueError
                if key in seen:
                    continue
                seen.add(key)
                sources.add(kind)
                t = stamp(record["started_at"])
                stop = record["ended_at"]
                u = stamp(stop) if stop is not None else t + timedelta(seconds=1)
                if u <= t or t >= end or u <= start:
                    raise ValueError
                data = record.get("data")
                if data is None:
                    data = {}
                if not isinstance(data, dict):
                    raise TypeError
                known_format = kind in FORMATS and record.get("format") == FORMATS[kind]
                if kind == "location":
                    # Raw coordinates and location text never reach the model.
                    fix = point(data) if known_format else None
                    if fix and data.get("datum") == "WGS84" and start <= t < end:
                        points[t] = fix
                    continue
                t, u = max(t, start), min(u, end)
                content = record["content"]
                if not isinstance(content, str):
                    raise ValueError
                if kind in FORMATS and not known_format:
                    # Unknown schema: use the common content field only.
                    data = {}
                if data.get("role") in ("assistant", "system", "tool", "developer"):
                    continue
                text = data.get("text", content) if kind == "speech" else content
                if not isinstance(text, str):
                    raise ValueError
                label = data.get("label")
                observe(t, u, kind, text, label if isinstance(label, str) else "")
                item = signal(kind, data, content, show)
                if item:
                    spans.append((t, u, item))
    except KeyError, ValueError, TypeError, OverflowError:
        raise Rejected("invalid-page") from None

    fixes = list(location_signals(points))
    spans.extend(fixes)
    for t, u, item in fixes:
        observe(t, u, "location", item.detail, item.kind)

    engine = "rules" if not settings["use_llm"] else "unconfigured"
    if not seen:
        engine = "empty"
    elif use_model:
        engine = "rules"
        if observations:
            observations.sort(key=lambda row: row[0])
            loop = asyncio.get_running_loop()
            limit = loop.time() + 6
            if deadline is not None:
                limit = min(limit, deadline - 0.25)
            try:
                if limit <= loop.time():
                    raise TimeoutError
                async with asyncio.timeout_at(limit):
                    classified = await model.classify(
                        [r[2] for r in observations], show
                    )
                spans = [
                    (observations[i][0], observations[i][1], item)
                    for i, item in classified.items()
                ]
                engine = "llm"
            except (TimeoutError, Unavailable):
                engine = "fallback"

    items = infer(spans, settings["gap_minutes"])
    result = {
        "items": items,
        "scanned": len(seen),
        "sources": sorted(sources),
        "engine": engine,
    }
    if len(json.dumps(result, ensure_ascii=False).encode()) > 240 * 1024:
        raise Rejected("input-too-large")
    return result
