# SPDX-License-Identifier: MPL-2.0
"""Optional GTK 4 frontend. No GUI dependencies in the terminal or monitor."""

import copy
import json
import math
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango

import console2
import distribution as dist
import gui_art as art
import gui_model as model
import personality3
import policy2 as policy
import screen3

HERE = Path(__file__).resolve().parent
CENTER = Gtk.Align.CENTER
START = Gtk.Align.START


def style(widget, classes):
    for cls in classes.split():
        widget.add_css_class(cls)
    return widget


def box(*children, v=False, space=10, css="", **kw):
    container = style(
        Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL if v else Gtk.Orientation.HORIZONTAL,
            spacing=space,
            **kw,
        ),
        css,
    )
    for child in children:
        container.append(child)
    return container


def gap():
    return Gtk.Box(hexpand=True)


def label(text="", css="", expand=False, wrap=False):
    item = Gtk.Label(label=text, xalign=0, hexpand=expand, wrap=wrap, selectable=False)
    if expand and not wrap:
        item.set_ellipsize(Pango.EllipsizeMode.END)
    if wrap:
        item.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    return style(item, css)


def icon(name):
    return Gtk.Image.new_from_icon_name(name + "-symbolic")


def button(caption, fn, css="", symbol=None):
    item = style(Gtk.Button(valign=CENTER), css)
    if symbol:
        item.set_child(box(icon(symbol), label(caption), space=8, halign=CENTER))
    else:
        item.set_label(caption)
    item.connect("clicked", lambda *_: fn())
    return item


def scroll(child):
    view = Gtk.ScrolledWindow(vexpand=True, hexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
    view.set_child(child)
    return view


def clear(parent):
    while child := parent.get_first_child():
        parent.remove(child)


def combo(items, index=0):
    field = Gtk.DropDown.new_from_strings(items)
    field.set_selected(index)
    return field


def spin(lo, hi, n):
    field = Gtk.SpinButton.new_with_range(lo, hi, 1)
    field.set_value(n)
    field.set_numeric(True)
    return field


def pair(title, control, note=""):
    left = label(title, "strong", True)
    if note:
        left = box(left, label(note, "hint small", True, True), v=True, space=3)
    control.set_valign(CENTER)
    return box(left, control, space=20, css="cell")


def display_name(row):
    name = row["name"]
    return name.removeprefix((row.get("cc") or "--") + " ")


def rate(n):
    return console2.size(n) + "/s"


class Chart(Gtk.Box):
    def __init__(self, traffic=False):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        style(self, "panel chart")
        self.reading = label("", "download status" if traffic else "amber title")
        self.upload = label("", "upload status")
        heading = box(
            label("Traffic" if traffic else "Latency", "title"), gap(), self.reading, space=12
        )
        if traffic:
            heading.append(self.upload)
        self.append(heading)
        self.plot = art.Plot(["#b59aff", "#f38ee7"] if traffic else [art.AMBER])
        self.blank = label("Waiting for readings", "hint")
        self.blank.set_halign(CENTER)
        self.blank.set_valign(CENTER)
        stack = Gtk.Overlay(vexpand=True)
        stack.set_child(self.plot)
        stack.add_overlay(self.blank)
        self.append(stack)
        ticks = box(space=0)
        self.times = []
        for i in range(5):
            if i:
                ticks.append(gap())
            self.times.append(label("", "hint small"))
            ticks.append(self.times[-1])
        self.append(ticks)

    def update(self, rows, gap_seconds):
        self.plot.update(rows, gap_seconds)
        self.blank.set_visible(not rows)
        for i, tick in enumerate(self.times):
            text = ""
            if rows and (len(rows) > 1 or i == 0):
                stamp = rows[0][0] + (rows[-1][0] - rows[0][0]) * i / 4
                fmt = "%H:%M:%S" if rows[-1][0] - rows[0][0] < 240 else "%H:%M"
                if fmt == "%H:%M" or i % 2 == 0:
                    text = time.strftime(fmt, time.localtime(stamp))
            tick.set_label(text)


class Sheet:
    def __init__(self, parent, title, width=460):
        self.window = style(
            Gtk.Window(
                title=title,
                transient_for=parent,
                modal=True,
                default_width=width,
                destroy_with_parent=True,
                resizable=True,
            ),
            "dog",
        )
        self.heading = label(title, "title", True)
        self.body = box(v=True, space=13, css="dialog")
        self.window.set_titlebar(Gtk.WindowHandle(child=box(self.heading, css="bar padded")))
        self.window.set_child(self.body)
        self.footer = box(halign=Gtk.Align.END)
        self.note = label("", "pink", True, True)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.key)
        self.window.add_controller(keys)

    def key(self, controller, key, code, mods):
        if key == Gdk.KEY_Escape:
            self.window.close()
            return True
        return False

    def show(self, *items):
        for item in items:
            self.body.append(item)
        self.body.append(self.note)
        self.body.append(self.footer)
        self.window.present()

    def actions(self, *buttons):
        clear(self.footer)
        for b in buttons:
            self.footer.append(b)

    def close(self):
        self.window.destroy()


class Window:
    def __init__(self, app, cli, demo):
        self.cli = cli
        self.demo = model.Demo() if demo else None
        self.window = style(
            Gtk.ApplicationWindow(
                application=app, title="Watchdog", default_width=1140, default_height=775
            ),
            "dog",
        )
        self.window.set_size_request(855, 565)
        self.icon = dist.DEFAULT_ICON if demo else dist.selected_icon()
        self.window.set_icon_name(dist.icon_id(self.icon))
        self.window.connect("close-request", self.closing)
        self.busy = None
        self.loading = False
        self.closed = False
        self.quitting = False
        self.days = 1
        self.all_events = False
        self.page = 0
        self.data = None
        self.recovered_until = self.toast_until = 0
        self.history_key = None
        self.settings_key = None
        self.header()
        self.stack = Gtk.Stack(vexpand=True, hexpand=True)
        self.message = label("Loading Watchdog…", "hint", True)
        self.address = f"127.0.0.1:{10808 if demo else policy.SOCKS}"
        copy_address = button(self.address, lambda: self.copy(self.address), "flat", "edit-copy")
        copy_address.set_tooltip_text("Copy local SOCKS5 address")
        self.footer = box(self.message, copy_address, css="footer")
        self.window.set_child(box(self.stack, self.footer, v=True, space=0))
        self.overview()
        self.servers()
        self.history()
        self.settings()
        self.navigate(0)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.key)
        self.window.add_controller(keys)
        self.window.present()
        self.timer = GLib.timeout_add_seconds(3, self.poll)

    def header(self):
        brand = box(label("Watchdog", "title"), space=8)
        if self.demo:
            badge = button("DEMO", self.simulate, "demo")
            badge.set_tooltip_text("Simulate a proxy outage")
            badge.set_valign(CENTER)
            brand.append(badge)
        nav = box(css="nav", space=5)
        self.tabs = []
        for i, (name, symbol) in enumerate(
            zip(
                ("Overview", "Servers", "History", "Settings"),
                ("user-home", "network-server", "document-open-recent", "preferences-system"),
                strict=True,
            )
        ):
            item = button(name, lambda i=i: self.navigate(i), symbol=symbol)
            self.tabs.append(item)
            nav.append(item)
        bar = Gtk.CenterBox()
        style(bar, "bar")
        bar.set_start_widget(brand)
        bar.set_center_widget(nav)
        controls = Gtk.WindowControls(side=Gtk.PackType.END)
        controls.set_decoration_layout(":minimize,maximize,close")
        bar.set_end_widget(controls)
        self.window.set_titlebar(Gtk.WindowHandle(child=bar))

    def simulate(self):
        if not self.demo:
            return
        if self.demo.status == "stopped":
            self.toast("Reconnect before simulating an outage.")
            return
        if self.demo.status == "down":
            self.demo.select(self.demo.current)
            self.navigate(0)
            return

        def fail():
            self.demo.fail()
            self.navigate(0)
            GLib.timeout_add(4500, self.refresh_once)

        self.confirm(
            "Simulate an outage?",
            "Watch the active proxy fail. With Auto-switch on, a backup takes over in a few seconds. Click DEMO again to restore the route.",
            "Simulate",
            fail,
        )

    def closing(self, *_):
        if self.busy:
            self.busy.window.present()
            return True
        self.closed = True
        GLib.source_remove(self.timer)
        return False

    def key(self, controller, key, keycode, state):
        if state & Gdk.ModifierType.CONTROL_MASK:
            if key in (Gdk.KEY_1, Gdk.KEY_2, Gdk.KEY_3, Gdk.KEY_4):
                self.navigate(key - Gdk.KEY_1)
                return True
            if key == Gdk.KEY_q:
                self.window.close()
                return True
            if key == Gdk.KEY_f:
                self.navigate(1)
                self.search.grab_focus()
                return True
        return False

    def navigate(self, i):
        self.page = i
        self.stack.set_visible_child_name(str(i))
        for j, t in enumerate(self.tabs):
            (t.add_css_class if j == i else t.remove_css_class)("active")
        if self.data:
            self.draw()
        self.poll()

    def toast(self, message):
        self.message.set_text(message)
        self.message.set_tooltip_text(message)
        self.toast_until = time.monotonic() + 5

    def copy(self, text):
        self.window.get_clipboard().set(text)
        self.toast("Copied to clipboard")

    def poll(self):
        if self.closed:
            return False
        if self.loading:
            self.again = True
            return True
        if self.demo:
            self.received(self.demo.read(), None)
        else:
            self.loading = True
            self.again = False
            query = (self.days if self.page == 2 else 0, self.all_events)

            def fetch():
                try:
                    data = model.snapshot(self.cli, *query)
                except Exception:
                    data = None
                GLib.idle_add(self.received, data, query)

            threading.Thread(target=fetch, daemon=True).start()
        return True

    def received(self, data, query):
        self.loading = False
        if self.closed:
            return
        if query and query != (self.days if self.page == 2 else 0, self.all_events):
            self.poll()
            return
        if query and self.again:
            GLib.idle_add(self.refresh_once)
        if data is None:
            self.toast("Cannot read Watchdog data. Check settings and run watchdog doctor.")
            self.stack.set_sensitive(False)
            self.state.set_label("●  Status unavailable")
            self.scene.update(None, None)
            return
        self.stack.set_sensitive(True)
        if (
            self.data
            and self.data["status"] in (*personality3.LOST, "blocked")
            and data["status"] in model.ONLINE
        ):
            self.recovered_until = time.monotonic() + 14
        self.data = data
        self.draw()

    def draw(self):
        d = self.data
        status = d["status"]
        face = model.mood(d, self.recovered_until > time.monotonic())
        if self.toast_until <= time.monotonic():
            lines = {
                "normal": "All good, fren.",
                "sleep": "Standing by, fren.",
                "panic": "Connection trouble. Checking the route.",
                "cool": "Back online. Much recovery.",
                "worried": "Much lag. Maybe try a hop?",
                "hidden": "Watchdog  ·  " + status,
            }
            if d["mode"] == "Unhinged":
                lines.update(
                    normal="Wake the fuck up. We have packets.",
                    panic="Houston, we’re fucked.",
                    cool="I lived, bitch.",
                    worried="Are the packets walking?",
                )
            msg = lines[face]
            if status == "unverified":
                msg = "Traffic passed. Exit country unknown."
            if not d["auto"]:
                msg = "Automatic replacement paused  ·  " + msg
            self.message.set_label(msg)
            self.message.set_tooltip_text(msg)
        if self.page == 0:
            self.draw_overview(d, face)
        elif self.page == 1:
            self.draw_servers()
        elif self.page == 2:
            self.draw_history()
        elif self.page == 3:
            self.draw_settings()

    def overview(self):
        self.scene = art.Portals()
        hero = box(css="panel portals", space=0)
        hero.set_overflow(Gtk.Overflow.HIDDEN)
        self.state = label("", "status")
        self.place = button("", lambda: self.navigate(1), "city")
        self.place_text = label("")
        self.place_text.set_ellipsize(Pango.EllipsizeMode.END)
        self.place_text.set_max_width_chars(16)
        self.place.set_child(box(self.place_text, icon("go-down")))
        self.place.set_halign(START)
        self.route = label("", "hint subtitle")
        self.route.set_max_width_chars(33)
        self.route.set_ellipsize(Pango.EllipsizeMode.END)
        self.buttons = box()
        self.hero_key = None
        details = box(
            self.state,
            self.place,
            self.route,
            self.buttons,
            v=True,
            space=5,
            halign=START,
            valign=CENTER,
        )
        details.set_margin_start(30)
        self.buttons.set_margin_top(11)
        details.set_size_request(292, -1)
        hero.append(details)
        hero.append(self.scene)
        hero.set_size_request(-1, 195)
        self.latency = Chart()
        self.traffic = Chart(True)
        charts = box(self.latency, self.traffic, homogeneous=True, space=14, vexpand=True)
        self.ready = label("", "mint status")
        self.auto = Gtk.Switch(valign=CENTER)
        self.auto.set_tooltip_text(
            "Automatically switch when the active proxy fails. Country blocks still apply."
        )
        self.auto.connect("state-set", self.toggle_auto)
        self.auto.update_property([Gtk.AccessibleProperty.LABEL], ["Auto-switch"])
        self.bench = button("Benchmark", lambda: self.hop(True), symbol="power-profile-performance")
        self.pool = box(v=True, space=0)
        head = box(
            label("Standby", "title"),
            self.ready,
            gap(),
            label("Auto-switch", "hint"),
            self.auto,
            self.bench,
            space=14,
        )
        head.set_margin_bottom(9)
        self.standby = box(head, self.pool, v=True, space=0, css="panel padded")
        content = box(hero, charts, self.standby, space=14, v=True, css="page", vexpand=True)
        self.stack.add_named(scroll(content), "0")
        self.stack.set_sensitive(False)

    def toggle_auto(self, widget, enabled):
        if not self.data or enabled == self.data["auto"]:
            return False
        if self.demo:
            self.demo.auto = enabled
            GLib.idle_add(self.refresh_once)
        else:
            self.job("auto", dict(enabled=enabled), "Auto-switch")
        return True

    def refresh_once(self):
        self.poll()
        return False

    def draw_overview(self, d, face):
        online = d["status"] in model.ONLINE
        stopped = d["status"] == "stopped"
        active = next((r for r in d["rows"] if r["path"] == d["current"]), None)
        cc = d["cc"]
        rates = model.current_rates(d, time.time())
        testing = self.busy is not None and self.busy.action == "hop"
        self.scene.update(model.portal_state(d, rates, testing), d["selected"])
        title = {
            "verified": "Connected",
            "stopped": "Disconnected",
            "unverified": "Connected · Exit unverified",
            "pending": "Checking connection",
            "down": "Connection lost",
            "offline": "Network offline",
            "blocked": "Blocked exit",
        }.get(d["status"], d["status"].capitalize())
        self.state.set_label("●  " + title)
        self.state.set_css_classes(
            [
                "status",
                "mint" if d["status"] == "verified" else "pink" if face == "panic" else "amber",
            ]
        )
        if active:
            city, _, detail = display_name(active).partition(" · ")
            flag = cc if online else active["cc"]
            self.place_text.set_label(art.flag(flag) + "  " + city)
            self.place.set_tooltip_text(active["name"] + "  ·  Choose another server")
            self.route.set_label(
                "   ·   ".join(
                    filter(
                        None,
                        [
                            active["protocol"],
                            detail,
                            "Metered" if active["metered"] else "",
                            screen3.session_age(d["selected"]) if online else "",
                        ],
                    )
                )
            )
        else:
            self.place_text.set_label("Choose a server" if d["rows"] else "Welcome, fren")
            self.route.set_label(
                "Check a route to connect" if d["rows"] else "Add a proxy or subscription to begin"
            )
        key = (bool(d["rows"]), bool(d["current"]), stopped)
        if key != self.hero_key:
            self.hero_key = key
            clear(self.buttons)
            if not d["rows"] or not d["current"]:
                if d["rows"]:
                    self.buttons.append(
                        button("Servers", lambda: self.navigate(1), "primary cta", "network-server")
                    )
                self.buttons.append(button("Add proxy", self.add, "primary cta", "list-add"))
            elif not stopped:
                self.buttons.append(
                    button("Hop", self.hop, "primary cta", "media-playlist-shuffle")
                )
                self.buttons.append(button("Disconnect", self.disconnect, "cta", "system-shutdown"))
            else:
                self.buttons.append(
                    button(
                        "Reconnect",
                        lambda: self.job("start", {}, "Starting Watchdog"),
                        "primary cta",
                        "system-shutdown",
                    )
                )
                self.buttons.append(
                    button("Servers", lambda: self.navigate(1), "cta", "network-server")
                )
        if not self.busy:
            self.auto.set_active(d["auto"])
            self.auto.set_state(d["auto"])
        self.bench.set_sensitive(bool(d["rows"]))
        self.latency.reading.set_label("—" if d["delay"] is None else f"{d['delay']:.0f} ms")
        self.latency.update(
            d["latency"], max(90, d["options"]["monitoring"]["check_interval"] * 2.5)
        )
        traffic = d["traffic"]
        self.traffic.reading.set_label("↓ " + (rate(rates[0]) if rates else "—"))
        self.traffic.upload.set_label("↑ " + (rate(rates[1]) if rates else "—"))
        self.traffic.update(traffic, 15)
        target = d["options"]["failover"]["standby_servers"]
        self.ready.set_label(f"{len(d['pool'])}/{target} ready" if target else "Disabled")
        self.table(self.pool, d["pool"], False)

    def servers(self):
        self.search = Gtk.SearchEntry(
            hexpand=True, placeholder_text="Search servers, countries or protocols"
        )
        self.search.connect("search-changed", lambda *_: self.draw_servers())
        self.order = combo(["Score", "Latency", "Speed", "Name"])
        self.order.connect("notify::selected", lambda *_: self.draw_servers())
        head = box(
            self.search,
            self.order,
            button("Benchmark", lambda: self.hop(True)),
            button("Add proxy", self.add, "primary", "list-add"),
        )
        self.listing = box(v=True, space=0, css="panel padded", valign=START)
        self.drop_note = label(
            "Drop a TXT file anywhere on this page to review a proxy list.", "hint small"
        )
        content = box(head, self.drop_note, scroll(self.listing), v=True, css="page", space=14)
        target = Gtk.DropTarget.new(Gio.File, Gdk.DragAction.COPY)
        target.connect("drop", self.drop)
        content.add_controller(target)
        self.stack.add_named(content, "1")

    def draw_servers(self):
        if not self.data:
            return
        query = self.search.get_text().strip().casefold()
        rows = [
            r
            for r in self.data["rows"]
            if query in " ".join((r["name"], r["cc"] or "", r["protocol"])).casefold()
        ]
        key = (
            lambda r: -r["score"],
            lambda r: r["ms"] if r["ms"] is not None else math.inf,
            lambda r: -(r["speed"] or 0),
            lambda r: r["name"].casefold(),
        )[self.order.get_selected()]
        rows.sort(key=key)
        self.table(self.listing, rows, True)

    def table(self, owner, rows, full):
        current = self.data["current"]
        stopped = self.data["status"] == "stopped"
        signature = (
            current,
            stopped,
            rows,
            int(time.time() / 30),
            self.data["options"]["failover"]["standby_servers"],
        )
        if getattr(owner, "signature", None) == signature:
            return
        owner.signature = signature
        clear(owner)
        headers = ["Server", "Protocol", "Latency", "Last checked"]
        widths = [0, 135, 125, 138, 119]
        if full:
            headers = ["Server", "Protocol", "Latency", "Mbit/s", "Score"]
            widths = [0, 131, 112, 86, 67, 119]
        columnsizes = [Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL) for _ in widths]

        def line(widgets):
            row = box(css="line cell", space=7)
            for w, size, group in zip(widgets, widths, columnsizes, strict=True):
                w.set_size_request(size or (100 if full else 184), -1)
                if not size or (not full and size != 119):
                    w.set_hexpand(True)
                group.add_widget(w)
                row.append(w)
            owner.append(row)

        line([label(h, "hint") for h in headers + [""]])
        if not rows:
            text = "No matching servers" if full else "No verified backups yet"
            owner.append(
                box(
                    label(text, "hint", True),
                    button("Add proxy", self.add, "flat", "list-add"),
                    css="line cell",
                )
            )
        if full and len(rows) > 50:
            size = len(rows)
            key = (self.search.get_text(), self.order.get_selected())
            if getattr(self, "page_filter", None) != key:
                self.page_offset = 0
                self.page_filter = key

            def change(step):
                self.page_offset += step
                owner.signature = None
                self.draw_servers()

            self.page_offset = min(self.page_offset, ((size - 1) // 50) * 50)
            offset = self.page_offset
            rows = rows[offset : offset + 50]
            prev = button("Previous", lambda: change(-50))
            nex = button("Next", lambda: change(50))
            prev.set_sensitive(offset > 0)
            nex.set_sensitive(offset + 50 < size)
            owner.prepend(
                box(
                    label(f"{offset + 1}–{offset + len(rows)} of {size}", "hint", True),
                    prev,
                    nex,
                    css="cell",
                )
            )
        for r in rows:
            name = label(
                display_name(r) if full or not self.demo else r["name"].split(" · ")[0],
                "strong",
                True,
            )
            name.set_max_width_chars(24 if full else 16)
            name.set_tooltip_text(r["name"])
            cell = box(label(art.flag(r["cc"]), "status"), name, space=11)
            if r["metered"]:
                cell.append(label("Metered", "small amber"))
            ms = r["ms"]
            latency = box(
                art.signal(ms, r["ok"]), label(f"{ms:.0f} ms" if ms is not None else "—"), space=7
            )
            columns = [cell, label(r["protocol"]), latency]
            if full:
                columns.extend(
                    [
                        label(f"{r['speed']:.1f}" if r["speed"] else "—"),
                        label(str(r["score"]), "mint strong"),
                    ]
                )
            else:
                columns.append(label(console2.elapsed(r["at"]) + " ago", "hint"))
            if r["blocked"]:
                action = label("Blocked", "pink")
            elif current == r["path"] and not stopped:
                action = label("●  Selected", "mint")
            else:
                action = button("Connect", lambda r=r: self.connect_row(r), "action")
            line([*columns, action])

    def history(self):
        periods = combo(["Last 24 hours", "Last 7 days", "Last 30 days"])
        events = combo(["Switches and recovery", "All events"])

        def changed(*_):
            self.days = (1, 7, 30)[periods.get_selected()]
            self.all_events = bool(events.get_selected())
            self.history_key = None
            self.poll()

        periods.connect("notify::selected", changed)
        events.connect("notify::selected", changed)
        self.totals = label("", "mint status", True)
        head = box(label("History", "title"), self.totals, events, periods, space=18)
        self.timeline = box(v=True, space=0, css="panel padded", valign=START)
        self.stack.add_named(box(head, scroll(self.timeline), v=True, space=16, css="page"), "2")

    def draw_history(self):
        d = self.data
        self.totals.set_label(d["totals"])
        events = d["events"]
        if self.demo and not self.all_events:
            events = [r for r in events if r[1] != "standby"]
        if self.history_key == events:
            return
        self.history_key = events
        clear(self.timeline)
        if not events:
            self.timeline.append(label("No events in this period yet.", "hint"))
        for t, kind, text in events:
            date = label(time.strftime("%d %b   %H:%M:%S", time.localtime(t)), "hint")
            date.set_size_request(164, -1)
            key = label(kind.capitalize(), "amber strong")
            key.set_size_request(116, -1)
            self.timeline.append(box(date, key, label(text, "", True, True), css="cell line"))

    def settings(self):
        self.prefs = box(v=True, space=14, css="page")
        self.stack.add_named(scroll(self.prefs), "3")
        self.tray_pending = False

    def sync_tray(self):
        if not self.demo and not self.tray_pending:
            self.tray_switch.set_active(dist.tray_enabled())
        self.tray_switch.set_sensitive(not self.demo and not self.tray_pending)

    def toggle_tray(self, switch, *_):
        if self.demo or self.tray_pending or switch.get_active() == dist.tray_enabled():
            return

        def finish(message):
            self.tray_pending = False
            self.sync_tray()
            self.toast(message)

        def ready(stream, result):
            try:
                started = stream.read_line_finish(result)[0] == b"ready"
            except GLib.Error:
                started = False
            if started:
                finish("Tray icon enabled. Click the dog to open Watchdog.")
            else:
                finish("Cannot start the tray icon. Check AppIndicator support and login entries.")

        self.tray_pending = True
        switch.set_sensitive(False)
        try:
            if not switch.get_active():
                dist.tray_autostart(False)
                finish("Tray icon hidden. Your connection is unchanged.")
                return
            child = Gio.Subprocess.new(
                dist.desktop_process(str(dist.CURRENT / "tray.py"), "--enable"),
                Gio.SubprocessFlags.STDOUT_PIPE,
            )
            stream = Gio.DataInputStream.new(child.get_stdout_pipe())
            stream.read_line_async(GLib.PRIORITY_DEFAULT, None, ready)
        except (GLib.Error, OSError, ValueError):
            finish("Could not change the tray icon. Check the login entry.")

    def draw_settings(self):
        d = self.data
        key = (d["providers"], d["autostart"], d["xray"])
        if self.settings_key == key:
            self.sync_tray()
            return
        self.settings_key = key
        clear(self.prefs)

        def panel(title, *widgets):
            self.prefs.append(
                box(label(title, "title"), *widgets, v=True, space=10, css="panel padded")
            )

        self.original = d["options"]
        self.fields = {}

        def field(section, name, title, help_text=""):
            val = self.original[section][name]
            if isinstance(val, bool):
                control = Gtk.Switch(active=val)
            elif isinstance(val, list):
                control = Gtk.Entry(text=", ".join(val), placeholder_text="e.g. DE, PL")
            elif name == "strategy":
                control = combo(["Stable", "Fast"], int(val == "fast"))
            else:
                control = spin(*policy.LIMITS[name], val)
            self.fields[(section, name)] = control
            return pair(title, control, help_text)

        self.tray_switch = Gtk.Switch()
        self.sync_tray()
        self.tray_switch.connect("notify::active", self.toggle_tray)
        start = button(
            "Disable" if d["autostart"] else "Enable",
            lambda: self.job("autostart", {"enabled": not d["autostart"]}, "Login startup"),
        )
        start.set_sensitive(not self.demo)
        panel(
            "Desktop",
            pair(
                "Show tray icon",
                self.tray_switch,
                "Keep the dog in the top bar when the window closes. Applies now and at login.",
            ),
            pair("Start monitoring at login", start),
        )
        self.mode = combo(list(personality3.MODES), personality3.MODES.index(d["mode"]))
        panel(
            "Preferences",
            pair(
                "Personality",
                self.mode,
                "Professional hides Cheems. Unhinged has opinions.",
            ),
            field(
                "failover",
                "strategy",
                "Ranking",
                "Stable favors reliability. Fast favors download speed.",
            ),
            field(
                "failover",
                "standby_servers",
                "Standby servers",
                "Set to zero to skip background backup checks.",
            ),
            field(
                "monitoring",
                "check_interval",
                "Health check interval",
                "Seconds between active route checks.",
            ),
            field(
                "preferences",
                "preferred_countries",
                "Preferred countries",
                "Separate two-letter codes with commas.",
            ),
            field(
                "preferences",
                "blocked_countries",
                "Blocked countries",
                "A detected blocked exit triggers replacement even when Auto-switch is off.",
            ),
            field("notifications", "enabled", "Desktop notifications"),
            box(
                gap(),
                button("Reload", self.reload_settings),
                button("Save preferences", self.save_settings, "primary"),
            ),
        )
        ports = (10808, 10809) if self.demo else (policy.SOCKS, policy.HTTP)

        def port(kind, port):
            address = "127.0.0.1:" + str(port)
            return pair(kind, button(address, lambda: self.copy(address), "flat", "edit-copy"))

        panel(
            "Local addresses",
            label("Use one of these addresses in each app that should use Watchdog.", "hint"),
            port("SOCKS5", ports[0]),
            port("HTTP", ports[1]),
        )
        xray = (
            label("Installed", "mint")
            if d["xray"]
            else button(
                "Install Xray",
                lambda: self.confirm(
                    "Install Xray?",
                    "Download and verify the pinned Xray release from GitHub to enable VLESS on this installation.",
                    "Install",
                    lambda: self.job("xray", {}, "Installing Xray"),
                ),
            )
        )
        panel(
            "Services",
            pair("Optional Xray engine", xray),
            pair(
                "Health report",
                button("Diagnostics", lambda: self.job("doctor", {}, "Diagnostics")),
            ),
        )

        def remove(name):
            self.confirm(
                "Remove provider?",
                f"Remove {name} and all its saved profiles? This also clears catalog snapshots.",
                "Remove",
                lambda: self.job("remove", {"name": name}, "Removing provider"),
            )

        providers = []
        for name in d["providers"]:
            btn = button("Remove", lambda name=name: remove(name))
            btn.set_sensitive(not self.demo)
            providers.append(pair(name, btn))
        panel(
            "Providers",
            *providers,
            box(
                button("Add proxy", self.add),
                button(
                    "Refresh",
                    lambda: self.confirm(
                        "Refresh providers?",
                        "Fetch subscription updates and revalidate the saved catalog. Your current route stays pinned.",
                        "Refresh",
                        lambda: self.job("refresh", {}, "Refreshing providers"),
                    ),
                ),
            ),
        )

    def reload_settings(self):
        self.settings_key = None
        self.poll()

    def save_settings(self):
        opts = copy.deepcopy(self.original)
        for (section, name), control in self.fields.items():
            if isinstance(control, Gtk.Switch):
                value = control.get_active()
            elif isinstance(control, Gtk.DropDown):
                value = ("stable", "fast")[control.get_selected()]
            elif isinstance(control, Gtk.SpinButton):
                value = control.get_value_as_int()
            else:
                value = [cc.strip().upper() for cc in control.get_text().split(",") if cc.strip()]
            opts[section][name] = value
        mode = personality3.MODES[self.mode.get_selected()]
        try:
            if self.demo:
                self.demo.options = policy.validate(opts)
                self.demo.mode = mode
            else:
                model.save_options(self.original, opts, mode)
            self.original = opts
            self.poll()
            self.toast("Preferences saved" + (" for this demo" if self.demo else ""))
        except BlockingIOError:
            self.toast("Watchdog is busy. Try saving again shortly.")
        except (ValueError, OSError) as exc:
            self.toast(str(exc))

    def confirm(self, title, body, verb, fn):
        sheet = Sheet(self.window, title)

        def accept():
            sheet.close()
            fn()

        sheet.actions(button("Cancel", sheet.close), button(verb, accept, "primary"))
        sheet.show(label(body, "hint", True, True))

    def disconnect(self):
        self.confirm(
            "Disconnect Watchdog?",
            "Stop the local proxy and monitoring. Apps using the proxy will lose their connection until you reconnect.",
            "Disconnect",
            lambda: self.job("stop", {}, "Disconnecting"),
        )

    def connect_row(self, row):
        if self.demo:
            self.demo.select(row["path"])
            self.navigate(0)
            return
        if not self.data["current"]:
            self.job("first", {"path": row["path"], "id": row["id"]}, "Checking " + row["name"])
        elif self.data["status"] == "stopped":
            if self.data["current"] == row["path"]:
                self.job("start", {}, "Reconnecting")
            else:
                self.confirm(
                    "Reconnect first?",
                    "Restart your previous proxy and monitor, then test and switch to "
                    + row["name"]
                    + ". If the switch fails the previous route stays active.",
                    "Reconnect and switch",
                    lambda: self.switch(row, restart=True),
                )
        else:
            self.switch(row)

    def switch(self, row, restart=False):
        self.job(
            "hop",
            dict(
                best=0,
                preview=False,
                stable=False,
                fast=False,
                country=None,
                picks={row["path"]: row["id"]},
                restart=restart,
            ),
            "Connecting to " + row["name"],
        )

    def hop(self, preview=False):
        sheet = Sheet(self.window, "Benchmark" if preview else "Hop", 485)
        count = spin(1, 2048, 5)
        cc = Gtk.Entry(placeholder_text="Any exit", max_length=2, width_chars=10)
        desc = label("", "hint note", True, True)
        go = button(
            "Test only" if preview else "Test and connect", lambda: submit(preview), "primary"
        )
        check = button("Test only", lambda: submit(True))

        def eligible():
            country = cc.get_text().strip().upper()
            return self.cli["race_order"](
                self.data["rows"], self.data["current"], country or None, benchmark=True
            )

        def update(*_):
            n = len(eligible())
            count.set_range(1, max(1, n))
            desc.set_label(
                f"{n} eligible   ·   Up to {count.get_value_as_int() * 64} MiB\nMetered servers are skipped. Your active route stays in place during the tests."
            )
            check.set_sensitive(n > 0)
            go.set_sensitive(n > 0 and (preview or self.data["status"] != "stopped"))
            sheet.note.set_text(
                "" if n else "No eligible alternatives. Try another country or add a server."
            )

        def submit(test):
            country = cc.get_text().strip().upper()
            n = count.get_value_as_int()
            if country and not re.fullmatch("[A-Z]{2}", country):
                sheet.note.set_text("Use a two-letter code such as DE.")
                return
            if country in self.data["options"]["preferences"]["blocked_countries"] or n > len(
                eligible()
            ):
                sheet.note.set_text(
                    "Check country restrictions and the number of eligible servers."
                )
                return
            sheet.close()
            self.job(
                "hop",
                dict(
                    best=n,
                    preview=test,
                    stable=False,
                    fast=False,
                    country=country or None,
                    picks=None,
                ),
                "Benchmark" if test else "Finding the fastest route",
            )

        cc.connect("changed", update)
        count.connect("value-changed", update)
        update()
        sheet.actions(button("Cancel", sheet.close), *([] if preview else [check]), go)
        sheet.show(
            label(
                "Compare download speeds without switching."
                if preview
                else "Test several servers and switch to the fastest working one.",
                "",
                True,
                True,
            ),
            pair("Server count", count),
            pair("Exit country", cc, "Only connect to a verified match."),
            desc,
        )

    def drop(self, target, file, x, y):
        if self.busy or not self.data:
            return False
        self.add(file)
        return True

    def add(self, file=None):
        if self.demo:
            self.toast("Demo only · Open the live GUI to import private addresses.")
            return
        sheet = Sheet(self.window, "Add proxy", 515)
        source = combo(
            ["Proxy or proxy list", "Manual entry", "Subscription", "VLESS link or mixed list"]
        )
        addr = Gtk.Entry(
            visibility=False,
            placeholder_text="Paste a proxy address or list",
            input_purpose=Gtk.InputPurpose.PASSWORD,
        )
        addr.set_property("truncate-multiline", False)
        addr.set_max_length(16384)
        name = Gtk.Entry(placeholder_text="Optional public label")
        kind = combo(["SOCKS5", "HTTPS", "HTTP"])
        host = Gtk.Entry(placeholder_text="Host or IP address", hexpand=True)
        port = Gtk.Entry(placeholder_text="Port", width_chars=7, max_width_chars=8)
        login = Gtk.Entry(placeholder_text="Username", hexpand=True)
        password = Gtk.Entry(
            placeholder_text="Password", visibility=False, input_purpose=Gtk.InputPurpose.PASSWORD
        )
        manual = box(box(host, port), box(login, password), v=True)
        metered = Gtk.CheckButton(label="Residential · skip speed samples and background scans")
        file_info = label("", "hint", True, True)
        hint = label("", "hint", True, True)
        protocol = pair("Protocol for bare addresses", kind)
        draft = None

        def use_file(f):
            nonlocal draft
            try:
                if not f.get_path():
                    raise ValueError
                draft = policy.limited(Path(f.get_path()), 4 << 20).decode("utf-8-sig")
            except (ValueError, OSError):
                draft = None
                file_info.set_label("")
                sheet.note.set_text("Choose a regular local UTF-8 file up to 4 MiB.")
                return
            source.set_selected(3 if "vless://" in draft.lower() else 0)
            addr.set_text("")
            file_info.set_label(f"{len(draft.splitlines())} lines loaded · type to replace")
            sheet.note.set_text("")

        def browse():
            chooser = Gtk.FileChooserNative.new(
                "Choose a TXT list", sheet.window, Gtk.FileChooserAction.OPEN, "Open", "Cancel"
            )

            def reply(win, result):
                if result == Gtk.ResponseType.ACCEPT:
                    use_file(win.get_file())
                win.destroy()

            chooser.connect("response", reply)
            chooser.show()

        choose = button("TXT file…", browse)
        address = box(addr, choose)
        addr.set_hexpand(True)

        def change(*_):
            i = source.get_selected()
            manual.set_visible(i == 1)
            address.set_visible(i != 1)
            choose.set_visible(i in (0, 3))
            file_info.set_visible(i in (0, 3))
            addr.set_placeholder_text(
                ["Address or list", "", "Private HTTPS URL", "VLESS link or list"][i]
            )
            name.set_placeholder_text(
                "Provider name (e.g. home)" if i >= 2 else "Optional public label"
            )
            protocol.set_visible(i != 2)
            metered.set_visible(i < 2)
            submit_btn.set_label("Save provider" if i >= 2 else "Test proxies")
            hint.set_text(
                (
                    "URLs keep their own protocol. HTTP and SOCKS5 use an unencrypted link to the proxy. A single test can download 1 MiB."
                    if i < 2
                    else "Requires Xray. Save this source without switching. Choose a server to connect after import."
                )
            )

        def submit():
            i = source.get_selected()
            text = addr.get_text().strip() or (draft if i in (0, 3) else "") or ""
            protocol_name = ("socks5", "https", "http")[kind.get_selected()]
            title = name.get_text().strip()
            if i >= 2 and not re.fullmatch("[a-z0-9][a-z0-9_]{0,23}", title):
                sheet.note.set_text(
                    "Use a short provider name with lowercase letters, digits or underscores."
                )
                return
            if i >= 2 and not self.data["xray"]:
                sheet.note.set_text("Install Xray from Settings first.")
                return
            if i == 1:
                try:
                    text = policy.proxy_address(
                        protocol_name,
                        host.get_text(),
                        port.get_text(),
                        login.get_text(),
                        password.get_text(),
                    )
                except ValueError as exc:
                    sheet.note.set_text(str(exc))
                    return
            if i != 1 and addr.get_text() and len(addr.get_text()) >= 16384:
                sheet.note.set_text("Use TXT file for a long list to avoid cutting off an address.")
                return
            if len(text.encode()) > 4 << 20:
                sheet.note.set_text("Use a list no larger than 4 MiB.")
                return
            if not text:
                sheet.note.set_text("Enter an address first.")
                return
            sheet.close()
            if i >= 2:
                self.job(
                    "subscription" if i == 2 else "list",
                    dict(name=title, url=text, protocol=protocol_name),
                    "Saving provider",
                )
            else:
                self.job(
                    "add",
                    dict(
                        text=text,
                        default_type=protocol_name,
                        label=title,
                        metered=metered.get_active(),
                    ),
                    "Testing proxies",
                )

        submit_btn = button("Test proxies", submit, "primary")
        source.connect("notify::selected", change)

        def edited(*_):
            nonlocal draft
            if addr.get_text():
                draft = None
                file_info.set_label("")

        addr.connect("changed", edited)
        change()
        if file:
            use_file(file)
        sheet.actions(button("Cancel", sheet.close), submit_btn)
        sheet.show(source, name, address, file_info, manual, protocol, metered, hint)

    def job(self, action, options, title):
        if self.busy:
            self.busy.window.present()
            return
        if self.demo:
            self.sample_job(action, options, title)
        else:
            self.busy = Operation(self, title, action, options)
            if action == "hop" and self.data:
                self.draw()

    def sample_job(self, action, options, title):
        if action in ("start", "stop"):
            self.demo.select(self.demo.current if action == "start" else None)
            self.navigate(0)
            return
        if action == "hop":
            picks = self.cli["race_order"](
                self.data["rows"], self.demo.current, options["country"], benchmark=True
            )[: options["best"]]
            rows = [r for r in self.data["rows"] if r["path"] in picks and r["ok"]]
            rows.sort(key=lambda r: r["speed"], reverse=True)
            if not rows:
                self.toast("No proxy passed. Try another server.")
                return
            if not options["preview"]:
                self.connect_row(rows[0])
            desc = "\n".join(f"{r['name']}    ·    {r['speed']} Mbit/s" for r in rows)
            desc += "\n\n" + (
                "Current server unchanged."
                if options["preview"]
                else "Connected to " + rows[0]["name"]
            )
        else:
            desc = "Sample servers only. Open the live window for diagnostics and provider updates."
        sheet = Sheet(self.window, title + "  ·  Demo")
        sheet.actions(button("Close", sheet.close, "primary"))
        sheet.show(label(desc, "", True, True))


class Operation(Sheet):
    """Streaming progress, with an explicit handoff before applying changes."""

    def __init__(self, owner, title, action, options):
        super().__init__(owner.window, title, 550)
        self.owner = owner
        self.action = action
        self.window.connect("close-request", self.dismiss)
        self.detail = label("Getting ready…", "hint", True, True)
        self.spinner = Gtk.Spinner(spinning=True)
        self.log = Gtk.TextView(
            editable=False,
            wrap_mode=Gtk.WrapMode.WORD_CHAR,
            cursor_visible=False,
            top_margin=10,
            left_margin=10,
            right_margin=10,
            bottom_margin=10,
            pixels_below_lines=6,
        )
        self.view = scroll(self.log)
        self.view.set_min_content_height(220)
        self.view.set_visible(False)
        self.cancel_button = button("Cancel", self.cancel)
        self.actions(self.cancel_button)
        self.show(box(self.spinner, self.detail), self.view)
        self.proc = None
        self.done = self.cancelled = self.review = False
        self.saved = None
        self.passing = []
        self.i = 0
        self.set_cancellable(action in ("hop", "add") and not options.get("restart"))
        self.switching = action == "hop" and not options.get("preview")
        threading.Thread(target=self.worker, args=(options,), daemon=True).start()

    def worker(self, options):
        result = dict(kind="done", rc=1, message="Action interrupted. Check Watchdog diagnostics.")
        try:
            with subprocess.Popen(
                [sys.executable, "-IB", str(HERE / "gui_model.py")],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            ) as proc:
                self.proc = proc
                if self.cancelled:
                    proc.terminate()
                else:
                    self.reply(json.dumps([self.action, options], ensure_ascii=False))
                for line in proc.stdout:
                    event = json.loads(line)
                    if event["kind"] == "done":
                        result = event
                        break
                    GLib.idle_add(self.event, event)
        except (OSError, ValueError):
            pass
        GLib.idle_add(self.finish, result)

    def reply(self, value):
        try:
            self.proc.stdin.write((value + "\n").encode())
            self.proc.stdin.flush()
        except (OSError, ValueError):
            pass

    def dismiss(self, *_):
        if self.done:
            return False
        if self.cancellable:
            self.cancel()
        return True

    def set_cancellable(self, value):
        self.cancellable = value
        self.cancel_button.set_sensitive(value)

    def cancel(self):
        if not self.cancellable:
            return
        self.cancelled = True
        self.set_cancellable(False)
        self.footer.set_sensitive(False)
        self.detail.set_label("Cancelling…")
        if self.review:
            self.reply("")
        elif self.proc:
            try:
                self.proc.terminate()
            except ProcessLookupError:
                pass

    def commit(self, value):
        self.set_cancellable(False)
        self.footer.set_sensitive(False)
        self.spinner.start()
        self.detail.set_label("Applying changes…")
        self.reply(value)

    def append(self, text):
        self.view.set_visible(True)
        buf = self.log.get_buffer()
        buf.insert(buf.get_end_iter(), text + "\n")
        self.log.scroll_to_iter(buf.get_end_iter(), 0, False, 0, 1)

    def event(self, e):
        kind = e["kind"]
        if self.cancelled:
            if kind in ("authorize", "review"):
                self.reply("")
            return
        if kind == "restarted":
            self.set_cancellable(True)
            if self.owner.quitting:
                self.cancel()
        elif kind == "queue":
            self.labels = e["labels"]
        elif kind == "start":
            self.detail.set_label(f"Testing {e['index'] + 1} of {len(self.labels)}")
        elif kind == "plan":
            self.count = e["count"]
            self.detail.set_label(f"Checking {self.count} proxies · {e['skipped']} skipped")
        elif kind in ("checked", "result"):
            r = e.get("result", e)
            name = e["label"] if kind == "checked" else self.labels[e["index"]]
            fields = [name]
            if r["ok"]:
                fields.append(r.get("country") or "Unknown exit")
                if r.get("ms") is not None:
                    fields.append(f"{r['ms']:.0f} ms")
                if r.get("speed"):
                    fields.append(f"{r['speed']:.1f} Mbit/s")
                if kind == "checked":
                    self.passing.append((self.i, name))
            else:
                fields.append(r.get("reason") or "Failed")
            self.append("   ·   ".join(fields))
            self.i += 1
        elif kind == "winner":
            self.append("Selected   " + self.labels[e["index"]])
        elif kind == "authorize":
            self.commit("y")
        elif kind == "review":
            self.review = True
            self.spinner.stop()
            self.detail.set_label(f"{len(self.passing)} passed. Save all working proxies?")
            self.selected = combo([name for i, name in self.passing])
            self.body.insert_child_after(pair("Connect to", self.selected), self.view)
            self.actions(
                button("Cancel", self.cancel),
                button("Save only", lambda: self.commit("s")),
                button(
                    "Save and connect",
                    lambda: self.commit(str(self.passing[self.selected.get_selected()][0])),
                    "primary",
                ),
            )
        elif kind == "saved":
            self.saved = e
        elif kind in ("report", "output"):
            self.append(e["text"])

    def finish(self, event):
        self.done = True
        self.spinner.stop()
        self.owner.busy = None
        if self.owner.quitting:
            self.close()
            self.owner.window.close()
            return
        if self.action == "hop" and self.owner.data:
            self.owner.draw()
        self.owner.poll()
        self.footer.set_sensitive(True)
        message = event["message"]
        if self.cancelled or event["rc"] == 130:
            self.close()
            self.owner.toast("Cancelled")
        elif event["rc"]:
            self.detail.set_label("Could not complete the action")
            self.note.set_label(message or "Check Settings → Diagnostics.")
            self.actions(button("Close", self.close, "primary"))
        elif self.action in ("doctor", "refresh") or (self.action == "hop" and not self.switching):
            self.detail.set_label(message or "Complete")
            self.actions(button("Close", self.close, "primary"))
        else:
            self.close()
            self.owner.toast(message or "Connected")
            if self.saved and self.saved["connect"]:
                self.owner.connect_row(
                    dict(
                        path=self.saved["path"],
                        id=self.saved["identity"],
                        name=self.passing[self.selected.get_selected()][1],
                    )
                )
            elif self.action in ("add", "list", "subscription"):
                self.owner.navigate(1)
            elif self.switching or self.action == "first":
                self.owner.navigate(0)


def run(cli, demo):
    Gtk.init()
    display = Gdk.Display.get_default()
    if display is None:
        raise SystemExit("Open Watchdog GUI in a graphical session.")
    Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
    css = Gtk.CssProvider()
    css.load_from_path(str(HERE / "gui.css"))
    Gtk.StyleContext.add_provider_for_display(display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    app = Gtk.Application(
        application_id=dist.APP_ID + (".Preview" if demo else ".Gui"),
        flags=Gio.ApplicationFlags.NON_UNIQUE if demo else Gio.ApplicationFlags(0),
    )

    def activate(application):
        active = application.get_active_window()
        if active:
            active.present()
        else:
            application.dashboard = Window(application, cli, demo)

    def stop():
        # A Python KeyboardInterrupt in a GTK callback can be swallowed by GI.
        # Let any acknowledged switch finish before releasing the dashboard lock.
        dashboard = getattr(app, "dashboard", None)
        if dashboard is None:
            app.quit()
        elif dashboard.busy:
            dashboard.quitting = True
            dashboard.busy.cancel()
        elif not dashboard.closed:
            dashboard.window.close()
        return GLib.SOURCE_CONTINUE

    app.connect("activate", activate)
    handlers = [
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, stop)
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    ]
    try:
        return app.run(["watchdog"])
    finally:
        for handler in handlers:
            GLib.source_remove(handler)
