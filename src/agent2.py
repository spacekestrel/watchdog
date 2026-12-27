# SPDX-License-Identifier: MPL-2.0
"""Login-session observer. It never writes live proxy configuration or restarts services."""

import concurrent.futures
import html
import os
import subprocess
import time

import policy2 as policy
import probe2
import records2 as rec
import runtime


def notify(opts, kind, message):
    settings = opts["notifications"]
    if not settings["enabled"] or not settings["notify_on_" + kind]:
        return
    try:
        if policy.SNAPPED:
            # core24 supplies Python D-Bus bindings but no notify-send.
            import dbus

            try:
                bus = dbus.SessionBus()
                obj = bus.get_object(
                    "org.freedesktop.Notifications",
                    "/org/freedesktop/Notifications",
                    introspect=False,
                )
                dbus.Interface(obj, "org.freedesktop.Notifications").Notify(
                    "Watchdog",
                    dbus.UInt32(0),
                    "network-vpn",
                    "Watchdog",
                    html.escape(message),
                    dbus.Array([], signature="s"),
                    dbus.Dictionary({}, signature="sv"),
                    dbus.Int32(-1),
                    timeout=4,
                )
            except dbus.DBusException:
                print("Desktop notification unavailable", flush=True)
            return
        subprocess.run(
            [
                "notify-send",
                "--app-name=Watchdog",
                "--icon=network-vpn",
                "--",
                "Watchdog",
                html.escape(message),
            ],
            timeout=4,
            check=True,
        )
    except (OSError, ImportError, subprocess.SubprocessError) as e:
        print("Desktop notification unavailable", type(e).__name__, flush=True)


def service():
    state = runtime.status()
    return (state["xray"], state["xray-watchdog"], state.get("instance"))


def ingest(c, wd, items, data):
    if not data:
        return
    # Import the v1 ring once. Subsequent v2 reports carry only a short hand-off buffer.
    last = rec.meta(c, "sample", 0)
    if data.get("updated", 0) > last:
        for t, ok, dt in data.get("history", []):
            if t <= last:
                continue
            extra = data.get("observations", {}).get(str(t), {})
            current = t == data.get("probed")
            item = items.get(extra.get("config") or (data.get("config") if current else None), {})
            status = extra.get("status") or (data.get("status") if current else None)
            state = status or ("pass" if ok else "down")
            ms = extra.get("ms", data.get("latency") if current else None)
            c.execute(
                "INSERT OR IGNORE INTO samples VALUES(?,?,?,?,?)",
                (t, item.get("id"), state, ms, dt),
            )
            last = max(t, last)
        rec.save(c, "sample", last)
    last_event = rec.meta(c, "last_event", 0)
    for t, kind, detail in data.get("events", []):
        if t > last_event:
            rec.event(c, kind, detail, at=t)
            last_event = t
    rec.save(c, "last_event", last_event)


def tick(c, wd, items, opts, states, values, now):
    xray, daemon, process = states
    data = wd.load_json(wd.STATUS, {})
    selection = wd.load_json(wd.STATE_FILE, {})
    path = selection.get("config")
    selected = selection.get("at")
    item = items.get(path, {})
    sid = item.get("id")
    old = rec.meta(c, "current", {})
    messages = []
    previous = rec.meta(c, "tick", now)
    gap = now - previous
    offset = time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()
    asleep = offset - rec.meta(c, "suspend_offset", offset)
    rec.save(c, "suspend_offset", offset)
    if gap > 35:
        if asleep > 4 and asleep <= gap + 5:
            rec.event(c, "sleep", f"{int(asleep)}s suspended")
        else:
            rec.event(c, "gap", f"{int(gap)}s without observer samples")
    rec.save(c, "tick", now)
    ingest(c, wd, items, data)
    refresh = wd.load_json(policy.STORE / "refresh-status.json", {})
    if refresh.get("at", 0) > rec.meta(c, "refresh", 0):
        rec.event(c, "refresh", refresh["result"], at=refresh["at"])
        rec.save(c, "refresh", refresh["at"])
        if refresh["result"] == "failed" and now - refresh["at"] < 60:
            messages.append(
                ("failure", "Subscription refresh failed · check watchdog refresh --dry")
            )
    status = data.get("status", "pending")
    if xray == daemon == "inactive":
        status = "stopped"
    elif daemon != "active":
        status = "unmonitored"
    elif xray != "active":
        status = "proxy " + xray
    elif data.get("config") != path:
        status = "pending"
    elif now - data.get("updated", 0) > max(120, opts["monitoring"]["check_interval"] + 60):
        status = "stale"
    if old.get("state") != status:
        rec.event(c, "health", status, sid)
        if status == "stopped" or old.get("state") == "stopped":
            rec.event(
                c, "service", "Services stopped" if status == "stopped" else "Services resumed", sid
            )
        if status in (
            "down",
            "blocked",
            "proxy failed",
            "proxy inactive",
            "stale",
            "rollback · retry pending",
            "offline",
            "DNS unavailable",
        ):
            if now - rec.meta(c, "warning", 0) > 180:
                messages.append(("failure", "Connection issue · " + status))
                rec.save(c, "warning", now)
    switched = selected and selected != old.get("selected")
    if switched:
        if old.get("id"):
            rec.event(c, "session", str(round(old.get("seconds", 0))), old["id"])
        duration = (
            data.get("history", [])[-1][-1]
            if data.get("history") and data.get("updated", 0) >= selected
            else None
        )
        detail = "Automatic switch" if duration is not None else "Selection"
        if duration is not None:
            detail += f" · {duration:.1f}s"
        rec.event(c, "switch", detail, sid, selected)
        if old.get("selected") and gap < 35:
            messages.append(
                (
                    "switch",
                    old.get("label", "Previous route")
                    + " → "
                    + item.get("label", "New route")
                    + (f" · {duration:.1f}s" if duration is not None else ""),
                )
            )
        old["seconds"] = 0
    seconds = old.get("seconds", 0)
    if not switched and 0 < gap < 35 and status in ("verified", "unverified"):
        seconds += gap
    rec.save(
        c,
        "current",
        dict(
            selected=selected, state=status, id=sid, label=item.get("label", "—"), seconds=seconds
        ),
    )
    counter = (
        dict(at=now, process=process, rx=values[0], tx=values[1]) if values and process else None
    )
    diff = rec.delta(rec.meta(c, "counter"), counter)
    if diff is not None and not switched:
        c.execute("INSERT OR IGNORE INTO traffic VALUES (?,?,?,?,?)", (now, sid, *diff))
    rec.save(c, "counter", counter)
    return status, messages


def catalog(c, wd, items, opts):
    known = wd.survey_map()
    active = wd.last_config()
    for path, it in items.items():
        c.execute(
            "REPLACE INTO servers VALUES(?,?,?,?)",
            (it["id"], it["label"], it["transport"], time.time()),
        )
        r = known.get(path, {})
        if r.get("at") and "ok" in r and r["at"] >= time.time() - 7 * rec.DAY:
            if r["at"] < os.stat(path).st_mtime:
                continue
            if r["ok"] and path == active:
                last = c.execute(
                    "SELECT max(at) FROM trials WHERE server=? AND source='survey'", (it["id"],)
                ).fetchone()[0]
                if last and last > r["at"] - 3600:
                    continue
            # Sniff already recorded the same attempt, including measured latency.
            if c.execute(
                "SELECT 1 FROM trials WHERE server=? AND source!='survey' AND abs(at-?)<10 AND ok=?",
                (it["id"], r["at"], int(bool(r["ok"]))),
            ).fetchone():
                continue
            rec.record(
                c,
                it,
                dict(
                    ok=r["ok"],
                    country=r.get("country") if r["ok"] or r.get("country_at") == r["at"] else None,
                    ms=r.get("latency"),
                ),
                "survey",
                r["at"],
            )
    rows = rec.ranking(c, wd, opts, items=items)
    current = items.get(wd.last_config())
    rec.publish(rows, opts, current)
    return rows, current


def choose(rows, current, opts, now):
    conf = opts["failover"]
    rows = rec.recovery_rows(rows)
    pool = rec.standby(rows, opts, current)
    if not conf["standby_servers"]:
        return None
    if len(pool) >= conf["standby_servers"]:
        oldest = min(pool, key=lambda r: r["at"])
        return oldest if now - oldest["at"] >= conf["standby_ttl"] * 0.60 else None
    eligible = [
        r
        for r in rows
        if r not in pool
        and not r.get("metered")
        and not r["blocked"]
        and not r["cooldown"]
        and not (current and r["path"] == current["path"])
        and not (r["ok"] and now - r["at"] < min(180, conf["standby_ttl"] / 2))
    ]
    hosts = {r["host"] for r in pool}
    if current:
        hosts.add(current["host"])
    transports = {r["transport"] for r in pool}
    return max(
        eligible,
        key=lambda r: (r["host"] not in hosts, r["transport"] not in transports, r["score"]),
        default=None,
    )


def measure_backup(wd, path):
    result = probe2.measure(path, False, True)
    if not result["ok"] and result.get("reason") != "busy" and not wd.network_ready():
        return dict(ok=False, reason="offline")
    return result


def run(wd):
    os.umask(0o077)
    policy.STORE.mkdir(parents=True, exist_ok=True, mode=0o700)
    next_catalog = next_cleanup = next_probe = 0
    items = {}
    target = future = None
    with concurrent.futures.ThreadPoolExecutor(1) as pool:
        while True:
            try:
                opts = policy.settings()
                now = time.time()
                states = service()
                values = rec.counters() if states[0] == "active" else None
                if future and future.done():
                    finished, future = future, None
                    result = finished.result()
                    if result.get("reason") not in ("busy", "offline"):
                        with rec.db() as c:
                            rec.record(c, target, result, "standby")
                    else:
                        next_probe = now + 15
                    next_catalog = 0
                if now >= next_catalog or wd.last_config() not in items:
                    items = rec.inventory(wd)
                with rec.db() as c:
                    status, messages = tick(c, wd, items, opts, states, values, now)
                    if now >= next_cleanup:
                        rec.cleanup(c, opts["history"]["retention_days"])
                        next_cleanup = now + 3600
                    if now >= next_catalog:
                        rows, current = catalog(c, wd, items, opts)
                        next_catalog = now + 30
                for kind, msg in messages:
                    notify(opts, kind, msg)
                if future is None and now >= next_probe and status in ("verified", "unverified"):
                    current = items.get(wd.last_config())
                    target = choose(rows, current, opts, now)
                    if target:
                        future = pool.submit(measure_backup, wd, target["path"])
                    interval = opts["failover"]["standby_interval"]
                    next_probe = now + (
                        min(interval, 30)
                        if len(rec.standby(rows, opts, current))
                        < opts["failover"]["standby_servers"]
                        else interval
                    )
            except Exception as e:
                print("Observer retry ·", type(e).__name__, flush=True)
                next_catalog = 0
            time.sleep(5)
