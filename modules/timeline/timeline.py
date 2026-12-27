"""按北京时间查看录音证据。"""

import json
from datetime import date, datetime, timedelta, timezone

LOCAL = timezone(timedelta(hours=8))

SETTINGS = {
    "type": "object",
    "properties": {
        "show_quote": {"type": "boolean", "title": "显示转写原话", "default": True}
    },
    "additionalProperties": False,
}


class Problem(Exception):
    """只向宿主报告固定错误类别。"""


def day(value):
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value:
            return parsed
    except TypeError, ValueError:
        pass
    raise Problem("invalid-input")


class Timeline:
    def __init__(self, slot, args, settings):
        if (
            not isinstance(settings, dict)
            or set(settings) != {"show_quote"}
            or type(settings["show_quote"]) is not bool
            or not isinstance(args, dict)
        ):
            raise Problem("invalid-input")
        self.show_quote = settings["show_quote"]
        self.slot = slot
        if slot == "index" and set(args) == {"start_date", "end_date"}:
            self.start, self.end = day(args["start_date"]), day(args["end_date"])
        elif slot == "load" and set(args) == {"date"}:
            self.start = day(args["date"])
            if self.start == date.max:
                raise Problem("invalid-input")
            self.end = self.start + timedelta(days=1)
        else:
            raise Problem("invalid-input")
        if not 1 <= (self.end - self.start).days <= 31:
            raise Problem("invalid-input")
        self.days = set()
        self.rows = {}
        self.size = 0
        self.cursors = set()
        self.query = {
            "start": f"{self.start}T00:00:00+08:00",
            "end": f"{self.end}T00:00:00+08:00",
            "time_match": "starts_in",
            "limit": 20,
            "order": "asc",
            "producer": "soundlog.activities.extract",
            "type": ["recording_activity"],
            "format": "soundlog.activity.v1",
        }

    def consume(self, page):
        """未到末页返回 None，绝不把失败或缺失页当作零条。"""
        if (
            not isinstance(page, dict)
            or not isinstance(page.get("items"), list)
            or len(page["items"]) > self.query["limit"]
            or "next_cursor" not in page
        ):
            raise Problem("invalid-result")
        for record in page["items"]:
            try:
                stamp = datetime.fromisoformat(record["started_at"])
                if (
                    stamp.tzinfo is None
                    or any(record[k] != self.query[k] for k in ("producer", "format"))
                    or record["type"] != "recording_activity"
                ):
                    raise Problem("invalid-result")
                local = stamp.astimezone(LOCAL)
                when = local.date()
                if not self.start <= when < self.end:
                    raise Problem("invalid-result")
                if self.slot == "index":
                    self.days.add(when.isoformat())
                    continue
                data = record["data"]
                source = record["raw_data_id"][-8:]
                key = record["id"]
                label = data["activity"]

                def position(ms):
                    return f"{ms // 60000:02}:{ms // 1000 % 60:02}"

                span = f"{position(data['offset_ms'])}–{position(data['end_ms'] + 999)}"
                text = f"{local:%H:%M:%S}  {label}  ·  录音 {source}  {span}"
                if self.show_quote:
                    text += f"\n「{data['quote']}」"
                if key not in self.rows:
                    row = {"id": key, "text": text}
                    self.size += len(json.dumps(row, ensure_ascii=False).encode())
                    if self.size > 248 * 1024 or len(self.rows) >= 1024:
                        raise Problem("overloaded")
                    self.rows[key] = row
            except KeyError, TypeError, ValueError, OverflowError:
                raise Problem("invalid-result") from None

        cursor = page["next_cursor"]
        if cursor is not None:
            if (
                not isinstance(cursor, str)
                or not 0 < len(cursor) <= 256
                or cursor in self.cursors
            ):
                raise Problem("invalid-result")
            if len(self.cursors) >= 255:
                raise Problem("overloaded")
            self.cursors.add(cursor)
            self.query["cursor"] = cursor
            return None
        if self.slot == "index":
            return {"days": sorted(self.days)}
        return {
            "sheet": {"date": self.start.isoformat(), "items": list(self.rows.values())}
        }
