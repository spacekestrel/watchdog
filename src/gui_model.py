# SPDX-License-Identifier: MPL-2.0
"""Data for the native window. A fresh interpreter runs cancellable dashboard jobs."""

import contextlib
import io
import json
import math
import os
import random
import runpy
import subprocess
import sys
import time
from pathlib import Path

LIB = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(LIB))

import console2
import distribution as dist
import jobs3
import onboard
import personality3
import policy2 as policy
import records2 as rec
import runtime
import screen3

CITIES = (
    ("PL", "Warsaw", "HTTPS", "Office", 102),
    ("DE", "Frankfurt", "SOCKS5", "Backup", 92),
    ("NL", "Amsterdam", "HTTPS", "Office", 108),
    ("SE", "Stockholm", "HTTP", "Travel", 142),
)
ONLINE = personality3.ONLINE
SLOW_MS = 500


def profile(row):
    """Only keep the fields the window actually displays or needs for exact selection."""
    keys = "path id cc score at ok blocked metered ms speed ready".split()
    mode = row["transport"].upper()
    if mode not in ("HTTP", "HTTPS", "SOCKS5"):
        mode = "VLESS / " + mode
    return dict({key: row[key] for key in keys}, name=screen3.clean(row["label"]), protocol=mode)


def snapshot(cli, days=0, all_events=False):
    wd = cli["load_watchdog"]()
    wd.log = lambda *a: None
    opts = policy.settings(strict=True)
    state = wd.load_json(wd.STATE_FILE, {})
    current = state.get("config")
    stats = wd.load_json(wd.STATUS, {})
    now = time.time()
    status, stale, _, _ = cli["observed_state"](stats, current, now)
    online = status in ONLINE and not stale
    with rec.db() as c:
        ranked = rec.ranking(c, wd, opts)
        active = next((r for r in ranked if r["path"] == current), None)
        pool = rec.standby(ranked, opts, active)
        latency = c.execute(
            "SELECT at,ms FROM samples WHERE at>? ORDER BY at DESC LIMIT 180", (now - 7200,)
        ).fetchall()[::-1]
        traffic = c.execute(
            "SELECT at,rx/seconds,tx/seconds,server FROM traffic WHERE seconds>0 AND at>? ORDER BY at DESC LIMIT 240",
            (now - 1200,),
        ).fetchall()[::-1]
        events = []
        totals = ""
        if days:
            events = [
                (r["at"], r["kind"], screen3.event_summary(r))
                for r in reversed(console2.logs(c, days, history=not all_events, limit=250))
            ]
            rx, tx, _ = rec.traffic(c, days)
            totals = f"↓ {console2.size(rx)}   ↑ {console2.size(tx)}"
    providers = sorted(onboard.catalog()["sources"](policy.LIBRARY))
    return dict(
        status=status,
        current=current,
        server_group=state.get("group"),
        selected=state.get("at"),
        cc=stats.get("country") if online else None,
        delay=stats.get("latency") if online else None,
        rows=list(map(profile, ranked)),
        pool=list(map(profile, pool)),
        latency=list(map(tuple, latency)),
        traffic=[row[:3] for row in traffic],
        same_route=bool(traffic and active and traffic[-1][3] == active["id"]),
        events=events,
        totals=totals,
        options=opts,
        providers=providers,
        auto=not policy.MANUAL_ONLY.exists(),
        mode=personality3.preference(),
        autostart=dist.owned_autostart(dist.AUTOSTART),
        xray=os.access(policy.XRAY, os.X_OK),
    )


def mood(data, recovered=False):
    if data["mode"] == "Professional":
        return "hidden"
    if data["status"] in (*personality3.LOST, "blocked"):
        return "panic"
    if data["status"] not in ONLINE:
        return "sleep"
    if recovered:
        return "cool"
    return "worried" if (data["delay"] or 0) >= SLOW_MS else "normal"


def current_rates(data, now):
    if data["status"] not in ONLINE or not data["traffic"] or not data["same_route"]:
        return None
    stamp, down, up = data["traffic"][-1]
    if not 0 <= now - stamp < 15 or stamp < (data["selected"] or 0):
        return None
    return down, up


def portal_state(data, rates, testing=False):
    online = data["status"] in ONLINE
    lost = data["status"] in (*personality3.LOST, "blocked")
    flow = rates if online and rates else (0, 0)
    # A log scale keeps both a few KiB/s and a full-speed download legible.
    levels = tuple(min(7, math.ceil(math.log2(1 + max(0, rate) / 512) / 2)) for rate in flow)
    if lost:
        state = "lost"
    elif testing or data["status"] == "pending":
        state = "checking"
    elif not online:
        state = "stopped"
    elif (data["delay"] or 0) >= SLOW_MS:
        state = "slow"
    elif rates is not None and not any(levels):
        state = "idle"
    else:
        state = "work"
    return dict(online=online, lost=lost, levels=levels, mode=data["mode"], state=state)


def save_options(original, changes, mode):
    if mode not in personality3.MODES:
        raise ValueError("Invalid personality")
    with runtime.lock("command.lock", True):
        if policy.settings(strict=True) != original:
            raise ValueError("Settings changed elsewhere. Reload before saving.")
        updated = policy.validate(changes)
        policy.write(policy.SETTINGS, policy.as_toml(updated))
        policy.write(policy.STORE / "personality", mode + "\n")


def auto_switch(enabled):
    # Serialize with the daemon. A check being applied must finish first.
    with runtime.lock("switch.lock", True):
        state = runtime.status()
        if (
            not enabled
            and not state.get("manual_switching")
            and state.get("xray-watchdog") != "inactive"
        ):
            raise ValueError("Restart the updated Watchdog monitor before changing this setting.")
        if enabled:
            policy.MANUAL_ONLY.unlink(missing_ok=True)
        else:
            policy.write(policy.MANUAL_ONLY, "1\n")


class Demo:
    """Offline interactive preview. Never create a supervisor, run a job or write preferences."""

    def __init__(self):
        now = time.time()
        self.failed = None
        self.unavailable = {}
        self.current = "PL"
        self.selected = now - 4500
        self.options = policy.validate({})
        self.mode = "Cheems"
        self.status = "verified"
        self.auto = True
        self.events = [
            (now - s, k, text)
            for s, k, text in [
                (60, "standby", "Backup verified · Frankfurt"),
                (180, "standby", "Backup verified · Amsterdam"),
                (4500, "switch", "Connected to Warsaw"),
                (4510, "failure", "Previous route stopped responding"),
                (7800, "refresh", "Subscription checked"),
            ]
        ]
        self.start = now
        self.rows = [
            dict(
                path=cc,
                id=cc,
                name=city + " · " + label,
                cc=cc,
                protocol=mode,
                ms=ms,
                speed=[36, 60, 55, 29][i],
                at=now - [0, 60, 180, 360][i],
                score=91 - i * 4,
                ok=True,
                ready=True,
                metered=False,
                blocked=False,
            )
            for i, (cc, city, mode, label, ms) in enumerate(CITIES)
        ]

    def fail(self):
        self.failed = time.time()
        self.unavailable[self.current] = self.failed + 30
        self.status = "down"
        self.events.insert(0, (self.failed, "failure", "Simulated outage"))

    def select(self, path):
        self.failed = None
        if path:
            self.current = path
            self.unavailable.pop(path, None)
            self.selected = time.time()
            self.status = "verified"
            label = next(r["name"] for r in self.rows if r["path"] == path)
            self.events.insert(0, (time.time(), "switch", "Connected to " + label))
        else:
            self.status = "stopped"
            self.events.insert(0, (time.time(), "service", "Monitoring stopped"))

    def read(self):
        now = time.time()
        n = int((now - self.start) / 5)
        rows = [
            dict(r, blocked=r["cc"] in self.options["preferences"]["blocked_countries"])
            for r in self.rows
        ]
        current = next(r for r in rows if r["path"] == self.current)
        for row in rows:
            if self.unavailable.get(row["path"], 0) > now:
                row.update(ready=False, ok=False, speed=None)
        candidates = [r for r in rows if r != current and not r["blocked"] and r["ready"]]
        pool = candidates[: self.options["failover"]["standby_servers"]]
        if self.failed and self.auto and now - self.failed >= 4 and candidates:
            self.select(candidates[0]["path"])
            return self.read()
        latency, traffic = [], []
        for i in range(n, n + 120):
            t = self.start + (i - 119) * 5
            rng = random.Random(i)
            level = math.sin(i / 4) + 0.4 * math.cos(i / 2) + 0.32 * math.sin(i / 1.35)
            ms = (
                current["ms"]
                + 14 * level
                + rng.randint(-9, 9)
                + sum(
                    a * math.exp(-abs(i % 120 - j) / b)
                    for j, a, b in ((27, 91, 5), (28, 126, 1.1), (83, 137, 2.1), (105, 35, 3.8))
                )
            )
            latency.append((t, round(ms)))
            traffic.append(
                (
                    t,
                    (
                        2.1
                        + 0.24 * level
                        + rng.random() * 0.24
                        + 0.8 * math.exp(-abs(i % 95 - 25) / 6)
                    )
                    * 1048576,
                    (60 + 29 * level + rng.random() * 35 + 370 * math.exp(-abs(i % 63 - 32) / 3))
                    * 1024,
                )
            )
            # After the first sample, cycle through ordinary browsing, idle and heavy load.
            if i >= 120:
                factor = (0.025, 0.035, 0, 0.05, 0.8, 1)[(i - 120) % 6]
                _, down, up = traffic[-1]
                traffic[-1] = (t, down * factor, up * factor)
        online = self.status == "verified"
        if not online:
            latency[-1] = (now, None)
            traffic[-1] = (now, 0, 0)
        return dict(
            status=self.status,
            current=self.current,
            selected=self.selected,
            cc=self.current if online else None,
            delay=latency[-1][1] if online else None,
            rows=rows,
            pool=pool,
            latency=latency,
            traffic=traffic,
            same_route=True,
            events=list(self.events),
            totals="↓ 3.8 GiB   ↑ 412.6 MiB",
            options=self.options,
            mode=self.mode,
            auto=self.auto,
            providers=["Example"],
            autostart=False,
            xray=True,
        )


class Channel:
    """JSON lines over inherited pipes. Never use argv, temporary files or a listening socket for drafts."""

    def __init__(self):
        self.output = sys.stdout.buffer

    def send(self, data):
        self.output.write(data + b"\n")
        self.output.flush()

    def recv(self, limit):
        return sys.stdin.buffer.readline(limit + 1).rstrip(b"\n")


def work(cli, channel, action, options):
    if action == "first":
        with (
            cli["change_lock"](),
            cli["cancel"].protect(),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            onboard.connect(options["path"], options["id"])
        return 0, "Monitoring started"
    if action == "auto":
        auto_switch(options["enabled"])
        return 0, "Auto-switch " + ("enabled" if options["enabled"] else "paused")
    if action == "hop" and options.pop("restart", False):
        rc, message = work(cli, channel, "start", {})
        if rc:
            return rc, message
        jobs3.send(channel, "restarted")
    if action in ("start", "stop", "subscription", "list", "remove", "xray", "autostart"):
        payload = None
        command = [action]
        message = {
            "start": "Monitoring started",
            "stop": "Disconnected",
            "subscription": "Subscription saved",
            "list": "Provider saved",
            "remove": "Provider removed",
            "xray": "Xray ready",
            "autostart": "Startup preference saved",
        }[action]
        if action in ("subscription", "list", "remove"):
            name = options["name"]
            if action == "subscription":
                payload = options["url"].strip()
                if len(payload.splitlines()) != 1:
                    raise ValueError("Enter one HTTPS subscription address.")
                command = ["providers", "add", name, "--stdin"]
            elif action == "list":
                command = ["providers", "add", name, "--file", "-", "--type", options["protocol"]]
                payload = options["url"]
            else:
                command = ["providers", "remove", name]
        if action == "autostart":
            command.append("on" if options["enabled"] else "off")
        if action == "xray":
            command.append("install")
        result = subprocess.run(
            [sys.executable, "-IB", str(LIB / "watchdog"), *command],
            input=payload or "",
            capture_output=True,
            text=True,
        )
        if result.returncode:
            if action in ("subscription", "list"):
                return 1, "Could not import. Check the provider name, addresses and Xray."
            if action == "remove":
                return (
                    1,
                    "Cannot remove that provider. Switch away first and keep at least one source.",
                )
            return 1, "Action failed. Check Settings → Diagnostics."
        return 0, message
    if action not in ("hop", "add", "doctor", "refresh", "sniff"):
        raise ValueError("Unsupported action")
    return jobs3.execute(cli, channel, action, options)


def worker():
    os.umask(0o077)
    cli = runpy.run_path(str(LIB / "watchdog"))
    channel = Channel()
    try:
        with cli["cancel"].handle():
            dist.require_install()
            action, options = json.loads(sys.stdin.buffer.readline(26 << 20))
            rc, message = work(cli, channel, action, options)
    except KeyboardInterrupt:
        rc, message = 130, "Cancelled"
    except BlockingIOError:
        rc, message = 1, "Watchdog is busy. Please retry after the current check."
    except (ValueError, SystemExit) as exc:
        rc, message = 1, str(exc).split("\n")[0][:180]
    except Exception:
        rc, message = 1, "Action failed. Check Watchdog diagnostics."
    jobs3.send(channel, "done", rc=rc, message=message)


if __name__ == "__main__":
    worker()
