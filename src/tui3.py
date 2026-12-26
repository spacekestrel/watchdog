# SPDX-License-Identifier: MPL-2.0
"""Watchdog's interactive terminal, with the original CLI as the control layer."""

import codecs
import json
import os
import re
import select
import shutil
import sqlite3
import subprocess
import sys
import termios
import time
import tty
from pathlib import Path

import console2 as ui
import distribution as dist
import jobs3
import personality3
import policy2 as policy
import records2 as rec
import runtime
import screen3 as view

# The keys remain identical to the validated TOML interface.
FIELDS = [
    (
        "failover",
        "strategy",
        "Default ranking",
        "Stable favors reliability. Fast favors measured downloads.",
    ),
    (
        "failover",
        "standby_servers",
        "Standby servers",
        "How many backups to keep ready. Set 0 to disable.",
    ),
    (
        "preferences",
        "preferred_countries",
        "Preferred countries",
        "Give these country codes a small ranking boost.",
    ),
    (
        "preferences",
        "blocked_countries",
        "Blocked countries",
        "Known exits in these countries trigger replacement.",
    ),
    ("interface", "personality", "Personality", "←→ Change personality · autosaved"),
    ("interface", "theme", "Theme", "←→ Amber or Classic · autosaved"),
    ("interface", "icon", "App icon", "←→ Change menu icon · autosaved"),
    (
        "providers",
        "providers",
        "Manage providers",
        "Manage subscriptions, single proxies and TXT lists.",
    ),
    ("providers", "ports", "Local proxy ports", "See the HTTP and SOCKS addresses for your apps."),
    (
        "providers",
        "update",
        "Software updates",
        "Show Snap update instructions."
        if policy.SNAPPED
        else "Check signed releases and automatic update preferences.",
    ),
    ("notifications", "enabled", "Desktop alerts", "Allow notifications from Watchdog."),
    (
        "notifications",
        "notify_on_switch",
        "Server changes",
        "Notify when a new route is committed.",
    ),
    (
        "notifications",
        "notify_on_failure",
        "Failures",
        "Notify when checks fail or a refresh is rejected.",
    ),
    (
        "subscription",
        "dry",
        "Check for updates",
        "Check subscriptions and saved proxies without saving changes.",
    ),
    (
        "subscription",
        "refresh",
        "Update profiles",
        "Refresh subscriptions. Replace TXT lists in Manage providers.",
    ),
    (
        "subscription",
        "rollback",
        "Restore snapshot",
        "Recover the previous catalog. Active profile stays pinned.",
    ),
    (
        "refresh",
        "minimum_percent",
        "Size safeguard",
        "Minimum percentage of the old catalog to accept.",
    ),
    ("refresh", "snapshots", "Saved snapshots", "How many previous catalogs to keep locally."),
    ("history", "retention_days", "History retention", "Older data is removed during cleanup."),
    ("monitoring", "check_interval", "Check interval", "Seconds between tunnel checks."),
    ("monitoring", "country_recheck", "Country check", "Seconds between verified exit checks."),
    (
        "monitoring",
        "confirm_delay",
        "Confirm failure",
        "Wait this many seconds before confirming a failed check.",
    ),
    ("monitoring", "wake_grace", "Wake delay", "Wait for networking after sleep."),
    (
        "failover",
        "standby_interval",
        "Standby interval",
        "Seconds between renewal checks once the pool is full.",
    ),
    ("failover", "standby_ttl", "Backup lifetime", "Seconds before verified backups expire."),
    (
        "failover",
        "max_consecutive_failures",
        "Attempt limit",
        "Maximum number of candidates in one recovery pass.",
    ),
    (
        "failover",
        "failure_cooldown",
        "Failure cooldown",
        "Seconds to deprioritize unsuccessful profiles.",
    ),
    (
        "failover",
        "retry_after",
        "Retry delay",
        "Starting delay in seconds after a failed recovery.",
    ),
    (
        "services",
        "start",
        "Start services",
        "Start the proxy and monitor, restoring a paused proxy.",
    ),
    (
        "services",
        "stop",
        "Stop services",
        "Stop the proxy and monitor. GNOME proxy settings stay as they are.",
    ),
    (
        "services",
        "direct",
        "Stop and go direct",
        "Stop services and temporarily pause the GNOME proxy.",
    ),
    (
        "services",
        "share",
        "Enable LAN sharing",
        "Open password-protected ports on all interfaces. Trusted networks only.",
    ),
    (
        "services",
        "rotate",
        "Rotate LAN password",
        "Enable LAN sharing with new credentials and restart the proxy.",
    ),
    ("services", "unshare", "Disable LAN sharing", "Remove LAN listeners and restart the proxy."),
]
SECONDS = {
    "check_interval",
    "country_recheck",
    "wake_grace",
    "confirm_delay",
    "standby_interval",
    "standby_ttl",
    "failure_cooldown",
    "retry_after",
}
SERVICES = {
    "start": ["start"],
    "stop": ["stop"],
    "direct": ["stop", "--direct"],
    "share": ["share"],
    "rotate": ["share", "--rotate"],
    "unshare": ["share", "--disable"],
}
HELP = [
    " 1   Overview     Live checks, traffic and standby pool",
    " 2   Servers      ↑↓ Browse   / Search   S Sort",
    "                  A Add proxy   Paste one or many URLs",
    "                  Ctrl+F Separate fields   Ctrl+R Residential mode",
    "                  Space Mark   B Test marked   Enter Connect",
    "                  Enter with marks opens a race for those profiles",
    "                  X Clear marks   Esc Clear filter",
    " 3   History      ←→ Activity / Recent Events / Traffic   W Window",
    "                  / Search all events in this window",
    " 4   Settings     Enter Edit   Includes updates and services",
    "                  T Theme   M Personality   ←→ Change and save"
    if policy.SNAPPED
    else "                  T Theme   M Personality   I App icon   ←→ Change and save",
    "",
    " H   Hop          Type 7 then Enter to race seven servers",
    "                  ↑↓ Choose field   ←→ Change value",
    "                  C then PL for Poland   * for any exit",
    "                  T Test only   Esc Cancel",
    " B   Benchmark    Preview without switching",
    " P   Ping         Check current tunnel and exit",
    " S   Scan         Check unmetered profiles from Overview",
    " D   Doctor       C copies the sanitized report",
    " R   Servers      L Recent Events   V Service controls",
    " Tab Next page    PgUp/PgDn Scroll    Q Quit",
    "",
    " Closing this app leaves the proxy and monitor running.",
    " All original commands are listed in watchdog help --all.",
]


THEMES = ("Amber", "Classic")


def theme_preference():
    try:
        theme = policy.limited(policy.STORE / "theme", 32).decode().strip()
        if theme in THEMES:
            return theme
    except (OSError, ValueError):
        pass
    return THEMES[0]


def preference_file():
    return policy.STORE / "interface.json"


def preferences():
    try:
        data = json.loads(policy.limited(preference_file(), 2048))
        if (
            type(data["number"]) is int
            and 1 <= data["number"] <= 512
            and type(data["mode"]) is int
            and 0 <= data["mode"] <= 2
            and re.fullmatch("([A-Z]{2})?", data["country"])
        ):
            return data
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        pass
    return dict(number=5, mode=0, country="")


def clamp(value, size):
    return min(max(0, size - 1), max(0, value))


class ProxyForm:
    """One private editor for a single URL, pasted list or separate fields."""

    protocols = (None, "http", "https", "socks5")

    def __init__(self):
        self.parts = False
        self.values = dict.fromkeys(("address", "host", "port", "user", "password", "name"), "")
        self.focus = "address"
        self.protocol = None
        self.metered = False
        self.phase = "edit"
        self.error = ""
        self.saved = None
        self.results = []
        self.index = self.skipped = self.count = 0
        self.sample = False

    def fields(self):
        first = ["host", "port", "user", "password"] if self.parts else ["address"]
        return first + ["name", "protocol", "metered"]

    def mode(self):
        if self.parts:
            return (self.protocol or "Choose").upper()
        modes = set()
        for row in self.values["address"].splitlines():
            row = row.strip()
            if row and not row.startswith("#"):
                scheme, sep, _ = row.partition("://")
                modes.add(scheme.lower() if sep else self.protocol)
        if not modes:
            return self.protocol.upper() if self.protocol else "Auto"
        if None in modes:
            return "Choose"
        if not modes.issubset(self.protocols):
            return "Unknown"
        return next(iter(modes)).upper() if len(modes) == 1 else "Mixed"

    def unencrypted(self):
        if self.parts:
            return self.protocol in ("http", "socks5")
        for row in self.values["address"].splitlines():
            if row.strip() and not row.strip().startswith("#"):
                scheme, sep, _ = row.strip().partition("://")
                if (scheme.lower() if sep else self.protocol) in ("http", "socks5"):
                    return True
        return False

    def options(self):
        v = self.values
        if self.parts:
            if not self.protocol:
                self.focus = "protocol"
                raise ValueError("Choose the protocol with ← →")
            text = policy.proxy_address(
                self.protocol, v["host"], v["port"], v["user"], v["password"]
            )
        else:
            text = v["address"]
        if self.mode() == "Choose":
            self.focus = "protocol"
            raise ValueError("Bare address · choose protocol with ← →")
        return dict(
            text=text, default_type=self.protocol, label=v["name"].strip(), metered=self.metered
        )

    def toggle(self):
        self.parts = not self.parts
        self.focus = "host" if self.parts else "address"

    def insert(self, value, paste=False):
        key = self.focus
        if key not in self.values:
            self.error = "Select an input field first"
            return
        if paste:
            self.values[key] = ""
        if value is None:
            self.error = "Paste up to 4 MiB at a time"
            return
        if paste:
            value = value.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
        if "\ufffd" in value or any(
            not c.isprintable() and not (key == "address" and c == "\n") for c in value
        ):
            self.error = "Unexpected control character in input"
            return
        proposed = value if paste else self.values[key] + value
        if key in ("host", "name") and any(
            c in proposed for c in "@:/?#" if key == "name" or c != ":"
        ):
            self.error = "Paste a complete URL in the address field"
            return
        if paste and key == "host" and ":" in proposed:
            import ipaddress

            try:
                ipaddress.IPv6Address(proposed.strip("[]"))
            except ValueError:
                self.error = "Use address mode for host:port lists"
                return
        if key == "port" and not re.fullmatch("[0-9]{0,5}", proposed):
            self.error = "Use a numeric port"
            return
        limit = {"port": 5, "name": 36, "host": 253, "address": 4 << 20}.get(key, 8192)
        if len(proposed) > limit:
            self.error = f"Limit of {limit} characters"
            return
        self.values[key] = proposed
        self.error = ""

    def edit(self, raw):
        k = raw.lower()
        key = self.focus
        self.error = ""
        if k == "fields" or (key == "address" and k == "tab" and not self.values[key]):
            self.toggle()
        elif k in ("up", "down", "tab", "backtab"):
            choices = self.fields()
            step = -1 if k in ("up", "backtab") else 1
            self.focus = choices[(choices.index(key) + step) % len(choices)]
        elif k == "residential" or (key == "metered" and k in (" ", "left", "right")):
            self.metered = not self.metered
        elif k in ("left", "right") or (key == "protocol" and k == " "):
            self.protocol = self.protocols[
                (self.protocols.index(self.protocol) + (-1 if k == "left" else 1))
                % len(self.protocols)
            ]
            if not self.parts and "://" in self.values["address"]:
                self.error = "URLs keep their own protocol"
        elif key in self.values and k in ("backspace", "clear"):
            self.values[key] = self.values[key][:-1] if k == "backspace" else ""
        elif len(raw) == 1:
            self.insert(raw)

    def review(self, app, k):
        if self.phase in ("saving", "cancelling"):
            return
        if k == "esc":
            app.job.cancel()
            self.phase = "cancelling"
        elif self.phase == "review":
            if k in ("up", "down", "home", "end", "pgup", "pgdown"):
                self.index = clamp(self.index + movement(k, 6), len(self.results))
                self.error = ""
            elif k in ("enter", "s"):
                if k == "enter" and not self.results[self.index]["ok"]:
                    self.error = "Highlight a working proxy first"
                    return
                self.phase = "saving"
                self.error = ""
                app.job.authorized = True
                app.job.sock.send(b"s" if k == "s" else str(self.index).encode())

    def packet(self, app, event):
        kind = event["kind"]
        if kind == "plan":
            self.count, self.skipped, self.sample = (
                event["count"],
                event["skipped"],
                event["sample"],
            )
        elif kind == "checked":
            self.results.append(event)
            self.index = len(self.results) - 1
        elif kind == "review":
            if app.job.cancelled:
                return
            self.phase = "review"
            self.index = next(i for i, row in enumerate(self.results) if row["ok"])
        elif kind == "saved":
            self.saved = event
        elif kind == "done":
            app.job.finish()
            app.job = None
            if not self.saved and self.phase == "cancelling":
                app.popup = app.form = None
                app.toast("Cancelled · nothing saved")
                return
            if not self.saved:
                self.phase = "edit"
                self.error = event["message"] or "No changes made"
                if self.results and len(self.results) == 1 and event["rc"] != 130:
                    reason = self.results[0].get("reason")
                    self.error = (
                        "Exit country is blocked"
                        if reason == "blocked exit"
                        else "Check failed · verify login, port and protocol"
                    )
                return
            saved = self.saved
            app.popup = app.form = None
            app.navigate(1)
            app.cursor = next(
                (i for i, row in enumerate(app.rows) if row["path"] == saved["path"]), 0
            )
            if saved["connect"]:
                app.start(
                    "hop",
                    dict(
                        best=0,
                        preview=False,
                        stable=False,
                        fast=False,
                        country=None,
                        picks={saved["path"]: saved["identity"]},
                    ),
                )
                app.inline_connect = True
            else:
                app.toast(f"Saved {saved['count']} · connection unchanged")


class App:
    fields = [f for f in FIELDS if f[1] not in ("direct", "icon")] if policy.SNAPPED else FIELDS
    modes = ("Fastest of N", "Stable first", "Quick hop")
    sorts = ("Score", "Speed", "Delay", "Name")
    windows = (1, 7, 30)

    def __init__(self, cli):
        self.cli = cli
        self.wd = cli["load_watchdog"]()
        self.wd.log = lambda *args: None
        self.page = self.cursor = self.section = self.window = 0
        self.theme = theme_preference()
        self.icon = dist.selected_icon()
        self.voice = personality3.Personality()
        self.quip = ""
        self.mood = None
        self.sort = self.sorts[0]
        self.marked = {}
        self.query = ""
        self.rows = []
        self.log = []
        self.usage = []
        self.flash = self.error = self.report = ""
        self.until = 0
        self.popup = self.job = self.form = None
        self.inline_connect = False
        self.running = True
        self.external = None
        self.geometry = shutil.get_terminal_size((80, 24))
        self.next_refresh = 0
        self.refresh()

    def toast(self, message):
        self.flash = message
        self.until = time.monotonic() + 4

    def refresh(self):
        opts = self.opts = policy.settings()
        wd = self.wd
        data = wd.load_json(wd.STATUS, {})
        selection = wd.load_json(wd.STATE_FILE, {})
        self.current = selection.get("config")
        self.selected = selection.get("at")
        self.age = ui.elapsed(self.selected)
        items = rec.inventory(wd)
        current = items.get(self.current, {})
        self.label = current.get("label", "Awaiting selection")
        self.target = opts["failover"]["standby_servers"]
        now = time.time()
        with rec.db() as c:
            info = rec.meta(c, "current", {})
            self.status = (
                info.get("state", "pending")
                if 0 <= now - rec.meta(c, "tick", 0) < 30
                else "observer offline"
            )
            if self.status in ("verified", "unverified") and (
                info.get("selected") != selection.get("at") or data.get("config") != self.current
            ):
                self.status = "pending"
            self.status = runtime.live_state(self.status, data.get("updated", 0))
            online = self.status in ("verified", "unverified")
            cc = (data.get("country") or "??") if online else "—"
            self.route = " / ".join(
                current.get(key, "—").upper() for key in ("transport", "security")
            )
            if online and (cc == "??" or not view.clean(self.label).startswith(cc + " ")):
                self.route += "  ·  Exit " + cc
            if current.get("metered"):
                self.route += "  ·  Metered"
            if policy.MANUAL_ONLY.exists():
                self.route = "Auto-switch paused  ·  " + self.route
            self.delay = (
                f"{data['latency']:.0f} ms" if online and data.get("latency") is not None else "—"
            )
            self.ranked = rec.ranking(c, wd, opts, items=items)
            self.pool = rec.standby(self.ranked, opts, current)
            # The dog only needs fresh changes. Full event lists belong to History.
            changes = c.execute(
                "SELECT at,kind,detail FROM events WHERE at>? AND kind IN ('refresh','switch','recovery')",
                (now - 45,),
            ).fetchall()
            checks = rec.recent(c)
            # One boundary sample lets the dog distinguish a full day from almost a day.
            boundary = c.execute(
                "SELECT at,state,recovery FROM samples WHERE at<? ORDER BY at DESC LIMIT 1",
                (now - rec.DAY,),
            ).fetchone()
            self.latency = [r["ms"] for r in checks[-256:]]
            self.check_times = [r["at"] for r in checks[-256:]]
            passed = sum(r["state"] in ("pass", "verified", "unverified") for r in checks)
            total = passed + sum(r["state"] in ("down", "blocked") for r in checks)
            self.passed = f"{100 * passed / total:.1f}%" if total else "—"
            rx, tx, _ = rec.traffic(c)
            self.total_day = ui.size(rx + tx)
            self.daily_totals = f"↓ {ui.size(rx)}   ↑ {ui.size(tx)}  ·  24h"
            self.traffic_samples(c, now, online)
            if self.page == 2:
                self.history(c)
        self.voice.observe(
            self.status,
            data.get("latency") if online else None,
            [boundary, *checks] if boundary else checks,
            changes,
            now,
            opts["monitoring"]["check_interval"],
            selection.get("at"),
        )
        self.filter_servers()
        self.cursor = clamp(self.cursor, self.size())
        self.next_refresh = time.monotonic() + (15 if self.page == 2 and self.section == 2 else 4)

    def traffic_samples(self, c, now, online):
        """Use the observer's measured rates. Leave gaps after suspend or missing data."""
        self.up = self.down = "—"
        self.downloads, self.uploads, self.rate_times = [], [], []
        if not online:
            return
        # The observer adds a reading about every five seconds. Widen the
        # history window only when the chart has space for more samples.
        width = view.page_width(self.theme, 0, self.geometry[0]) - 4
        limit = min(256, max(48, view.metric_width(width))) if self.theme == "Amber" else 48
        rows = c.execute(
            "SELECT at,rx/seconds,tx/seconds FROM traffic WHERE at>? AND seconds>0 "
            "ORDER BY at DESC LIMIT ?",
            (now - 5 * limit, limit),
        ).fetchall()
        if not rows or now - rows[0][0] >= 15:
            return
        self.down = ui.size(rows[0][1]) + "/s"
        self.up = ui.size(rows[0][2]) + "/s"
        previous = None
        for stamp, rx, tx in reversed(rows):
            if previous is not None and stamp - previous > 15:
                self.downloads.append(None)
                self.uploads.append(None)
                self.rate_times.append(None)
            self.downloads.append(rx)
            self.uploads.append(tx)
            self.rate_times.append(stamp)
            previous = stamp

    def filter_servers(self):
        old = (
            self.rows[self.cursor]["path"]
            if self.page == 1 and self.cursor < len(self.rows)
            else None
        )
        rows = self.ranked[:]
        if self.page == 1 and self.query:
            rows = [
                r
                for r in rows
                if self.query.casefold()
                in " ".join(
                    [r["label"], r["cc"] or "", r["transport"], r["security"], Path(r["path"]).stem]
                ).casefold()
            ]
        if self.sort == "Speed":
            rows.sort(key=lambda r: -(r["speed"] or 0))
        elif self.sort == "Delay":
            rows.sort(key=lambda r: r["ms"] if r["ms"] is not None else float("inf"))
        elif self.sort == "Name":
            rows.sort(key=lambda r: r["label"].casefold())
        self.rows = rows
        if old is not None:
            self.cursor = next((i for i, r in enumerate(rows) if r["path"] == old), 0)
        valid = {
            r["path"]: r["id"]
            for r in self.ranked
            if not r["blocked"] and r["path"] != self.current
        }
        if any(valid.get(k) != v for k, v in self.marked.items()):
            self.marked.clear()
            self.toast("Profiles changed · select the servers again")

    def history(self, c):
        days = self.windows[self.window]
        self.period = "24h" if days == 1 else f"{days}d"
        since = time.time() - days * rec.DAY
        if self.section == 2:
            rx, tx, _ = rec.traffic(c, days)
            self.total = f"↓ {ui.size(rx)}   ↑ {ui.size(tx)}"
            self.stats = ui.summary(c, days)[1:4]
            n = max(1, view.page_width(self.theme, 2, self.geometry[0]) - 4)
            oldest = c.execute("SELECT min(at) FROM traffic WHERE at>=?", (since,)).fetchone()[0]
            if oldest:
                since = max(since, min(oldest, time.time() - 60))
            self.observed = ui.elapsed(since)
            interval = (time.time() - since) / n
            self.series = [None] * n
            for i, value in c.execute(
                "SELECT cast((at-?)/? AS integer),sum(rx+tx) FROM traffic WHERE at>=? GROUP BY 1",
                (since, interval, since),
            ):
                if 0 <= i < n:
                    self.series[i] = value
            self.usage = c.execute(
                """SELECT coalesce(servers.label,'Unattributed'),sum(rx),sum(tx)
                FROM traffic LEFT JOIN servers ON servers.id=traffic.server WHERE at>=?
                GROUP BY traffic.server ORDER BY sum(rx+tx) DESC""",
                (since,),
            ).fetchall()
        else:
            old = self.log[self.cursor]["at"] if 0 < self.cursor < len(self.log) else None
            self.log = ui.logs(c, days, history=self.section == 0, limit=-1)[::-1]
            if self.query:
                query = self.query.casefold()
                self.log = [
                    r
                    for r in self.log
                    if query in ui.format_event(r).casefold()
                    or query in view.event_summary(r).casefold()
                ]
            if old:
                self.cursor = next((i for i, r in enumerate(self.log) if r["at"] == old), 0)

    def size(self):
        return [
            1,
            len(self.rows),
            len(self.usage if self.section == 2 else self.log),
            len(self.fields),
        ][self.page]

    def navigate(self, page, section=0):
        self.page, self.section = page, section
        self.cursor = 0
        self.query = ""
        self.rows = []
        self.flash = ""
        self.refresh()

    def value(self, group, key):
        if group == "interface":
            value = {"theme": self.theme, "personality": self.voice.mode, "icon": self.icon}[key]
            return f"‹ {value} ›"
        if group in ("subscription", "services", "providers"):
            return "Open  ›"
        value = self.opts[group][key]
        if type(value) is bool:
            return "On" if value else "Off"
        if type(value) is list:
            return ", ".join(value) or "None"
        suffix = (
            " s"
            if key in SECONDS
            else " days"
            if key == "retention_days"
            else "%"
            if key == "minimum_percent"
            else ""
        )
        return str(value).capitalize() + suffix

    def hints(self):
        brief = self.geometry[0] < 61
        return [
            "",
            "↑↓ Move  Space Mark  X Clear  ? Help"
            if brief
            else "↑↓ Browse   Space Mark   X Clear marks   H Hop   ? Help",
            "←→ View   ↑↓ Scroll   ? Help"
            if self.section == 2
            else "←→ View  ↑↓ Scroll  Enter Info  ? Help"
            if brief
            else "←→ View   ↑↓ Scroll   Enter Details   ? Help",
            "↑↓  T Theme  M Personality  I Icon"
            if brief
            else "↑↓ Browse   T Theme   M Personality   I Icon   ? Help",
        ][self.page]

    def keys(self):
        return [
            [("H", "Hop"), ("B", "Benchmark"), ("D", "Doctor"), ("Q", "Quit")],
            [
                ("Enter", "Race" if self.marked else "Connect"),
                ("A", "Add proxy" if self.geometry[0] >= 70 else "Add"),
                ("S", "Sort"),
                ("/", "Find"),
                ("B", "Test"),
                ("Q", "Quit"),
            ],
            [("W", "Window"), ("/", "Search"), ("L", "Events"), ("D", "Doctor"), ("Q", "Quit")],
            [
                ("←→", "Change")
                if self.page == 3 and self.fields[self.cursor][0] == "interface"
                else ("Enter", "Edit"),
                ("V", "Services"),
                ("D", "Doctor"),
                ("Q", "Quit"),
            ],
        ][self.page]

    def show(self, title, body, report="", *, quip="", mood=None):
        self.quip, self.mood = quip, mood
        self.popup = "text"
        self.title = title
        self.body = body
        self.report = report
        self.offset = 0
        self.error = ""

    def confirm(self, title, prompt, note, button, callback, risk=False):
        self.popup = "confirm"
        self.title, self.prompt, self.note = title, prompt, note
        self.button, self.accept, self.risk = button, callback, risk
        self.error = ""

    def editor(self, title, prompt, value, note, button, accept):
        self.popup = "editor"
        self.title, self.prompt, self.entry, self.note = title, prompt, value, note
        self.button, self.accept = button, accept
        self.error = ""
        self.replace = True

    def change_setting(self, step=1):
        group, key, label, desc = self.fields[self.cursor]
        if key == "theme":
            theme = THEMES[(THEMES.index(self.theme) + step) % len(THEMES)]
            policy.write(policy.STORE / "theme", theme + "\n")
            self.theme = theme
            return
        if key == "icon":
            icons = tuple(dist.ICONS)
            icon = icons[(icons.index(self.icon) + step) % len(icons)]
            with runtime.lock("command.lock", True):
                dist.menu_install(icon)
            self.icon = icon
            return
        if key == "personality":
            self.voice.cycle(step)
            self.voice.react("hello", "happy")
            return
        if group == "providers":
            self.external = [key] if key != "update" else ["update", "--menu"]
            return
        if group == "services":
            self.confirm(
                "SERVICES",
                label,
                desc,
                "Continue",
                lambda: setattr(self, "external", SERVICES[key]),
                key != "start",
            )
            return
        if group == "subscription":
            self.confirm(
                "SUBSCRIPTION", label, desc, "Run", lambda: self.start(key, {}), key != "dry"
            )
            return
        try:
            original = policy.settings(strict=True)
        except (ValueError, OSError):
            self.toast("Invalid settings · use watchdog settings --edit to repair")
            return
        old = original[group][key]

        def save(value):
            if type(old) is list:
                value = [x.strip().upper() for x in value.split(",") if x.strip()]
            elif type(old) is int:
                value = int(value)
            if policy.settings(strict=True) != original:
                raise ValueError("Settings changed outside the app. Reopen this field.")
            changed = {name: settings.copy() for name, settings in original.items()}
            changed[group][key] = value
            self.opts = policy.validate(changed)
            policy.write(policy.SETTINGS, policy.as_toml(self.opts))
            self.toast(label + " saved · " + self.value(group, key))

        if type(old) is bool or key == "strategy":
            value = not old if type(old) is bool else ("stable" if old == "fast" else "fast")
            self.confirm(
                "PREFERENCES", label + "  →  " + str(value), desc, "Save", lambda: save(value)
            )
        else:
            low, high = policy.LIMITS.get(key, (0, 0))
            countries = type(old) is list
            self.editor(
                "PREFERENCES",
                label,
                ", ".join(old) if countries else str(old),
                "Two-letter codes, comma separated. Blank clears."
                if countries
                else f"Range {low}–{high} · type a new value",
                "Save",
                save,
            )

    def search(self):
        def apply(value):
            self.query = value.strip()
            self.cursor = 0
            self.rows = []
            if self.page == 2:
                self.section = 1
            self.refresh()

        self.editor(
            "SEARCH",
            "Find a server" if self.page == 1 else "Search the event log",
            self.query,
            "Type a new filter. Leave blank to clear.",
            "Find",
            apply,
        )

    def open_hop(self, preview=False, picks=None):
        p = preferences()
        self.picks = dict(picks or {})
        self.preview = preview
        self.mode = 0 if self.picks else p["mode"]
        self.number = str(p["number"])
        self.country = "" if self.picks else p["country"]
        self.field = 1 if not self.mode else 0
        self.typed = ""
        self.cc_input = ""
        self.country_entry = False
        self.error = ""
        self.popup = "hop"
        self.quip = ""

    def eligible(self):
        if self.picks:
            return len(self.picks)
        return len(
            self.cli["race_order"](
                self.ranked,
                self.current,
                self.country or None,
                self.picks or None,
                benchmark=not self.mode,
            )
        )

    def hop_key(self, k):
        self.error = self.quip = ""
        if k == "enter" or (k == "t" and not self.country_entry):
            if len(self.country) == 1:
                raise ValueError("Use a two-letter code or * for Any")
            if self.country in self.opts["preferences"]["blocked_countries"]:
                self.voice.react(None, "rejected")
                self.quip = self.voice.line("blocked")
                raise ValueError("This country is blocked in Settings")
            if self.picks and any(
                r.get("metered") and r["path"] in self.picks for r in self.ranked
            ):
                raise ValueError("Unmark metered proxies to benchmark")
            n = len(self.picks) if self.picks else int(self.number or 0)
            avail = self.eligible()
            if not avail and not self.mode and any(r.get("metered") for r in self.ranked):
                raise ValueError("Metered proxies skip benchmarks")
            if not avail:
                raise ValueError("No matching profiles. Try * for any exit.")
            if not self.mode and not 1 <= n <= avail:
                raise ValueError(f"Choose between 1 and {avail} servers")
            if not self.picks:
                policy.write(
                    preference_file(),
                    json.dumps(
                        dict(number=int(self.number or 5), mode=self.mode, country=self.country)
                    ),
                )
            self.start(
                "hop",
                dict(
                    best=0 if self.mode else n,
                    preview=self.preview or k == "t",
                    stable=self.mode == 1,
                    fast=False,
                    country=self.country or None,
                    picks=self.picks or None,
                ),
            )
            return
        if self.picks:
            return
        if k in ("up", "down", "tab", "left", "right", "*", "backspace") or k.isdigit():
            self.country_entry = False
        if k in ("up", "down", "tab"):
            self.field = (self.field + (-1 if k == "up" else 1)) % 3
            self.typed = self.cc_input = ""
        elif k in ("left", "right"):
            step = 1 if k == "right" else -1
            if self.field == 0:
                self.mode = (self.mode + step) % len(self.modes)
            if self.field == 1:
                self.mode = 0
                self.number = str(
                    min(max(1, self.eligible()), max(1, int(self.number or 0) + step))
                )
            if self.field == 2:
                codes = [""] + sorted(
                    (
                        {r["cc"] for r in self.ranked if r["cc"]}
                        | set(self.opts["preferences"]["preferred_countries"])
                    )
                    - set(self.opts["preferences"]["blocked_countries"])
                )
                i = codes.index(self.country) if self.country in codes else 0
                self.country = codes[(i + step) % len(codes)]
            self.typed = self.cc_input = ""
        elif k == "*" or (k == "backspace" and self.field == 2):
            self.country = self.cc_input = ""
        elif k == "backspace" or (len(k) == 1 and k in "0123456789"):
            self.mode = 0
            self.field = 1
            self.typed = self.number[:-1] if k == "backspace" else (self.typed + k)[:3]
            self.number = self.typed
        elif k == "c" and self.field != 2:
            self.field = 2
            self.cc_input = ""
            self.country_entry = True
        elif self.field == 2 and re.fullmatch("[a-z]", k):
            self.cc_input = (self.cc_input + k.upper()) if len(self.cc_input) < 2 else k.upper()
            self.country = self.cc_input
            self.country_entry = len(self.cc_input) == 1

    def start(self, action, options):
        self.inline_connect = False
        self.quip = ""
        self.mood = "testing"
        self.voice.comment = ""
        self.voice.expression_until = 0
        self.labels = []
        self.testing = -1
        self.results = {}
        self.focus = 0
        self.winner = None
        self.message = ""
        self.rc = None
        self.seconds = 0
        self.output = ""
        self.action, self.task = action, options
        self.task_title = {
            "hop": "BENCHMARK" if options.get("best") else "HOP",
            "sniff": "SCAN",
            "doctor": "DIAGNOSTICS",
            "ping": "PING",
        }.get(action, "SUBSCRIPTION")
        if options.get("preview"):
            self.task_title += "   /   TEST ONLY"
        self.job = jobs3.Job(self.cli, action, options)
        self.popup = "job"

    def cancellable(self):
        return self.job and not self.job.authorized and self.action not in ("refresh", "rollback")

    def packet(self, event):
        if self.popup == "proxy":
            return self.form.packet(self, event)
        kind = event["kind"]
        if kind == "queue":
            self.labels = event["labels"]
        elif kind == "start":
            self.testing = self.focus = event["index"]
        elif kind == "result":
            result = event["result"]
            self.results[event["index"]] = result
            if not personality3.qualified(result, self.task):
                self.voice.react(None, "rejected", duration=1.3)
        elif kind == "winner":
            self.focus = self.winner = event["index"]
        elif kind == "report":
            self.output = event["text"]
        elif kind == "output":
            self.output = event["text"]
        elif kind == "connected":
            self.message = "Connected  ·  " + (event["country"] or "Exit unverified")
        elif kind == "done":
            self.job.finish()
            self.job = None
            self.rc = event["rc"]
            if self.rc:
                self.message = event["message"] or "No passing profiles"
            elif self.action == "doctor":
                lines = self.output.splitlines()
                checks = [s.lstrip() for s in lines if s.lstrip().startswith(("✓", "!"))]
                healthy = checks and all(s.startswith("✓") for s in checks)
                topic = ("doctor" if healthy else "warning") if checks else None
                self.show(
                    "DIAGNOSTICS   /   7 DAYS",
                    lines,
                    self.output,
                    quip=self.voice.line(topic),
                    mood="happy" if healthy else "rejected",
                )
            elif self.action == "sniff":
                n = sum(bool(r.get("ok")) for r in self.results.values())
                self.message = f"{n} passed  ·  {len(self.labels) - n} failed"
            elif self.task.get("preview"):
                self.message = "Preview complete  ·  no switch requested"
            elif event["message"]:
                self.message = event["message"]
            if self.action == "hop" and self.rc == 0 and not self.task["preview"]:
                self.marked.clear()
            if self.popup == "job":
                self.mood = "normal" if self.rc == 130 else "rejected" if self.rc else "happy"
                self.quip = self.voice.finish(
                    self.action, self.task, self.results, self.winner, self.rc, self.message
                )
            if self.action in ("refresh", "rollback", "dry") and self.output:
                quip = (
                    self.voice.line("refresh") if self.action == "refresh" and not self.rc else ""
                )
                self.show("SUBSCRIPTION", self.output.splitlines(), quip=quip, mood=self.mood)
            self.next_refresh = 0

    def pick(self, row):
        if row["path"] == self.current:
            self.voice.react("current", "happy")
            self.toast("Already selected · P checks your current connection")
            return False
        if row["blocked"]:
            self.voice.react("blocked", "rejected")
            self.toast("This exit is blocked in Settings")
            return False
        return True

    def server_key(self, k):
        if k == "a":
            self.popup = "proxy"
            self.form = ProxyForm()
            self.title = "ADD PROXY"
        elif k == "s":
            self.sort = self.sorts[(self.sorts.index(self.sort) + 1) % len(self.sorts)]
            self.filter_servers()
            self.cursor = 0
        elif k == "x":
            self.marked.clear()
        elif k == "enter" and self.marked:
            self.open_hop(picks=self.marked)
        elif self.rows:
            row = self.rows[self.cursor]
            path = row["path"]
            if k == " " and self.pick(row):
                if path in self.marked:
                    self.marked.pop(path)
                else:
                    self.marked[path] = row["id"]
            elif k == "enter" and self.pick(row):
                self.confirm(
                    "CONNECT",
                    row["label"],
                    "Check this route, then connect if it passes.",
                    "Connect",
                    lambda: self.start(
                        "hop",
                        dict(
                            best=0,
                            preview=False,
                            stable=False,
                            fast=False,
                            country=None,
                            picks={path: row["id"]},
                        ),
                    ),
                )

    def modal_key(self, k, raw):
        if self.popup == "proxy":
            form = self.form
            if form.phase != "edit":
                form.review(self, k)
            elif k == "esc":
                self.popup = self.form = None
            elif k == "enter":
                try:
                    options = form.options()
                    self.action = "add"
                    self.job = jobs3.Job(self.cli, "add", options)
                    form.phase = "checking"
                    form.error = ""
                    form.count = form.skipped = form.index = 0
                    form.results = []
                except ValueError as exc:
                    form.error = str(exc)
                except OSError:
                    form.error = "Could not start check"
            else:
                form.edit(raw)
            return
        if self.popup == "job":
            if self.job:
                if k in ("esc", "q") and self.cancellable():
                    self.job.cancel()
                return
            if k in ("up", "down"):
                self.focus = clamp(self.focus + (1 if k == "down" else -1), len(self.labels))
            if k in ("esc", "q", "enter"):
                self.popup = None
            return
        if k == "esc":
            self.popup = None
            return
        if self.popup == "hop":
            self.hop_key(k)
        elif self.popup == "confirm":
            if k in ("enter", "y"):
                self.popup = None
                self.accept()
            elif k in ("n", "q"):
                self.popup = None
        elif self.popup == "editor":
            self.error = ""
            if k == "enter":
                self.accept(self.entry)
                self.popup = None
            elif k == "backspace":
                self.entry = self.entry[:-1]
                self.replace = False
            elif k == "clear":
                self.entry = ""
                self.replace = False
            elif len(raw) == 1 and raw.isprintable():
                self.entry = (("" if self.replace else self.entry) + raw)[:128]
                self.replace = False
        elif self.popup == "text":
            if k in ("q", "enter"):
                self.popup = None
            if k == "c" and self.report:
                self.error = jobs3.copy_report(self.report)
            room = max(1, self.geometry[1] - 5)
            if k in ("up", "down", "pgup", "pgdown", "home", "end"):
                lines = view.text_lines(self.body, self.geometry[0])
                last = max(0, len(lines) - room)
                self.offset = clamp(min(self.offset, last) + movement(k, room), last + 1)

    def key(self, raw):
        if isinstance(raw, tuple):
            if self.popup == "proxy" and self.form.phase == "edit":
                self.form.insert(raw[1], paste=True)
            return
        k = raw.lower()
        try:
            if self.popup:
                self.modal_key(k, raw)
                return
            self.flash = ""
            if k == "q":
                self.running = False
            elif k in ("1", "2", "3", "4"):
                self.navigate(int(k) - 1)
            elif k in ("tab", "backtab"):
                self.navigate((self.page + (1 if k == "tab" else -1)) % 4)
            elif k == "?":
                age = "No selection" if self.age == "never" else f"Selected {self.age} ago"
                self.show(
                    "KEYBOARD", [f"{age}   ·   {self.passed} checks passed over 24h", "", *HELP]
                )
            elif k == "v":
                self.navigate(3)
                self.cursor = next(i for i, f in enumerate(self.fields) if f[0] == "services")
            elif k == "r":
                self.navigate(1)
            elif k == "l":
                self.navigate(2, 1)
            elif k == "d":
                self.start("doctor", {})
            elif k == "p":
                self.start("ping", {})
            elif k in ("h", "b"):
                self.open_hop(k == "b", self.marked if self.page == 1 and k == "b" else None)
            elif k == "s" and self.page == 0:
                self.confirm(
                    "SCAN",
                    f"Check {sum(not r.get('metered') for r in self.ranked)} unmetered profiles?",
                    "Checks connectivity without speed downloads or switching.",
                    "Scan",
                    lambda: self.start("sniff", {}),
                )
            elif k == "/" and self.page in (1, 2):
                self.search()
            elif k == "esc":
                if self.query:
                    self.query = ""
                    self.cursor = 0
                    self.refresh()
                elif self.page == 1 and self.marked:
                    self.marked.clear()
                elif self.page == 0:
                    self.running = False
                else:
                    self.navigate(0)
            elif k in ("up", "down", "pgup", "pgdown", "home", "end"):
                self.cursor = clamp(
                    self.cursor + movement(k, max(1, self.geometry[1] - 10)), self.size()
                )
            elif self.page == 1:
                self.server_key(k)
            elif self.page == 2:
                if k in ("left", "right"):
                    self.navigate(2, (self.section + (1 if k == "right" else -1)) % 3)
                elif k == "w":
                    self.window = (self.window + 1) % len(self.windows)
                    self.cursor = 0
                    self.refresh()
                elif k == "enter" and self.section < 2 and self.log:
                    row = self.log[self.cursor]
                    self.show(
                        "EVENT",
                        [
                            ui.format_event(row)[:15],
                            row["kind"].upper(),
                            row["label"] or "",
                            row["detail"],
                        ],
                    )
            elif self.page == 3:
                if k in ("t", "m") or (k == "i" and not policy.SNAPPED):
                    key = {"t": "theme", "m": "personality", "i": "icon"}[k]
                    self.cursor = next(i for i, f in enumerate(self.fields) if f[1] == key)
                elif k in ("left", "right") and self.fields[self.cursor][0] == "interface":
                    self.change_setting(1 if k == "right" else -1)
                elif k in ("enter", " "):
                    self.change_setting()
        except (OSError, ValueError, sqlite3.Error, SystemExit) as exc:
            if self.popup:
                self.error = str(exc)
            else:
                self.toast(str(exc))


def movement(k, amount):
    return {
        "up": -1,
        "down": 1,
        "pgup": -amount,
        "pgdown": amount,
        "home": -(10**9),
        "end": 10**9,
    }.get(k, 0)


SPECIAL = {
    "\r": "enter",
    "\n": "enter",
    "\t": "tab",
    "\x7f": "backspace",
    "\x08": "backspace",
    "\x15": "clear",
    "\x06": "fields",
    "\x12": "residential",
}
ARROWS = {
    "A": "up",
    "B": "down",
    "C": "right",
    "D": "left",
    "H": "home",
    "F": "end",
    "Z": "backtab",
    "5~": "pgup",
    "6~": "pgdown",
    "1~": "home",
    "4~": "end",
}


class Keyboard:
    """Decode split UTF-8/CSI input and discard bracketed paste outside editors."""

    def __init__(self):
        self.decode = codecs.getincrementaldecoder("utf-8")("replace")
        self.buf = ""
        self.at = 0
        self.paste = False

    def read(self, data, capture=lambda: False):
        if data:
            self.at = time.monotonic()
            self.buf += self.decode.decode(data)
        while self.buf:
            if self.paste:
                marker = "\x1b[201~"
                index = self.buf.find(marker)
                # Retain any partial end marker across reads, even if delayed.
                take = index if index >= 0 else max(0, len(self.buf) - len(marker) + 1)
                if self.chunks is not None and take:
                    self.total += take
                    if self.total <= 4 << 20:
                        self.chunks.append(self.buf[:take])
                    else:
                        self.chunks = None
                self.buf = self.buf[take:]
                if index < 0:
                    return
                self.buf = self.buf[len(marker) :]
                self.paste = False
                chunks, self.chunks = self.chunks, None
                if self.capture and capture():
                    yield ("paste", None if chunks is None else "".join(chunks))
                continue
            if self.buf[0] == "\x1b":
                match = re.match(r"\x1b(?:\[|O)([0-9;]*[a-zA-Z~])", self.buf)
                if match:
                    code = match[1]
                    self.buf = self.buf[match.end() :]
                    if code == "200~":
                        self.paste = True
                        self.capture = capture()
                        self.chunks = [] if self.capture else None
                        self.total = 0
                    if code in ARROWS:
                        yield ARROWS[code]
                    continue
                if (
                    re.fullmatch(r"\x1b([\[O][0-9;]*)?", self.buf)
                    and time.monotonic() - self.at < 0.055
                ):
                    return
                self.buf = self.buf[1:]
                yield "esc"
            else:
                ch = self.buf[0]
                self.buf = self.buf[1:]
                if ch.isprintable() or ch in SPECIAL:
                    yield SPECIAL.get(ch, ch)


class Terminal:
    def __init__(self):
        self.fd = sys.stdin.fileno()
        self.original = termios.tcgetattr(self.fd)
        self.color = "NO_COLOR" not in os.environ
        self.old = []
        self.geometry = None
        self.paused = False

    def resume(self):
        tty.setcbreak(self.fd, termios.TCSAFLUSH)
        # Keep job-control suspension from leaving a hidden cursor in the shell.
        attrs = termios.tcgetattr(self.fd)
        attrs[6][termios.VSUSP] = b"\0"
        termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
        self.old = []
        self.geometry = None
        self.paused = False
        sys.stdout.write("\033[?1049h\033[?25l\033[?2004h\033[?7l")
        sys.stdout.flush()

    def pause(self):
        termios.tcsetattr(self.fd, termios.TCSAFLUSH, self.original)
        if not self.paused:
            sys.stdout.write("\033[0m\033[?7h\033[?2004l\033[?25h\033[?1049l")
            sys.stdout.flush()
        self.paused = True

    def draw(self, a):
        w, h = shutil.get_terminal_size((80, 24))
        # Bound allocations even if the terminal reports a bogus window size.
        geometry = (min(w, 512), min(h, 160)) if a.theme == "Amber" else (min(w, 240), min(h, 100))
        changed = geometry != self.geometry
        if changed:
            if a.page == 2 or (a.page == 0 and geometry[0] != a.geometry[0]):
                a.next_refresh = 0
            self.geometry = a.geometry = geometry
            self.old = []
        lines = view.render(a, *geometry, plain=not self.color).lines(self.color)
        delta = view.draw_lines(lines, self.old)
        if changed:
            delta = "\033[2J" + delta
        if delta:
            sys.stdout.write(delta)
            sys.stdout.flush()
            self.old = lines

    def service(self, a):
        args, a.external = a.external, None
        self.pause()
        try:
            # Return to a normal terminal for setup, secrets and service controls.
            subprocess.run(
                [sys.executable, "-IB", str(Path(__file__).resolve().with_name("watchdog")), *args],
                check=False,
            )
            input("\nEnter to return to Watchdog ")
        finally:
            self.resume()


def run(cli):
    try:
        a = App(cli)
    except (OSError, sqlite3.Error):
        print("Dashboard storage unavailable · showing current status", file=sys.stderr)
        return cli["cmd_status"](None)
    term = Terminal()
    keyboard = Keyboard()
    deadline = 0
    dirty = True
    try:
        term.resume()
        while a.running:
            now = time.monotonic()
            if now >= a.next_refresh and not a.popup:
                a.refresh()
                dirty = True
            if a.job:
                a.seconds = now - a.job.started
            if dirty or now >= deadline:
                term.draw(a)
                deadline = now + (0.12 if a.job else 1)
                dirty = False
            fds = [term.fd] + ([a.job.sock] if a.job else [])
            wait = max(0, deadline - time.monotonic())
            ready = select.select(fds, [], [], min(wait, 0.06) if keyboard.buf else wait)[0]
            data = os.read(term.fd, 1024) if term.fd in ready else b""
            if term.fd in ready and not data:
                break
            for key in keyboard.read(data, lambda: a.popup == "proxy" and a.form.phase == "edit"):
                if min(a.geometry) < 16 or a.geometry[0] < 42:
                    if key == "q" and not a.job:
                        a.running = False
                    elif key == "esc" and a.cancellable():
                        a.job.cancel()
                    continue
                a.key(key)
                dirty = True
                if a.external:
                    term.service(a)
                    a.next_refresh = 0
                    break
            if a.job and a.job.sock in ready:
                event = a.job.recv()
                if event["kind"] == "authorize":
                    if a.job.cancelled:
                        continue
                    if a.inline_connect:
                        a.job.authorized = True
                        a.job.sock.send(b"y")
                        dirty = True
                        continue
                    winner = a.labels[a.winner]
                    term.pause()
                    try:
                        print("\n  WATCHDOG   /   Connecting to", view.clean(winner), flush=True)
                        a.job.authorized = True
                        a.job.sock.send(b"y")
                        # Finish the commit or rollback before accepting more commands.
                        while a.job:
                            a.packet(a.job.recv())
                        print("  " + view.clean(a.message), flush=True)
                    finally:
                        term.resume()
                else:
                    a.packet(event)
                dirty = True
        return 0
    finally:
        try:
            if a.job:
                if a.cancellable():
                    a.job.cancel()
                a.job.finish()
        finally:
            term.pause()
