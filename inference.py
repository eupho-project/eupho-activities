"""Conservative local inference from overlapping, time-bounded record evidence."""

import itertools
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta

# Stronger, shorter interruptions split the underlying activity. Never infer
# a meeting, a caller, a meal or a programming language from generic noise.
PRIORITY = (
    "通话",
    "项目讨论",
    "运动",
    "用餐",
    "编程",
    "学习",
    "阅读",
    "工作",
    "购物",
    "家务",
    "休息",
    "出行",
    "交谈",
    "键盘操作",
    "步行",
)
FORMATS = {
    "speech": "eupho_audio.speech.v1",
    "ambient": "eupho_audio.ambient.v1",
    "location": "eupho_location.point.v1",
}
SOURCES = {"speech": "转写", "ambient": "环境音", "location": "定位", "note": "随记"}
REMOTE = re.compile(
    r"昨天|昨晚|前天|上周|上次|之前|以前|刚才|刚刚|过去|曾经|小时[以之]?前|分钟前|明天|明早|后天|下周|将要|一会|等会|待会|准备|计划|打算|想去|要去|如果|假如|希望|建议|可能|据说|听说|他说|她说|不|没|取消|已经|结束|完了|吃了|去过|[吗么呢？?]|yesterday|tomorrow",
    re.IGNORECASE,
)
PRESENT = re.compile(
    r"我(?:们)?(?:现在|此刻)?(?:正(?:在)?|在)|现在(?:我们?|正在)?|此刻|这会儿|咱们正在"
)
ACTIONS = (
    ("通话", r"打电话|接电话|通话|接听"),
    ("项目讨论", r"开会|评审|讨论|开例会|对齐需求|做汇报"),
    ("用餐", r"吃饭|用餐|吃早[饭餐]|吃午[饭餐]|吃晚[饭餐]|吃火锅|聚餐"),
    ("编程", r"写代码|编程|调试|改代码|修复.{0,8}(?:bug|缺陷)|跑测试|写程序"),
    ("运动", r"跑步|打球|健身|游泳|锻炼"),
    ("步行", r"走路|散步|步行"),
    ("出行", r"坐车|开车|乘车|坐地铁|坐公交|骑车|通勤"),
)
SOUNDS = {
    "键盘操作": (
        "typing",
        "computer keyboard",
        "keyboard (computer)",
        "键盘打字",
        "打字",
    ),
    "交谈": ("conversation", "对话", "交谈"),
    "步行": ("walk, footsteps", "footsteps", "脚步声"),
    "进食声": ("chewing, mastication", "biting", "chewing", "咀嚼声"),
    "餐具声": ("dishes, pots, and pans", "cutlery, silverware", "餐具声"),
    "车辆声": (
        "train",
        "subway, metro, underground",
        "bus",
        "rail transport",
        "motor vehicle (road)",
    ),
}


@dataclass(frozen=True)
class Signal:
    kind: str
    source: str
    detail: str


def current(text):
    # A present-tense cue is necessary for a standalone narration. An
    # invitation to start a review or a greeting on the phone can be direct evidence.
    for clause in re.split(r"[。！；\n]", text):
        if REMOTE.search(clause):
            continue
        if re.search("喂[，, ]*你好|您哪位|喂[，, ]*听得见", clause):
            return "通话"
        if re.search(
            r"开始(?:开会|今天的会议|评审|讨论)|(?:这个|这次|咱们的)需求.{0,15}(?:改成|安排|上线)|大家看一下.{0,12}(?:方案|项目|需求)",
            clause,
        ):
            return "项目讨论"
        match = PRESENT.search(clause)
        if match:
            fragment = clause[match.end() :].split("，")[0][:28]
            if re.search("说|聊|回忆|听说|看别人|考虑|想要", fragment):
                continue
            for activity, pattern in ACTIONS:
                if re.search(pattern, fragment, re.IGNORECASE):
                    return activity
    return None


def signal(kind, data, content, show_quote):
    if kind not in ("ambient", "location"):
        text = data.get("text", content) if kind == "speech" else content
        if not isinstance(text, str):
            raise ValueError
        activity = current(text)
        # A producer can supply a structured action even when it has no narration.
        if not activity and kind not in ("speech", "note"):
            label = data.get("label")
            if isinstance(label, str):
                activity = (
                    label
                    if label in PRIORITY
                    else {
                        "骑行": "出行",
                        "乘车": "出行",
                        "慢跑": "运动",
                        "上楼": "步行",
                        "下楼": "步行",
                    }.get(label)
                )
        if not activity:
            return None
        detail = text[:96] if show_quote else "当下行为线索"
        return Signal(activity, kind, detail)
    if kind == "ambient":
        label, score = data.get("label"), data.get("score")
        if (
            not isinstance(label, str)
            or type(score) not in (int, float)
            or not 0.35 <= score <= 1
        ):
            return None
        for activity, labels in SOUNDS.items():
            if label.strip().lower() in labels:
                return Signal(activity, kind, label[:48])
    return None


def point(data):
    lat, lon, acc = (data.get(k) for k in ("latitude", "longitude", "accuracy_m"))
    if not all(type(x) in (float, int) for x in (lat, lon, acc)):
        return None
    if -90 <= lat <= 90 and -180 <= lon <= 180 and 0 <= acc <= 80:
        return (lat, lon, acc)


def location_signals(points):
    # Compare successive fixes only. Do not infer a venue from coordinates or
    # keep an old fix alive through a long gap.
    ordered = sorted(points.items())
    for (t, (a, b, r)), (u, (x, y, s)) in itertools.pairwise(ordered):
        seconds = (u - t).total_seconds()
        if not 10 <= seconds <= 600:
            continue
        h = (
            math.sin(math.radians(x - a) / 2) ** 2
            + math.cos(math.radians(x))
            * math.cos(math.radians(a))
            * math.sin(math.radians(y - b) / 2) ** 2
        )
        meters = 12742000 * math.asin(math.sqrt(min(1, h)))
        if meters <= max(45, r + s):
            yield t, u, Signal("停留", "location", "相邻定位点接近")
        elif meters >= max(150, 2 * (r + s)) and meters / seconds <= 65:
            yield t, u, Signal("移动", "location", "相邻定位点有明显位移")


def combine(active):
    kinds = set(active)
    candidates = kinds.intersection(PRIORITY)
    if "进食声" in kinds and kinds.intersection(("餐具声", "停留")):
        candidates.add("用餐")
    if "移动" in kinds:
        candidates.add("出行")
    if not candidates:
        return None, []
    name = next(k for k in PRIORITY if k in candidates)
    support = {
        "用餐": ["进食声", "餐具声", "停留"],
        "编程": ["键盘操作", "停留"],
        "键盘操作": ["停留"],
        "通话": ["交谈"],
        "项目讨论": ["交谈", "停留"],
        "出行": ["移动", "车辆声", "步行"],
        "运动": ["步行", "移动"],
    }.get(name, [])
    evidence = []
    for key in [name, *support]:
        if key in active:
            # Overlapping records can independently support the same model label.
            evidence.extend(active[key].values())
    return name, evidence


def infer(intervals, gap):
    events = defaultdict(list)
    for index, (start, end, item) in enumerate(intervals):
        events[start].append((index, item, True))
        events[end].append((index, item, False))
    active = defaultdict(dict)
    rows = []
    times = sorted(events)
    for t, u in itertools.pairwise(times):
        for index, item, adding in events[t]:
            if adding:
                active[item.kind][index] = item
            else:
                del active[item.kind][index]
                if not active[item.kind]:
                    del active[item.kind]
        name, evidence = combine(active)
        if not name:
            continue
        # Merge only consecutive spans of the same activity. An intervening
        # call always stays distinct, even when shorter than the merge gap.
        if (
            not rows
            or name != rows[-1]["name"]
            or t - rows[-1]["end"] > timedelta(minutes=gap)
        ):
            rows.append({"name": name, "start": t, "end": u, "sources": {}})
        row = rows[-1]
        row["end"] = u
        for item in evidence:
            values = row["sources"].setdefault(
                SOURCES.get(item.source, item.source), []
            )
            if len(values) < 2 and item.detail not in values:
                values.append(item.detail)
    return [
        {
            "name": r["name"],
            "start": r["start"].isoformat(),
            "end": r["end"].isoformat(),
            "evidence": [{"source": k, "details": v} for k, v in r["sources"].items()],
        }
        for r in rows
    ]
