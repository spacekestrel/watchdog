# SPDX-License-Identifier: MPL-2.0
"""Private per-user database. Only the current user owns the history."""

import collections
import datetime
import http.client
import json
import math
import re
import sqlite3
import statistics
import time
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path

import policy2 as policy
import runtime

DAY = 86400
SCHEMA = """
CREATE TABLE IF NOT EXISTS samples(
 at REAL PRIMARY KEY, server TEXT, state TEXT, ms INTEGER, recovery REAL);
CREATE TABLE IF NOT EXISTS trials(
 at REAL, server TEXT, ok INTEGER, country TEXT, ms REAL, mbps REAL, source TEXT,
 detail TEXT, PRIMARY KEY(server,at));
CREATE INDEX IF NOT EXISTS trial_time ON trials(at);
CREATE TABLE IF NOT EXISTS events(
 at REAL, kind TEXT, server TEXT, detail TEXT, PRIMARY KEY(at,kind));
CREATE TABLE IF NOT EXISTS servers(
 id TEXT PRIMARY KEY, label TEXT, transport TEXT, seen REAL);
CREATE TABLE IF NOT EXISTS traffic(
 at REAL PRIMARY KEY, server TEXT, rx INTEGER, tx INTEGER, seconds REAL);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
"""


@contextmanager
def db():
    policy.STORE.mkdir(parents=True, mode=0o700, exist_ok=True)
    file = policy.STORE / "history.sqlite3"
    if not file.exists():
        file.touch(mode=0o600, exist_ok=True)
    conn = sqlite3.connect(file, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        if not conn.execute("pragma user_version").fetchone()[0]:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
            conn.execute("PRAGMA user_version=1")
        with conn:
            yield conn
    finally:
        conn.close()


def meta(c, key, default=None):
    row = c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def save(c, key, value):
    c.execute("REPLACE INTO meta VALUES (?,?)", (key, json.dumps(value)))


def event(c, kind, detail, server=None, at=None):
    c.execute(
        "INSERT OR IGNORE INTO events VALUES(?,?,?,?)", (at or time.time(), kind, server, detail)
    )


def record(c, item, result, source, at=None):
    t = at or time.time()
    if result.get("id", item["id"]) != item["id"] or result.get("reason") in (
        "busy",
        "profile changed",
    ):
        return
    c.execute(
        "INSERT OR IGNORE INTO trials VALUES(?,?,?,?,?,?,?,?)",
        (
            t,
            item["id"],
            int(bool(result["ok"])),
            result.get("country"),
            result.get("ms"),
            result.get("speed"),
            source,
            result.get("reason", ""),
        ),
    )
    if source != "survey":
        event(c, source, result.get("reason", "ok"), item["id"], t)


def inventory(wd):
    items = {}
    for path in wd.configs():
        try:
            cfg = wd.read_config(path)
            out = cfg["outbounds"][0]
            transport = policy.outbound_mode(out)
            if not transport:
                continue
            host = out["settings"]["address"]
            items[path] = dict(
                id=policy.fingerprint(path),
                path=path,
                label=policy.safe_label(cfg.get("remarks", Path(path).stem)),
                host=host,
                metered=bool(cfg.get("watchdogMetered")),
                transport=policy.safe_label(transport),
                security=policy.safe_label(out["streamSettings"].get("security", "none")),
            )
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
            continue
    return items


def counters():
    conn = http.client.HTTPConnection("127.0.0.1", policy.METRICS, timeout=1)
    try:
        conn.request("GET", "/debug/vars")
        stats = json.loads(conn.getresponse().read(1048576))["stats"]["outbound"]["proxy"]
        return int(stats["downlink"]), int(stats["uplink"])
    except (OSError, KeyError, ValueError, TypeError, http.client.HTTPException):
        return None
    finally:
        conn.close()


def delta(before, after):
    if not before or not after or before["process"] != after["process"]:
        return None
    seconds = after["at"] - before["at"]
    diff = [after[k] - before[k] for k in ("rx", "tx")]
    if not 0 < seconds < 30 or min(diff) < 0:
        return None
    return (*diff, seconds)


def cleanup(c, days):
    since = time.time() - days * DAY
    for table in ("samples", "trials", "events", "traffic"):
        c.execute("DELETE FROM " + table + " WHERE at<?", (since,))
    c.execute("DELETE FROM servers WHERE seen<?", (since,))


def ranking(c, wd, opts, strategy=None, items=None):
    now = time.time()
    mode = strategy or opts["failover"]["strategy"]
    if items is None:
        items = inventory(wd)
    records = defaultdict(list)
    transports = defaultdict(list)
    current = wd.last_config()
    # Do not let routine ten-minute checks overwhelm real connection attempts.
    for row in c.execute("SELECT * FROM trials WHERE at>? ORDER BY at DESC", (now - 7 * DAY,)):
        records[row["server"]].append(row)
    for it in items.values():
        transports[it["transport"]].extend(r["ok"] for r in records[it["id"]][:12])
    lifetime = defaultdict(list)
    for r in c.execute(
        "SELECT server,detail FROM events WHERE kind='session' AND at>?", (now - 7 * DAY,)
    ):
        lifetime[r[0]].append(float(r[1]))
    known = wd.survey_map()
    ttl = opts["failover"]["standby_ttl"]
    results = []
    for path, it in items.items():
        past = records[it["id"]][:80]
        legacy = known.get(path, {})
        last = dict(past[0]) if past else legacy
        # A survey update immediately following a sniff describes the same test.
        trial = next((r for r in past if r["source"] != "survey"), None)
        if (
            trial
            and last.get("ok")
            and last.get("source") == "survey"
            and trial["ok"]
            and last["at"] - trial["at"] < 10
        ):
            last = dict(trial)
        at = last.get("at") or 0
        ok = last.get("ok")
        cc = next(
            (r["country"] for r in past if r["country"] and now - r["at"] < wd.BLOCKED_MEMORY), None
        ) or (
            legacy.get("country")
            if now - (legacy.get("country_at") or legacy.get("at") or 0) < wd.BLOCKED_MEMORY
            else None
        )
        forbidden = cc in opts["preferences"]["blocked_countries"] and now - at < wd.BLOCKED_MEMORY
        samples = [r["ms"] for r in past if r["ok"] and r["ms"] is not None][:20]
        ms = statistics.median(samples) if samples else legacy.get("latency")
        jitter = statistics.median(abs(v - ms) for v in samples) if len(samples) > 1 else None
        speeds = [r["mbps"] for r in past if r["mbps"] is not None and r["at"] > now - DAY]
        speed = statistics.median(speeds[:4]) if speeds else None
        streak = 0
        for r in past:
            if r["ok"]:
                break
            streak += 1
        cooldown = bool(at and not ok and now - at < opts["failover"]["failure_cooldown"])

        # Exponential recency, with a modest boost to observations at this time of day.
        def weight(r):
            age = max(0, now - r["at"])
            return math.exp(-age / (3 * DAY)) * (
                1.3 if min(age % DAY, DAY - age % DAY) < 7200 else 1
            )

        rate = (1 + sum(weight(r) * r["ok"] for r in past)) / (2 + sum(map(weight, past)))
        if not past and ok is not None:
            rate = 0.65 if ok else 0.35
        trans = transports[it["transport"]]
        mix = (sum(trans) + 1) / (len(trans) + 2)
        life = (
            statistics.mean(lifetime[it["id"]]) if lifetime[it["id"]] else legacy.get("lifetime", 0)
        )
        quality = 1 / (1 + (ms if ms is not None else 900) / 350)
        steadiness = 1 / (1 + (jitter if jitter is not None else 120) / 100)
        fresh = max(0, 1 - (now - at) / DAY) if ok else 0
        fast = min(1, (speed or 0) / 40)
        base = (
            48 * rate
            + 12 * quality
            + 8 * steadiness
            + 8 * mix
            + 8 * min(1, life / 7200)
            + 10 * fresh
            + 6 * fast
        )
        if mode == "fast":
            base = 0.45 * base + 35 * fast + 20 * quality
        score = round(
            max(
                0,
                min(
                    100,
                    base
                    + (5 if cc in opts["preferences"]["preferred_countries"] else 0)
                    - min(25, 6 * streak)
                    - 20 * cooldown,
                ),
            )
        )
        ready = bool(
            path != current
            and not it.get("metered")
            and past
            and ok
            and last.get("country")
            and not forbidden
            and 0 <= now - at < ttl
            and last.get("source") in ("standby", "sniff", "benchmark", "trial")
        )
        results.append(
            dict(
                it,
                score=score,
                at=at,
                ok=ok,
                cc=cc,
                ready=ready,
                blocked=forbidden,
                cooldown=cooldown,
                ms=ms,
                jitter=jitter,
                speed=speed,
                rate=rate,
                count=len(past),
                passed=sum(r["ok"] for r in past),
                life=life,
            )
        )
    results.sort(key=lambda i: (i["blocked"], i["cooldown"], -i["score"], i["path"]))
    return results


def diverse(rows, n, current=None):
    """Prefer a different machine first, then a different transport."""
    pool = list(rows)
    hosts = {current["host"]} if current else set()
    transports = {current["transport"]} if current else set()
    selected = []
    while pool and len(selected) < n:
        item = max(
            pool,
            key=lambda r: (r["host"] not in hosts, r["transport"] not in transports, r["score"]),
        )
        hosts.add(item["host"])
        transports.add(item["transport"])
        selected.append(item)
        pool.remove(item)
    return selected


def recovery_rows(rows):
    """Keep automatic standby checks and the dashboards inside the chosen group."""
    try:
        state = json.loads(policy.limited(policy.STORE / "state.json"))
    except FileNotFoundError:
        return rows
    except (OSError, ValueError):
        return []
    if not isinstance(state, dict):
        return []
    if "group" not in state:
        return rows
    if not policy.valid_server_group(state["group"]):
        return []
    ids = set(state["group"]["members"])
    return [r for r in rows if r["id"] in ids and not r.get("metered") and not r["blocked"]]


def standby(rows, opts, current):
    rows = recovery_rows(rows)
    return diverse([r for r in rows if r["ready"]], opts["failover"]["standby_servers"], current)


def publish(rows, opts, current):
    ready = standby(rows, opts, current)
    ttl = opts["failover"]["standby_ttl"]
    order = [
        dict(path=i["path"], id=i["id"], expires=i["at"] + ttl if i in ready else 0)
        for i in ready + [r for r in rows if r not in ready]
        if not i["blocked"]
    ]
    policy.write(
        policy.PLAN,
        json.dumps(dict(at=time.time(), order=order, strategy=opts["failover"]["strategy"])),
    )


def recent(c, days=1):
    return list(
        c.execute("SELECT * FROM samples WHERE at>=? ORDER BY at", (time.time() - days * DAY,))
    )


def traffic(c, days=1):
    return c.execute(
        "SELECT coalesce(sum(rx),0),coalesce(sum(tx),0),coalesce(sum(seconds),0) FROM traffic WHERE at>=?",
        (time.time() - days * DAY,),
    ).fetchone()


# Machine views never serialize raw rows, log messages or provider-controlled text.
def exit_code(value):
    return value if isinstance(value, str) and re.fullmatch("[A-Z]{2}", value) else None


def metric(value):
    return value if type(value) in (float, int) and math.isfinite(value) and value >= 0 else None


def server_view(row, current):
    transport = row["transport"]
    return dict(
        server_id=row["id"],
        selected=row["path"] == current,
        transport=transport
        if transport in ("tcp", "grpc", "ws", "xhttp", "httpupgrade", "http", "https", "socks5")
        else "other",
        country=exit_code(row["cc"]),
        metered=bool(row["metered"]),
        blocked=bool(row["blocked"]),
        ready=bool(row["ready"]),
        score=metric(row["score"]),
        latency_ms=metric(row["ms"]),
        mbps=metric(row["speed"]),
        checks=row["count"],
        passed=row["passed"],
    )


def history_view(c, period):
    now = time.time()
    if period == "yesterday":
        # Calculate both midnights independently across daylight saving changes.
        today = datetime.date.fromtimestamp(now)
        start, end = [
            time.mktime(d.timetuple()) for d in (today - datetime.timedelta(days=1), today)
        ]
    else:
        start, end = now - DAY, now
    args = (start, end)
    rows = c.execute("SELECT state,ms,recovery FROM samples WHERE at>=? AND at<? ORDER BY at", args)
    counts = collections.Counter()
    delays = []
    recoveries = 0
    for state, ms, recovery in rows:
        if state in ("pass", "verified", "unverified"):
            counts["passed"] += 1
            if metric(ms) is not None:
                delays.append(ms)
        elif state in ("down", "blocked", "offline", "DNS unavailable"):
            counts["dns" if state == "DNS unavailable" else state] += 1
        if metric(recovery) is not None:
            recoveries += 1
    down, up = c.execute(
        "SELECT coalesce(sum(rx),0),coalesce(sum(tx),0) FROM traffic WHERE at>=? AND at<?", args
    ).fetchone()
    checks = counts["passed"] + counts["down"] + counts["blocked"]
    return dict(
        period=period,
        start_unix=int(start),
        end_unix=int(end),
        checks=checks,
        passed=counts["passed"],
        failed=counts["down"],
        blocked=counts["blocked"],
        offline_samples=counts["offline"],
        dns_samples=counts["dns"],
        recoveries=recoveries,
        median_ms=statistics.median(delays) if delays else None,
        peak_ms=max(delays, default=None),
        download_bytes=metric(down),
        upload_bytes=metric(up),
    )


def machine_view(cli, name, options):
    with db() as c:
        if name == "history":
            return history_view(c, options.get("period", "24h"))
        wd = cli["load_watchdog"]()
        current = wd.last_config()
        rows = ranking(c, wd, policy.settings(strict=True))
        if name == "servers":
            country = options.get("country")
            selected = [
                server_view(row, current) for row in rows if not country or row["cc"] == country
            ]
            offset = options.get("offset", 0)
            return dict(
                total=len(selected), servers=selected[offset : offset + options.get("limit", 50)]
            )
        data = wd.load_json(wd.STATUS, {})
        state, stale, xray, monitor = cli["observed_state"](data, current, time.time())
        states = ("active", "inactive", "activating", "deactivating", "failed")
        allowed = states + (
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
            "standby",
            "waking",
            "rollback · retry pending",
        )
        row = next((r for r in rows if r["path"] == current), None)
        engine = runtime.active_engine()
        view = dict(
            state=state if state in allowed else "unknown",
            engine=engine,
            proxy=xray if xray in states else "unknown",
            xray="inactive" if engine == "Built-in" else xray if xray in states else "unknown",
            monitor=monitor if monitor in states else "unknown",
            selected_id=row["id"] if row else None,
            country=None if stale else exit_code(data.get("country")),
            latency_ms=None if stale else metric(data.get("latency")),
            profiles=len(rows),
            standby=len(standby(rows, policy.settings(), row)),
        )
        if name == "diagnose":
            issues = []
            if not rows:
                issues.append("no_profiles")
            elif not row:
                issues.append("no_selection")
            if view["state"] != "verified":
                issues.append(view["state"])
            if not view["standby"] and policy.settings()["failover"]["standby_servers"]:
                issues.append("no_verified_standby")
            view["issues"] = issues
        view["history"] = history_view(c, options.get("period", "24h"))
        return view
