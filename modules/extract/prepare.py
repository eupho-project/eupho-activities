"""仅在启动时获取固定摘要的 SenseVoice 资源。"""

import hashlib
import os
import tempfile
import urllib.request
from pathlib import Path

BASE = "https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/resolve/main/"
FILES = {
    "tokens.txt": "f449eb28dc567533d7fa59be34e2abca8784f771850c78a47fb731a31429a1dc",
    "model.int8.onnx": "c71f0ce00bec95b07744e116345e33d8cbbe08cef896382cf907bf4b51a2cd51",
}


def valid(path, expected):
    if not path.is_file() or path.is_symlink():
        return False
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest() == expected


def prepare(root):
    for name, digest in FILES.items():
        path = root / name
        if valid(path, digest):
            continue
        with tempfile.TemporaryDirectory(dir=root) as staging:
            tmp = Path(staging) / name
            with (
                tmp.open("wb") as out,
                urllib.request.urlopen(BASE + name, timeout=60) as response,
            ):
                while block := response.read(1024 * 1024):
                    if out.tell() + len(block) > 250_000_000:
                        raise ValueError("model too large")
                    out.write(block)
            if not valid(tmp, digest):
                raise ValueError("model checksum mismatch")
            os.replace(tmp, path)


if __name__ == "__main__":
    prepare(Path(os.environ["TENON_MODULE_CACHE"]))
