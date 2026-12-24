# SPDX-License-Identifier: MPL-2.0
"""Enter a provider by hand in a real terminal and test the resulting loopback proxy."""

import json
import os
import pty
import select
import subprocess
import sys
import tempfile
import termios
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local
from proxy_pool import listeners


def dialog(boot, env, args, steps, rc=0):
    master, slave = pty.openpty()
    termios.tcsetwinsize(slave, (38, 115))
    log = bytearray()
    position = 0
    try:
        proc = subprocess.Popen(
            [boot, *args],
            env=env,
            cwd=env["HOME"],
            stdin=slave,
            stdout=slave,
            stderr=slave,
            start_new_session=True,
        )
        try:
            for prompt, answer in steps:
                deadline = time.monotonic() + 35
                needle = prompt.encode()
                while needle not in log[position:]:
                    assert time.monotonic() < deadline and proc.poll() is None, (
                        "missing prompt",
                        prompt,
                    )
                    if select.select([master], [], [], 0.1)[0]:
                        log.extend(os.read(master, 65536))
                position = log.find(needle, position) + len(needle)
                if "(hidden)" in prompt:
                    assert not termios.tcgetattr(slave)[3] & termios.ECHO
                if isinstance(answer, bytes):
                    os.write(master, answer)  # Raw keys in the full-screen dashboard.
                else:
                    os.write(master, b"\x04" if answer is None else (answer + "\n").encode())
            assert proc.wait(timeout=20) == rc
            while select.select([master], [], [], 0)[0]:
                log.extend(os.read(master, 65536))
            assert not any(term in log for term in (b"private-user", b"proxy-secret", b"Traceback"))
            assert termios.tcgetattr(slave)[3] & termios.ECHO
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    finally:
        os.close(slave)
        os.close(master)


def exercise(work, state, call, start_provider, url, env, server):
    endpoints, inbounds = listeners(work)
    boot = state.parents[2] / "bin/watchdog"
    first = urlsplit(endpoints["SecureAuth"])
    service = start_provider("manual", [item for item in inbounds if item["port"] == first.port])
    spare = start_provider("backup", [item for item in inbounds if item["port"] != first.port])
    fields = [
        ("Protocol", "2"),
        ("Host or IP (hidden)", first.hostname),
        ("Port", str(first.port)),
        ("Username, optional (hidden)", unquote(first.username)),
    ]
    dialog(
        boot,
        env,
        ["setup", "--manual", "--name", "home"],
        [*fields, ("Password (hidden)", None)],
        130,
    )
    assert not json.loads((state / "library/providers.json").read_text())
    assert not (state / "active.json").exists()
    dialog(
        boot,
        env,
        ["setup"],
        [
            ("Choose 1–6", "2"),
            *fields,
            ("Password (hidden)", unquote(first.password)),
            ("Residential or pay per GB?", "y"),
            ("Single session", "s"),
            ("desktop login", "n"),
            ("Ready. Press Enter", ""),
        ],
    )
    chosen = (state / "active.json").read_bytes()
    assert json.loads(chosen)["watchdogMetered"] is True
    assert "SOCKS5" in call("ports")
    for _ in range(25):
        if json.loads(call("status", "--json"))["state"] == "verified":
            break
        time.sleep(0.5)
    else:
        raise AssertionError("manual connection failed")
    second = urlsplit(endpoints["SocksOpen"])
    dialog(
        boot,
        env,
        ["providers", "add", "spare", "--manual", "--type", "socks5"],
        [
            ("Host or IP (hidden)", second.hostname),
            ("Port", str(second.port)),
            ("Username, optional (hidden)", ""),
            ("Residential or pay per GB?", "n"),
        ],
    )
    call(
        "providers",
        "add",
        "office",
        "--proxy",
        "--metered",
        "--stdin",
        secret=endpoints["WebAuth"] + "\n",
    )
    call("refresh")
    rows = json.loads(call("rank", "--json"))["servers"]
    assert sorted((r["transport"], r["metered"]) for r in rows) == [
        ("http", True),
        ("https", True),
        ("socks5", False),
    ]
    assert (state / "active.json").read_bytes() == chosen and server.samples == 0
    call("providers", "remove", "office")
    ports = call("ports")
    service.terminate()
    service.wait(timeout=5)
    for _ in range(45):
        status = json.loads(call("status", "--json"))
        if "spare--" in (state / "state.json").read_text() and status["state"] == "verified":
            break
        time.sleep(1)
    else:
        raise AssertionError("Native outage recovery failed")
    assert status["engine"] == "Built-in" and status["xray"] == "inactive"
    assert "unavailable" in call("xray") and ports == call("ports")
    assert server.samples == 0
    print("HTTPS outage recovered over SOCKS5 with no Xray installed in Watchdog.", flush=True)
    call("uninstall", "--yes")
    assert spare.poll() is None and not state.exists()
    print(
        "Manual connection, hidden fields, cancellation, authenticated HTTPS, SOCKS5 without login and metered imports passed.",
        flush=True,
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        local.run(Path(work), Path(sys.argv[1]).resolve(), dashboard=exercise, native=True)
