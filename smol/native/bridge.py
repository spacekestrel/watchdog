#!/usr/bin/python3 -I
# SPDX-License-Identifier: MPL-2.0
"""One native message per invocation. Uses the per-user Watchdog GUI installation."""

import contextlib
import json
import math
import os
import re
import runpy
import struct
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = Path.home() / ".local/share/watchdog-desktop"
LIB = (ROOT / "current").resolve()
MANIFEST = "io.github.spacekestrel.watchdog_connect.json"


def valid(msg):
    if type(msg) is not dict:
        return False
    action = msg.get("action")
    if action in ("status", "open"):
        return len(msg) == 1
    if action == "auto":
        return len(msg) == 2 and type(msg.get("enabled")) is bool
    if action == "serverGroup":
        return (
            set(msg) == {"action", "group", "expected"}
            and type(msg["expected"]) is str
            and (msg["expected"] == "" or re.fullmatch("d[a-f0-9]{32}", msg["expected"]))
            and (msg["group"] is None or type(msg["group"]) is dict)
        )
    if action != "hop" or set(msg) - {"action", "id", "count", "country", "fastest"}:
        return False
    if "id" in msg:
        return (
            len(msg) == 2
            and type(msg["id"]) is str
            and bool(re.fullmatch("[a-f0-9]{24}", msg["id"]))
        )
    return (
        type(msg.get("count")) is int
        and 1 <= msg["count"] <= 8
        and type(msg.get("fastest")) is bool
        and (
            "country" not in msg
            or (
                type(msg["country"]) is str and re.fullmatch("[A-Z]{2}", msg["country"]) is not None
            )
        )
    )


def respond(msg, controls):
    if not valid(msg):
        return dict(error="invalid_request")
    action = msg["action"]
    if action in ("hop", "auto", "serverGroup") and not controls:
        return dict(error="read_only")
    if not (LIB / "watchdog").is_file() or LIB.parent != ROOT / "versions":
        return dict(error="install_watchdog")
    sys.path.insert(0, str(LIB))
    import distribution as dist
    import gui_model as model
    import policy2 as policy
    import records2 as rec
    import runtime

    dist.require_install()
    if policy.ROOT != ROOT or dist.CURRENT.resolve() != LIB:
        return dict(error="wrong_install")
    if action == "open":
        subprocess.Popen(
            [sys.executable, "-IB", str(LIB / "watchdog"), "gui"],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return dict(ok=True)
    cli = runpy.run_path(str(LIB / "watchdog"))
    cli = cli["load_watchdog"].__globals__
    if action == "serverGroup":
        wd = cli["load_watchdog"]()
        if not hasattr(wd, "change_group"):
            return dict(error="group_upgrade")
        if msg["group"] is not None and not policy.valid_server_group(msg["group"]):
            return dict(error="invalid_request")
        return wd.change_group(msg["group"], msg["expected"])
    if action == "auto":
        model.auto_switch(msg["enabled"])
        return dict(ok=True)
    if action == "hop":
        if runtime.status().get("xray") != "active":
            return dict(error="stopped")
        import manage

        opts = (
            dict(server_id=msg["id"])
            if "id" in msg
            else {k: v for k, v in msg.items() if k != "action"}
        )
        with cli["cancel"].handle():
            result = manage.invoke(
                cli, "watchdog_switch", opts, dict(permissions=["switch", "test"])
            )
        return (
            dict(ok=True)
            if result.get("switched")
            else dict(error=result.get("error", "switch_failed"))
        )
    data = model.snapshot(cli)
    # Whitelist the output. A provider can put arbitrary text in labels, even credentials.
    servers = [
        dict(
            id=r["id"],
            cc=rec.exit_code(r["cc"]),
            protocol=r["protocol"]
            if r["protocol"]
            in (
                "HTTP",
                "HTTPS",
                "SOCKS5",
                "VLESS / TCP",
                "VLESS / GRPC",
                "VLESS / WS",
                "VLESS / XHTTP",
                "VLESS / HTTPUPGRADE",
            )
            else "VLESS",
            ms=rec.metric(r["ms"]),
            score=rec.metric(r["score"]),
            ready=bool(r["ready"]),
            selected=r["path"] == data["current"],
            metered=bool(r["metered"]),
            blocked=bool(r["blocked"]),
        )
        for r in data["rows"]
        if re.fullmatch("[a-f0-9]{24}", r["id"])
    ]
    selected = next((r for r in servers if r["selected"]), None)
    state = data["status"]
    if state not in (
        "verified",
        "unverified",
        "pending",
        "stale",
        "blocked",
        "stopped",
        "starting",
        "stopping",
        "down",
        "unmonitored",
        "offline",
        "DNS unavailable",
        "waking",
    ):
        state = "unknown"
    rates = model.current_rates(data, time.time())
    group = data.get("server_group")
    group_support = hasattr(policy, "valid_server_group")
    return dict(
        ok=True,
        groupSupport=group_support and bool(runtime.status().get("server_groups")),
        activeGroup=group if group_support and policy.valid_server_group(group) else None,
        version=dist.VERSION,
        port=policy.ports()[0],
        state=state,
        controls=controls,
        cc=rec.exit_code(data["cc"]),
        ms=rec.metric(data["delay"]),
        auto=data["auto"],
        selected=selected,
        standby=len(data["pool"]),
        servers=servers[:1000],
        total=len(servers),
        rates=[max(0, int(n)) for n in rates] if rates and all(map(math.isfinite, rates)) else None,
        trend=[int(d + u) for t, d, u in data["traffic"][-32:] if math.isfinite(d + u)],
    )


def main():
    os.umask(0o077)
    access = json.loads((HERE / "access.json").read_text())
    args = sys.argv[1:]
    if not (
        args == [access["origin"]]
        or (len(args) == 2 and Path(args[0]).name == MANIFEST and args[1] == access["gecko"])
    ):
        return 2
    head = sys.stdin.buffer.read(4)
    if len(head) != 4 or not 1 <= (size := struct.unpack("=I", head)[0]) <= 32768:
        return 2
    payload = sys.stdin.buffer.read(size)
    if len(payload) != size:
        return 2
    try:
        with (
            open(os.devnull, "w") as sink,
            contextlib.redirect_stdout(sink),
            contextlib.redirect_stderr(sink),
        ):
            result = respond(json.loads(payload), access["controls"] is True)
        reply = json.dumps(result, allow_nan=False).encode()
    except BlockingIOError:
        reply = b'{"error":"busy"}'
    except (Exception, SystemExit):
        reply = b'{"error":"bridge_error"}'
    sys.stdout.buffer.write(struct.pack("=I", len(reply)) + reply)
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    sys.exit(main())
