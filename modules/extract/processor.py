"""每条候选的时间表示录音证据位置，不推断叙述所指的实际时刻。"""

import asyncio
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

MEDIA = ["audio/wav", "audio/mp4"]
OUTPUT = {
    "type": "recording_activity",
    "format": "soundlog.activity.v1",
    "evidence": "inferred",
}
FIELDS = {
    "activity": {"type": "string", "minLength": 1, "maxLength": 80},
    "quote": {"type": "string", "minLength": 1, "maxLength": 512},
    "offset_ms": {"type": "integer", "minimum": 0},
    "end_ms": {"type": "integer", "minimum": 1},
}
DESCRIPTION = {
    "inputs": [{"type": "audio", "unformatted": True, "media_types": MEDIA}],
    "outputs": [OUTPUT],
    "formats": [
        {
            "name": OUTPUT["format"],
            "template": "{activity} · {quote}",
            "definition": {
                "type": "object",
                "properties": FIELDS,
                "required": list(FIELDS),
                "additionalProperties": False,
            },
        }
    ],
}


class Rejected(Exception):
    pass


def check_input(source):
    if (
        source["type"] != "audio"
        or source["format"] is not None
        or source["media_type"] not in MEDIA
    ):
        raise Rejected("invalid-input", "仅支持 WAV 和 M4A 录音。")
    if source["file_size_bytes"] > 128 * 1024**2:
        raise Rejected("input-too-large", "单段录音不能超过 128 MiB。")


async def process(data, source):
    if not data:
        raise Rejected("invalid-input", "录音为空。")
    child = await asyncio.create_subprocess_exec(
        sys.executable,
        "-IB",
        str(Path(__file__).with_name("speech.py")),
        source["media_type"],
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        async with asyncio.timeout(1500):
            out, _ = await child.communicate(data)
    finally:
        if child.returncode is None:
            child.kill()
            await child.wait()
    if child.returncode == 2:
        raise Rejected("invalid-input", "录音解码失败或超过 31 分钟。")
    if child.returncode:
        raise RuntimeError("recognition failed")
    result = json.loads(out)
    origin = datetime.fromisoformat(source["started_at"])
    end = source["ended_at"]
    duration = result["duration"]
    if end:
        declared = round((datetime.fromisoformat(end) - origin).total_seconds() * 1000)
        if abs(duration - declared) > 250:
            raise Rejected("invalid-input", "录音时长与声明不符。")
        duration = min(duration, declared)
    records = []
    for item in result["items"]:
        item["end_ms"] = min(item["end_ms"], duration)
        if item["offset_ms"] < item["end_ms"]:
            records.append(
                {
                    **OUTPUT,
                    "data": item,
                    "started_at": (
                        origin + timedelta(milliseconds=item["offset_ms"])
                    ).isoformat(),
                    "ended_at": (
                        origin + timedelta(milliseconds=item["end_ms"])
                    ).isoformat(),
                }
            )
    return records
