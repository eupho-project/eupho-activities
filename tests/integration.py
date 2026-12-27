"""Run from Eupho Server source using its locked dev environment. Only synthetic inputs."""

import argparse
import json
import shutil
import socket
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from tools import eupho_check as core


def run(args, root):
    source = Path(__file__).resolve().parents[1]
    runtime = root / "runtime"
    cli = [str(args.tenon.resolve()), "--root", str(runtime)]
    fingerprint, targets = core.inspect(cli, source)
    if fingerprint != args.approve:
        raise ValueError("review package fingerprint")
    proc, app = targets
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    core.install_core(args.tenon.resolve(), runtime)
    core.initialize(cli, port)

    def manage(*command):
        subprocess.run([*cli, *command], check=True, timeout=45)

    manage("install", str(source), "--approve", "--expected-fingerprint", fingerprint)
    if args.assets:
        cache = runtime / "cache" / proc.name
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        for name in ("model.int8.onnx", "tokens.txt"):
            shutil.copyfile(args.assets / name, cache / name)
    for target in targets:
        service = "eupho." + target.role
        manage("grant", core.CORE, "consume", service)
        manage("grant", target.name, "provide", service)
        manage("grant", core.CORE, "provide", target.context)
        manage("grant", target.name, "consume", target.context)
    for name in (core.CORE, proc.name, app.name):
        manage("enable", name)
    with (
        core.running(cli) as host,
        core.httpx2.Client(
            base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=15
        ) as c,
    ):
        for name in (core.CORE, proc.name, app.name):
            host.wait(name, "Ready", timeout=310)
        core.account(c, "activitycheck")
        for _ in range(120):
            entries = {
                e["id"]: e
                for e in c.get(core.API + "/modules")
                .raise_for_status()
                .json()["modules"]
            }
            if proc.name in entries and app.name in entries:
                break
            time.sleep(0.1)
        else:
            raise RuntimeError(list(entries))
        core.check_processor(c, proc, args)
        entry = core.access(c, entries[app.name], True, ["records.read"])
        page = core.page_for(c, entry)
        values = {
            "view.date": "2026-01-01",
            "view.start_date": "2026-01-01",
            "view.end_date": "2026-01-02",
        }

        def request(slot):
            return core.post(c, core.envelope(entry, page, slot, values))

        assert request("index") == {"days": ["2026-01-01"]}
        result = request("load")
        if args.desktop_fixture:
            args.desktop_fixture.write_text(
                json.dumps(
                    {"app": entry, "page": page, "result": result}, ensure_ascii=False
                ),
                encoding="utf8",
            )
        rows = result["sheet"]["items"]
        for row in rows:
            print(row["text"])
        assert len(rows) == 4
        assert all(
            label in row["text"]
            for row, label in zip(rows, ["会议", "写作", "用餐", "运动"], strict=True)
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--tenon", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--approve", required=True)
    parser.add_argument("--desktop-fixture", type=Path)
    parser.add_argument("--assets", type=Path)
    parser.add_argument("--media-type", default="audio/wav")
    parser.add_argument("--duration-ms", type=int)
    parser.set_defaults(type="audio", format=None, timeout=120)
    with TemporaryDirectory() as tmp:
        run(parser.parse_args(), Path(tmp))
