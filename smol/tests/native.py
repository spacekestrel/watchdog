# SPDX-License-Identifier: MPL-2.0
"""Start a disposable production engine against loopback-only fake providers."""

import json
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote, urlsplit

BASE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BASE / "native"), str(BASE.parent / "tests/integration")]
import check as proxy_check
import install
import local
import proxy_pool


def verify_checks(work, server, endpoints):
    # Exercise the actual curl path, with a loopback destination and disposable test CA.
    run = subprocess.run
    ca = str(work / "cert.pem")

    def local_curl(cmd, **kwargs):
        assert cmd[:4] == ["/usr/bin/curl", "-q", "--config", "-"] and cmd[-1].startswith(
            "https://127.0.0.1:"
        )
        assert not any("proxy-secret" in arg for arg in cmd)
        return run([*cmd[:-1], "--cacert", ca, "--proxy-cacert", ca, cmd[-1]], **kwargs)

    with (
        patch.object(proxy_check, "DESTINATION", f"https://127.0.0.1:{server.server_port}/test204"),
        patch.object(local.Reply, "do_HEAD", local.Reply.do_GET, create=True),
        patch.object(proxy_check.subprocess, "run", local_curl),
    ):
        server.feeds["/feed/trace"] = (200, b"ip=192.0.2.27\nloc=PT\nother=redacted\n")
        for key in ["WebOpen", "WebAuth", "SecureOpen", "SecureAuth", "SocksOpen"]:
            url = urlsplit(endpoints[key])
            auth = (
                dict(username=url.username, password=unquote(url.password))
                if url.username
                else None
            )
            message = dict(
                action="check", scheme=url.scheme, host=url.hostname, port=url.port, auth=auth
            )
            result = proxy_check.check(message)
            assert result == "passed", (key, result)
            with patch.object(
                proxy_check, "TRACE", f"https://127.0.0.1:{server.server_port}/feed/trace"
            ):
                lookup = proxy_check.check({**message, "action": "exit"})
                assert lookup == {"result": "passed", "ip": "192.0.2.27", "cc": "PT"}, lookup
        with patch.object(proxy_check, "TRACE", f"https://127.0.0.1:{server.server_port}/success"):
            assert proxy_check.check({**message, "action": "exit"}) == "failed"
    for bad in [
        dict(host="bad\nurl"),
        dict(scheme="ftp"),
        dict(action="hop"),
        dict(port=True),
        dict(url="other"),
        dict(scheme="http", auth=dict(username="user", password='secret\nurl="other"')),
    ]:
        try:
            proxy_check.settings({**message, **bad})
        except (ValueError, KeyError):
            continue
        raise AssertionError("Invalid input accepted")
    print("Local proxy checks passed for HTTP, HTTPS, their Basic logins and SOCKS5", flush=True)


def check(work, state, call, start_provider, url, env, server):
    home = Path(env["HOME"])
    assert home == work / "tester home"
    endpoints, inbounds = proxy_pool.listeners(work)
    web_port = urlsplit(endpoints["WebOpen"]).port
    start_provider("pool", [r for r in inbounds if r["port"] != web_port])
    web = [r for r in inbounds if r["port"] == web_port]
    primary = start_provider("group", web)
    call(
        "setup",
        "--name",
        "lab",
        "--file",
        "-",
        secret="\n".join([endpoints[k] for k in ["SecureAuth", "SocksAuth", "WebOpen"]]),
    )
    host = home / ".local/lib/watchdog-smol/bridge.py"

    def setup(*args, expected=0):
        p = subprocess.run(
            [sys.executable, "-IB", BASE / "native/install.py", *args],
            env=env,
            cwd=home,
            capture_output=True,
            timeout=8,
        )
        assert p.returncode == expected, p.stderr

    def send(action, firefox=False, bad=False, **kw):
        raw = json.dumps(dict(action=action, **kw)).encode()
        origin = [install.NAME + ".json", install.GECKO] if firefox else [install.ORIGIN]
        proc = subprocess.run(
            [host, *(["unexpected"] if bad else origin)],
            env=env,
            cwd=home,
            input=struct.pack("=I", len(raw)) + raw,
            capture_output=True,
            timeout=50,
        )
        if bad:
            assert proc.returncode == 2 and not proc.stdout
            return
        assert proc.returncode == 0, proc.stderr
        assert struct.unpack("=I", proc.stdout[:4])[0] == len(proc.stdout) - 4
        for item in (
            b"proxy-secret",
            b"private-user",
            b"127.0.0.1",
            b"SecureAuth",
            b"/.local/",
            b"vless://",
        ):
            assert item not in proc.stdout
        return json.loads(proc.stdout[4:])

    setup()
    setup("--checks-only", "--allow-control", expected=2)
    before_host = host.read_bytes()
    setup("--checks-only")
    helper = home / ".local/lib/watchdog-smol-checks/check.py"
    assert helper.is_file()
    assert (
        subprocess.run([helper, "invalid"], env=env, cwd=home, capture_output=True).returncode == 2
    )
    verify_checks(work, server, endpoints)
    setup("--checks-only", "--remove")
    assert not helper.exists() and host.read_bytes() == before_host
    send("status", bad=True)
    for action, opts in [
        ("auto", dict(enabled="false")),
        ("hop", dict(id="xyz")),
        ("hop", dict(count=999, fastest=True)),
        ("status", dict(extra=1)),
        ("exec", {}),
    ]:
        assert send(action, **opts) == {"error": "invalid_request"}
    assert send("auto", enabled=False)["error"] == "read_only"
    assert send("hop", count=1, fastest=False)["error"] == "read_only"
    assert send("serverGroup", group=None, expected="")["error"] == "read_only"
    before = send("status", firefox=True)
    assert before.get("state") == "verified" and before["total"] == 3, before
    assert before["port"] == json.loads((state / "ports.json").read_text())[0]
    print(
        "Host framing, permissions, credential filtering, dynamic port and real route OK",
        flush=True,
    )
    setup("--allow-control")
    assert before["groupSupport"] and before["activeGroup"] is None
    members = [
        next(r["id"] for r in before["servers"] if r["protocol"] == p) for p in ("HTTP", "SOCKS5")
    ]
    group = dict(id="d" + "1" * 32, auto=False, members=members)

    def use(g, expected=""):
        return send("serverGroup", group=g, expected=expected, firefox=True)

    for bad in [
        dict(group, auto=1),
        dict(group, members=members[:1]),
        dict(group, members=members * 2),
        dict(group, name="not allowed"),
    ]:
        assert use(bad)["error"] == "invalid_request"
    assert use(dict(group, members=[members[0], "0" * 24]))["error"] == "group_failed"
    assert send("status")["selected"]["id"] == before["selected"]["id"]
    assert send("auto", enabled=False)["ok"] and not send("status")["auto"]
    assert use(group)["error"] == "auto_paused"
    assert send("auto", enabled=True)["ok"] and send("status")["auto"]
    assert use(group).get("ok")
    current = send("status")
    assert current["activeGroup"] == group and current["selected"]["id"] == members[0], current
    assert use(None)["error"] == "group_changed"
    primary.terminate()
    primary.wait(timeout=5)
    deadline = time.monotonic() + 70
    while time.monotonic() < deadline:
        current = send("status")
        assert current["activeGroup"] == group and current["selected"]["id"] in members, current
        if current["selected"]["id"] == members[1]:
            break
        time.sleep(1)
    assert current["selected"]["id"] == members[1], current
    start_provider("group-restored", web)
    assert use(None, group["id"])["ok"]
    assert send("status")["activeGroup"] is None
    assert use(dict(group, auto=True))["ok"]
    before = send("status")
    print(
        "Desktop group activation, real provider failure, group recovery and release OK", flush=True
    )
    dest = next(r for r in before["servers"] if not r["selected"])
    assert send("hop", id="f" * 24)["error"] == "no_eligible_alternative"
    assert send("status")["selected"]["id"] == before["selected"]["id"]
    result = send("hop", id=dest["id"])
    assert result.get("ok") and send("status")["selected"]["id"] == dest["id"], result
    assert send("status")["activeGroup"] is None
    result = send("hop", count=2, fastest=True, country="PT")
    assert result.get("ok") and send("status")["selected"]["id"] != dest["id"], result
    print(
        "Auto-switch, stale choice rejection, exact switch, two-candidate desktop race OK",
        flush=True,
    )
    call("xray", "use", str(work / "external-xray"))
    call("providers", "add", "lab2", "--stdin", secret=url + "secret-one\n")
    vless = next(r for r in send("status")["servers"] if r["protocol"].startswith("VLESS"))
    assert send("hop", id=vless["id"])["ok"]
    assert send("status")["selected"]["id"] == vless["id"]
    print("Confirmed switch to a real local VLESS server OK", flush=True)
    call("stop")
    assert send("status")["state"] == "stopped"
    assert send("hop", id=dest["id"])["error"] == "stopped"
    setup("--remove")
    assert not host.exists() and (state / "ports.json").is_file()
    foreign = home / ".mozilla/native-messaging-hosts" / (install.NAME + ".json")
    foreign.write_text("other")
    setup(expected=2)
    assert foreign.read_text() == "other" and not host.exists()
    print("Stop detection, uninstall and unrelated file preservation OK", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        local.run(Path(work), Path(sys.argv[1]).resolve(), dashboard=check, native=True)
