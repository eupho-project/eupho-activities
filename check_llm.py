"""Validate private model settings. Only --live sends two synthetic examples."""

import argparse
import asyncio
import os
import sys
import tomllib
from pathlib import Path

from llm import ChatModel, Observation, Unavailable


def default_path():
    name = "soundlog.activities.timeline.toml"
    if os.name == "nt":
        return (
            Path(os.environ["LOCALAPPDATA"]) / "Eupho" / "activities" / "config" / name
        )
    return Path("config") / name


async def check(args):
    model = ChatModel.from_config(
        tomllib.loads(args.config.read_text(encoding="utf-8"))
    )
    if model is None:
        raise ValueError
    if not args.live:
        print("配置格式有效。未请求模型。")
        return
    observations = [
        Observation(0, 120, "note", "我正在写代码。"),
        Observation(120, 240, "note", "我昨天在家吃饭。"),
    ]
    async with asyncio.timeout(8):
        result = await model.classify(observations, False)
    print("模型响应有效。合成样例分类", {i: item.kind for i, item in result.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=default_path())
    parser.add_argument("--live", action="store_true", help="请求模型，可能产生费用")
    try:
        asyncio.run(check(parser.parse_args()))
    except (ValueError, OSError, Unavailable):
        sys.exit("检查失败，请核对私有配置、证书、网络和模型服务。")
