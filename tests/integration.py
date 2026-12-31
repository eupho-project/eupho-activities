"""Run in the locked Eupho Core dev environment with PYTHONPATH=.

Uses a temporary copy of Core's synthetic integer fixture as a note producer.
It is never part of the installed activity package.
"""

import argparse
import shutil
import socket
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.integration.source import ROOT_DIR, init_runtime, install
from tools import eupho_check as core

from tests.integration import app, tenon

APP = "soundlog.activities.timeline"
WINDOW = {"start": "2026-12-21T00:00:00Z", "end": "2026-12-22T00:00:00Z"}


def notes(root):
    sample = root / "sample"
    shutil.copytree(ROOT_DIR / "tests/fixtures/sample", sample)
    program = sample / "main.py"
    src = program.read_text().replace('"measurement"', '"note"')
    begin = src.index('    return [f"count=')
    end = src.index("def send(", begin)
    src = (
        src[:begin]
        + """    return ["我正在写代码"] if numbers==[1] else ["昨天晚上去吃了火锅"]


"""
        + src[end:]
    )
    program.write_text(src)
    program.chmod(0o700)
    return sample


def verify(c):
    core.account(c, "activitycheck")
    tenon.wait_module(c, tenon.PROCESSOR)
    core.processor_access(c, tenon.PROCESSOR, True)
    for payload in (b"[1]", b"[2]"):
        task = tenon.wait_task(c, tenon.upload(c, payload), "succeeded")
        assert task["result_count"] == 1
    entry = app.online(c, APP)
    assert entry["has_settings"]
    entry = app.access(c, entry, True, [])
    app.page_for(c, entry)
    read = app.envelope(entry, "browse", WINDOW)
    assert app.post(c, read, 403)["permission_request"]["missing_permissions"] == [
        "records.read"
    ]
    entry = app.access(c, entry, True, ["records.read"])
    result = app.post(c, read)
    assert result["scanned"] == 4 and result["sources"] == ["base", "note"]
    assert result["engine"] == "unconfigured" and len(result["items"]) == 1
    assert result["items"][0]["name"] == "编程" and "写代码" not in str(result)
    url = f"{core.API}/users/me/module-settings/{APP}"
    prefs = c.get(url).raise_for_status().json()
    c.put(
        url,
        json={
            "base_settings_revision": prefs["settings_revision"],
            "settings": prefs["settings"]
            | {"show_quote": True, "record_types": "note", "use_llm": False},
        },
    ).raise_for_status()
    filtered = app.post(c, read)
    assert filtered["scanned"] == 2 and filtered["sources"] == ["note"]
    assert filtered["engine"] == "rules" and "写代码" in str(filtered)
    app.access(c, entry, True, [])
    app.post(c, read, 403)
    print("PASS: frontend, grants, two sources, settings, revocation")


def run(args, root):
    runtime = root / "runtime"
    cli = init_runtime(args.tenon.resolve(), runtime)
    package = Path(__file__).resolve().parents[1]
    fp, targets = core.inspect(cli, package)
    if fp != args.approve or [t.name for t in targets] != [APP]:
        raise ValueError("Review the package fingerprint and targets")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    core.install_core(cli, runtime)
    core.initialize(cli, port)
    install(cli, notes(root))

    def manage(*cmd):
        subprocess.run([*cli, *cmd], timeout=45, check=True, stdout=subprocess.DEVNULL)

    for endpoint, role, service in (
        (core.CORE, "consume", "eupho.processor"),
        (tenon.PROCESSOR, "provide", "eupho.processor"),
        (core.CORE, "provide", "eupho.task_context"),
        (tenon.PROCESSOR, "consume", "eupho.task_context"),
    ):
        manage("grant", endpoint, role, service)
    manage("enable", core.CORE)
    manage("enable", tenon.PROCESSOR)
    manage(
        "install",
        str(package),
        "--grant-all",
        "--enable",
        "--yes",
        "--expected-fingerprint",
        fp,
    )
    with (
        core.running(cli) as host,
        core.httpx2.Client(
            base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=15
        ) as client,
    ):
        for name in (core.CORE, tenon.PROCESSOR, APP):
            host.wait(name, "Ready", timeout=310)
        verify(client)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--tenon", type=Path, required=True)
    parser.add_argument("--approve", required=True)
    with TemporaryDirectory() as tmp:
        run(parser.parse_args(), Path(tmp))
