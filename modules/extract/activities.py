"""在带时间戳的转写上切分活动，保留证据，避免从主题词推断完成状态。"""

import re

RULES = [
    (
        "会议",
        r"开(?:了|着)?(?:例|晨|早|周)?会|开个会|会议开始|参加.{0,8}会[议谈]|例会|评审|面试|汇报",
    ),
    (
        "沟通",
        r"打(?:了|个)?电话|通话|讨论|交流|沟通|聊天|聊了|接听|采访|拜访|见了|聚会|聚餐",
    ),
    ("写作", r"写(?:了|完了?|好|着)?|整理|修改|撰写|编辑|起草"),
    ("开发", r"编程|调试|部署|修复|提交|合并|上线|测试|排查"),
    ("学习", r"学习|听课|上课|读书|阅读|看书|复习|做题|考试|培训|研究"),
    ("用餐", r"吃|喝|用餐|就餐|点餐"),
    ("运动", r"跑步|跑了|散步|健身|游泳|锻炼|打球|打篮球|踢足球|爬山|瑜伽|骑行"),
    (
        "出行",
        r"开车|坐车|坐地铁|乘坐|打车|骑车|出发|到达|到家|回家|下班|上班|通勤|出差|旅行",
    ),
    ("家务", r"打扫|洗衣|做饭|做菜|洗碗|收拾|清理|拖地|买菜|遛狗"),
    ("购物", r"逛街|逛超市|购物|购买|买了|下单"),
    ("休闲", r"看电影|看电视|看剧|打游戏|玩游戏|听音乐|唱歌|画画|拍照|弹琴"),
    ("休息", r"休息|睡觉|睡了|午睡|起床|洗澡"),
    ("就医", r"看病|就诊|看医生|挂号|体检|取药"),
]
BREAK = re.compile(
    r"[，。！？、；,;!?\n]|(?:和|又|还|并)(?=跑步|吃|写|开会|打电话|看书|看电影|游泳|健身|睡觉|做饭|打扫|学习|开车)|(?=一边|然后|再去|之后我|之后去|以后去|完后|再把|再写|再开|再吃|接着|随后|之后又|与此同时|并且|还去|又去|后来|但是|不过)"
)
UNCERTAIN = re.compile(
    r"明天|明早|明晚|下周|下个月|晚上要|一会儿|等下|接下来要|准备|稍后|将会|打算|记得|下次|未来|后天|待会|等会|计划|希望|想要|想去|要去|将要|如果|假如|可能|应该|建议|取消|并未|不想|不用|不去|别去|不要|不再|未曾|并不|不打算|没|是否|会不会|要不要|[吗呢么]$"
)


def classify(quote):
    hits = [
        (m.start(), label)
        for label, pattern in RULES
        if (m := re.search(pattern, quote))
    ]
    if hits:
        return min(hits)[1]
    if re.search(
        r"正在.{2,}|完成|做了|去过|去了|结束|(?:我|他|她|大家|同事|刚刚|刚才).{1,6}了.{1,}",
        quote,
    ):
        return "其他活动"
    return None


def extract(segments):
    items = []
    for text, stamps, end in segments:
        uncertain = False
        start = 0
        for boundary in [*BREAK.finditer(text), None]:
            stop = boundary.start() if boundary else len(text)
            part = text[start:stop]
            quote = part.strip()
            if re.match(r"(?:但是|不过|实际上|后来|今天|昨天|刚才|刚刚)", quote):
                uncertain = False
            uncertain |= bool(UNCERTAIN.search(quote))
            question = boundary and boundary.group() in ("?", "？")
            label = (
                classify(quote) if quote and not uncertain and not question else None
            )
            if label:
                begin = stamps[start + len(part) - len(part.lstrip())]
                finish = min(
                    end,
                    stamps[stop] if stop < len(stamps) else end,
                    stamps[stop - 1] + 500,
                )
                if finish > begin:
                    if (
                        items
                        and items[-1]["quote"] == quote
                        and begin - items[-1]["end_ms"] < 1000
                    ):
                        items[-1]["end_ms"] = finish
                    else:
                        items.append(
                            {
                                "activity": label,
                                "quote": quote[:512],
                                "offset_ms": begin,
                                "end_ms": finish,
                            }
                        )
            if boundary and boundary.group() in ("。", "！", "？", "!", "?", "；", ";"):
                uncertain = False
            start = boundary.end() if boundary else stop
    return items
