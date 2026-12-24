# SPDX-License-Identifier: MPL-2.0
"""Command-line reports and non-interactive Watchdog views. Reports use fixed, non-identifying fields."""

import collections
import datetime
import os
import shlex
import shutil
import sqlite3
import statistics
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import agent2
import policy2 as policy
import records2 as rec
import runtime

LIB = Path(__file__).resolve().parent


def size(n):
    if n is None:
        return "—"
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(n) < 1024 or unit == "TiB":
            return f"{n:.1f} {unit}"
        n /= 1024


def elapsed(t):
    if not t:
        return "never"
    d = max(0, int(time.time() - t))
    if d < 60:
        return f"{d}s"
    if d < 3600:
        return f"{d // 60}m"
    if d < 86400:
        return f"{d // 3600}h"
    return f"{d // 86400}d"


def settings(args):
    file = policy.SETTINGS
    repair = args.command == "settings" and args.edit
    opts = policy.settings(strict=not repair)
    if args.command == "notifications":
        n = opts["notifications"]
        n.update(
            enabled=args.mode != "off", notify_on_switch=args.mode == "on", notify_on_failure=True
        )
    elif args.edit:
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            draft = Path(d) / "settings.toml"
            draft.write_text(
                policy.limited(file, 16384).decode() if file.exists() else policy.as_toml(opts)
            )
            editor = shlex.split(os.environ.get("VISUAL") or os.environ.get("EDITOR") or "nano")
            if subprocess.call(editor + [str(draft)]):
                return 1
            opts = policy.validate(tomllib.loads(draft.read_text()))
    elif args.key:
        if args.value is None or "." not in args.key:
            raise ValueError("Use watchdog settings section.option value")
        group, key = args.key.split(".", 1)
        if key not in opts.get(group, {}):
            raise ValueError("Unknown setting")
        old = opts[group][key]
        raw = args.value
        if type(old) is str:
            value = raw
        elif type(old) is list:
            value = [v.strip().upper() for v in raw.split(",") if v.strip()]
        elif type(old) is bool and raw in ("true", "false"):
            value = raw == "true"
        elif type(old) is int:
            value = int(raw)
        else:
            raise ValueError("Expected true or false")
        opts[group][key] = value
        opts = policy.validate(opts)
    else:
        print(file)
        print(policy.as_toml(opts))
        print("Change with watchdog settings --edit or watchdog settings failover.strategy fast")
        return
    policy.write(file, policy.as_toml(opts))
    if args.command == "notifications":
        print("Notifications · " + args.mode)
    else:
        print("Settings saved · changes apply on the next check")


def rank_view(wd, args):
    opts = policy.settings()
    with rec.db() as c:
        rows = rec.ranking(c, wd, opts, "fast" if args.fast else "stable" if args.stable else None)
    if args.country:
        rows = [r for r in rows if r["cc"] == args.country]
        if not rows:
            print("  No matching profiles with measured country " + policy.safe_label(args.country))
            return
    print("  Score   Exit    Median    Jitter    Mbit/s    Passed     Age    Profile")
    for r in rows:

        def fmt(key, r=r):
            return f"{r[key]:.0f} ms" if r[key] is not None else "—"

        speed = f"{r['speed']:.1f}" if r["speed"] is not None else "—"
        ratio = f"{r['passed']}/{r['count']}" if r["count"] else "—"
        flag = (
            "blocked"
            if r["blocked"]
            else "cooldown"
            if r["cooldown"]
            else "ready"
            if r["ready"]
            else ""
        )
        print(
            f"  {r['score']:>4}    {r['cc'] or '—':>3}   {fmt('ms'):>8}  {fmt('jitter'):>8}  {speed:>8}  {ratio:>8}   {elapsed(r['at']):>5}    {r['label']}  {r['transport']}  {flag}"
        )
    print("\n  Last 7 days · isolated downloads expire after 24h · — means no measurement")


def standby_view(wd):
    opts = policy.settings()
    items = rec.inventory(wd)
    with rec.db() as c:
        rows = rec.ranking(c, wd, opts, items=items)
    return rec.standby(rows, opts, items.get(wd.last_config()))


def summary(c, days):
    rows = rec.recent(c, days)
    counts = collections.Counter(r["state"] for r in rows)
    passing = sum(counts[k] for k in ("verified", "unverified", "pass"))
    total = passing + counts["down"] + counts["blocked"]
    times = [r["recovery"] for r in rows if r["recovery"] is not None]
    delays = [r["ms"] for r in rows if r["ms"] is not None]
    rx, tx, observed = rec.traffic(c, days)
    limit = max(120, policy.settings()["monitoring"]["check_interval"] + 60)
    gaps = [
        b["at"] - a["at"] for a, b in zip(rows, rows[1:], strict=False) if b["at"] - a["at"] > limit
    ]
    return [
        f"Window         {days} day(s) · first sample {elapsed(rows[0]['at']) + ' ago' if rows else 'pending'}",
        f"Tunnel checks  {passing}/{total}" + (f" · {100 * passing / total:.2f}%" if total else ""),
        f"Failovers      {len(times)}"
        + (f" · median {statistics.median(times):.1f}s · worst {max(times):.1f}s" if times else ""),
        f"Median delay   {statistics.median(delays):.0f} ms" if delays else "Median delay   —",
        f"Offline / DNS  {counts['offline']} / {counts['DNS unavailable']} checks",
        f"Coverage gaps  {len(gaps)} · {sum(gaps) / 3600:.2f} h between samples",
        f"Proxy traffic  ↓ {size(rx)}   ↑ {size(tx)} · {observed / 3600:.2f} h measured",
    ]


def logs(c, days, history=False, after=0, limit=25):
    since = max(time.time() - days * rec.DAY, after)
    extra = (
        " AND kind IN ('switch','session','failure','rollback','recovery','backoff','restart','gap','sleep','service','wake','refresh')"
        if history
        else ""
    )
    return list(
        reversed(
            c.execute(
                "SELECT events.*,servers.label FROM events LEFT JOIN servers ON events.server=servers.id "
                "WHERE at>?" + extra + " ORDER BY at DESC LIMIT ?",
                (since, limit),
            ).fetchall()
        )
    )


def format_event(row):
    t = datetime.datetime.fromtimestamp(row["at"]).strftime("%m-%d %H:%M:%S")
    text = row["detail"]
    if row["kind"] == "session":
        text = f"{int(float(text)) // 60} min observed healthy"
    return f"{t}  {row['kind']:<10}  {row['label'] or ''}  {policy.safe_label(text)}"


def doctor(wd):
    try:
        xray, daemon, _ = agent2.service()
    except Exception:
        xray = daemon = "unknown"
    try:
        policy.settings(strict=True)
        valid = True
    except Exception:
        valid = False
    data = wd.load_json(wd.STATUS, {})
    age = time.time() - data.get("updated", 0)
    fresh = 0 <= age < max(120, policy.settings()["monitoring"]["check_interval"] + 60)
    health = data.get("status", "pending") if fresh else "stale"
    if health not in {
        "verified",
        "unverified",
        "pending",
        "blocked",
        "offline",
        "DNS unavailable",
        "down",
        "standby",
        "stale",
        "waking",
        "rollback · retry pending",
    }:
        health = "unknown"
    with rec.db() as c:
        last = rec.meta(c, "tick", 0)
        check = c.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    return [
        ("Proxy service", xray == "active", runtime.active_engine() or xray),
        ("Watchdog service", daemon == "active", daemon),
        (
            "Monitor format",
            data.get("version") == 2,
            "loaded" if data.get("version") == 2 else "upgrade pending",
        ),
        ("Last health check", health in ("verified", "unverified"), health),
        ("Observer", 0 <= time.time() - last < 30, elapsed(last)),
        ("Traffic counters", rec.counters() is not None, "local proxy metrics"),
        ("History", check, "SQLite"),
        ("Settings", valid, "TOML"),
        (
            "Desktop alerts",
            bool(
                (policy.SNAPPED or shutil.which("notify-send"))
                and os.getenv("DBUS_SESSION_BUS_ADDRESS")
            ),
            "session bus",
        ),
        ("Active profile", wd.last_config() in wd.configs(), "on disk"),
        (
            "Subscription",
            os.access(policy.PROVIDERS, os.R_OK),
            "read access",
        ),
        (
            "Deployment",
            not Path(wd.PENDING).exists(),
            "rollback pending" if Path(wd.PENDING).exists() else "settled",
        ),
    ]


def profile_usage(c, days):
    rows = c.execute(
        """
    SELECT coalesce(servers.label,'Unattributed'),sum(rx),sum(tx),sum(seconds)
    FROM traffic LEFT JOIN servers ON servers.id=traffic.server
    WHERE at>? GROUP BY traffic.server ORDER BY sum(rx+tx) DESC LIMIT 10""",
        (time.time() - days * rec.DAY,),
    ).fetchall()
    if rows:
        print("\n  Profile traffic · up to ten most used")
    for label, rx, tx, seconds in rows:
        print(
            f"  ↓ {size(rx):>10}   ↑ {size(tx):>10}   {seconds / 3600:>6.2f} h   {policy.safe_label(label)}"
        )


def diagnostics(wd, args):
    days = args.days
    if not 1 <= days <= 365:
        raise ValueError("Use a range of 1–365 days")
    if args.command in ("doctor", "report"):
        checks = doctor(wd)
        for label, ok, detail in checks:
            print(f"  {'✓' if ok else '!'} {label:<20} {detail}")
        if args.command == "doctor":
            return int(not all(item[1] for item in checks))
    if args.command in ("stats", "report"):
        with rec.db() as c:
            for line in summary(c, days):
                print("  " + line)
            if args.command == "stats":
                profile_usage(c, days)
            if args.command == "report":
                print("  Event counts")
                for kind, n in c.execute(
                    "SELECT kind,count(*) FROM events WHERE at>? GROUP BY kind",
                    (time.time() - days * rec.DAY,),
                ):
                    if kind in (
                        "switch",
                        "rollback",
                        "failure",
                        "restart",
                        "backoff",
                        "gap",
                        "sleep",
                        "service",
                        "probe",
                        "wake",
                        "standby",
                        "refresh",
                    ):
                        print(f"    {kind:<14} {n}")
        return
    if not 1 <= args.limit <= 2000:
        raise ValueError("Use a limit of 1–2000 events")
    after = 0
    while True:
        with rec.db() as c:
            rows = logs(c, days, args.command == "history", after, args.limit)
        for row in rows:
            print(format_event(row), flush=True)
            after = row["at"]
        if not args.follow:
            break
        time.sleep(1)


def graph(rows, width):
    heights = "▁▂▃▄▅▆▇█"
    vals = [r["ms"] for r in rows][-width:]
    ceiling = max([100] + [x for x in vals if x is not None])
    return "".join("·" if v is None else heights[min(7, int(7 * v / ceiling))] for v in vals)


def frame(wd, width, colour=True):
    opts = policy.settings()
    with rec.db() as c:
        now = time.time()
        info = rec.meta(c, "current", {})
        status = (
            info.get("state", "pending")
            if now - rec.meta(c, "tick", 0) < 30
            else "observer offline"
        )
        rows = c.execute(
            "SELECT ms FROM samples WHERE at>? ORDER BY at DESC LIMIT 60", (now - rec.DAY,)
        ).fetchall()[::-1]
        latest = logs(c, 1, limit=4)
        rx, tx, _ = rec.traffic(c, 1)
        speeds = c.execute(
            "SELECT rx/seconds,tx/seconds FROM traffic WHERE at>? ORDER BY at DESC LIMIT 1",
            (now - 15,),
        ).fetchone()
        items = rec.inventory(wd)
        route = items.get(wd.last_config(), {})
        backups = rec.standby(rec.ranking(c, wd, opts, items=items), opts, route)
        network = route.get("transport", "—") + " / " + route.get("security", "—")
        status = runtime.live_state(status, wd.load_json(wd.STATUS, {}).get("updated", 0))
        connected = status in ("verified", "unverified")
        if not connected:
            speeds = None
        country = (wd.load_json(wd.STATUS, {}).get("country") or "—") if connected else "—"
        session = elapsed(info.get("selected")) if info.get("selected") else "—"

    def ink(line, code):
        text = line[: max(1, width - 3)]
        return f"\033[38;5;{code}m{text}\033[0m" if colour else text

    lines = [
        ink("  /ᐠ •ᴥ• ᐟ\\   WATCHDOG  /  LIVE     " + time.strftime("%H:%M:%S"), 141),
        ink("  ─" + "─" * max(0, width - 6), 60),
        ink(
            "  ● " + status.upper() + "   " + info.get("label", "—"),
            85 if status == "verified" else 215,
        ),
        ink(f"  {country}   {network}   ·   selected {session} ago", 110),
        "",
        "  LATENCY    "
        + (
            str(rows[-1]["ms"]) + " ms"
            if connected and rows and rows[-1]["ms"] is not None
            else "—"
        ),
        ink("  " + graph(rows, max(1, width - 5)), 81),
        "",
        "  PROXY      "
        + (f"↓ {size(speeds[0])}/s   ↑ {size(speeds[1])}/s" if speeds else "waiting for counters"),
        f"  PAST 24H   ↓ {size(rx)}    ↑ {size(tx)}",
        "",
        ink(f"  STANDBY   {len(backups)}/{opts['failover']['standby_servers']}", 141),
    ]
    lines.extend(f"  ● {b['label']}   {b['ms']:.0f} ms   {elapsed(b['at'])} ago" for b in backups)
    if not backups:
        lines.append(
            "  No fresh verified backups yet"
            if opts["failover"]["standby_servers"]
            else "  Background checks disabled"
        )
    lines += ["", ink("  EVENTS", 141)] + ["  " + format_event(row) for row in latest]
    return lines


def register(sub, loader, header):
    def dispatch(args):
        try:
            if args.command in ("settings", "notifications"):
                return settings(args)
            wd = loader()
            if args.command == "live":
                return print("\n".join(frame(wd, 78, False)))
            header(args.command)
            if args.command == "rank":
                return rank_view(wd, args)
            if args.command == "standby":
                pool = standby_view(wd)
                for item in pool:
                    print(f"  ● {item['label']} · {item['ms']:.0f} ms · {elapsed(item['at'])} ago")
                if not pool:
                    print("  Waiting for fresh verified backups")
                return
            if args.command == "refresh":
                flags = (["--dry"] if args.dry else []) + (["--rollback"] if args.rollback else [])
                rc = subprocess.call([sys.executable, "-IB", str(LIB / "xray-refresh.py"), *flags])
                return rc
            return diagnostics(wd, args)
        except (ValueError, sqlite3.Error) as e:
            print("Watchdog · " + str(e), file=sys.stderr)
            return 1

    for name in (
        "history",
        "logs",
        "stats",
        "doctor",
        "report",
        "live",
        "settings",
        "notifications",
        "rank",
        "standby",
        "refresh",
    ):
        p = sub.add_parser(name)
        p.set_defaults(func=dispatch)
        if name in ("settings",):
            p.add_argument("--edit", action="store_true")
            p.add_argument("key", nargs="?")
            p.add_argument("value", nargs="?")
        elif name == "notifications":
            p.add_argument("mode", choices=("on", "off", "errors"))
        elif name == "refresh":
            p.add_argument("--dry", action="store_true")
            p.add_argument("--rollback", action="store_true")
        elif name == "live":
            p.add_argument("--once", action="store_true")
        elif name == "rank":
            filters(p)
        elif name != "standby":
            p.add_argument("--days", type=int, default=1)
            p.add_argument("--7d", action="store_const", const=7, dest="days")
            if name in ("logs", "history"):
                p.add_argument("-n", "--limit", type=int, default=30)
                p.add_argument("-f", "--follow", action="store_true")


def filters(parser):
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fast", action="store_true", help="prioritize measured speed")
    mode.add_argument("--stable", action="store_true", help="prioritize reliability")
    parser.add_argument(
        "--country", type=str.upper, metavar="CC", help="require a verified exit country"
    )
