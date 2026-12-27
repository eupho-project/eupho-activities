"""单次录音子进程，解码上限 31 分钟，使用短静音处作为识别窗口边界。"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import sherpa_onnx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from activities import extract

RATE = 16000
MAX_SECONDS = 31 * 60


def decode(media):
    # 使用可定位的匿名文件，以便读取 moov 在末尾的 MP4。禁止嵌套网络来源。
    with tempfile.TemporaryFile() as src:
        src.write(sys.stdin.buffer.read())
        src.seek(0)
        fmt = {"audio/mp4": "mov", "audio/wav": "wav"}[media]
        result = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-protocol_whitelist",
                "file",
                "-f",
                fmt,
                "-i",
                f"/proc/self/fd/{src.fileno()}",
                "-map",
                "0:a:0",
                "-t",
                str(MAX_SECONDS + 1),
                "-ar",
                str(RATE),
                "-ac",
                "1",
                "-f",
                "s16le",
                "-",
            ],
            check=False,
            pass_fds=(src.fileno(),),
            capture_output=True,
            timeout=90,
        )
    if result.returncode or not 0 < len(result.stdout) <= MAX_SECONDS * RATE * 2:
        sys.exit(2)
    return np.frombuffer(result.stdout, dtype="<i2")


def recognize(samples):
    root = Path(os.environ["TENON_MODULE_CACHE"])
    model = sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=str(root / "model.int8.onnx"),
        tokens=str(root / "tokens.txt"),
        num_threads=3,
        use_itn=True,
    )
    pos = 0
    while pos < len(samples):
        end = min(pos + 25 * RATE, len(samples))
        if end < len(samples):
            tail = samples[end - 5 * RATE : end].astype(np.float32).reshape(50, -1)
            end -= (49 - int(np.argmin(np.mean(tail**2, axis=1)))) * (
                RATE // 10
            ) + RATE // 20
        chunk = samples[pos:end].astype(np.float32) / 32768
        if len(chunk) >= RATE // 4 and np.max(np.abs(chunk)) > 0.002:
            stream = model.create_stream()
            stream.accept_waveform(RATE, chunk)
            model.decode_stream(stream)
            result = stream.result
            chars, stamps = [], []
            for token, stamp in zip(result.tokens, result.timestamps, strict=True):
                token = token.replace("▁", " ")
                chars.append(token)
                stamps.extend([round(pos / 16 + stamp * 1000)] * len(token))
            yield "".join(chars), stamps, round(end / 16)
        pos = end


if __name__ == "__main__":
    samples = decode(sys.argv[1])
    print(
        json.dumps(
            {"duration": round(len(samples) / 16), "items": extract(recognize(samples))}
        )
    )
