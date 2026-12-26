# SPDX-License-Identifier: MPL-2.0
"""Run the actual GTK window against the loopback fixtures, on a private display."""

import json
import os
import runpy
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def check(work, state, call, start_provider, url, env, server):
    from proxy_pool import listeners

    endpoints, inbounds = listeners(work)
    start_provider("regular", inbounds)
    gui_env = dict(env)
    for name in (
        "DISPLAY",
        "XAUTHORITY",
        "GDK_BACKEND",
        "GSK_RENDERER",
        "GTK_A11Y",
        "DBUS_SESSION_BUS_ADDRESS",
        "XDG_RUNTIME_DIR",
        "GIO_USE_VFS",
    ):
        if name in os.environ:
            gui_env[name] = os.environ[name]
    data = json.dumps(
        [
            endpoints["SecureAuth"],
            endpoints["SocksAuth"],
            url + "secret-one",
            server.feeds["/feed/secret-two"][1].decode(),
        ]
    )
    subprocess.run(
        [sys.executable, "-IB", str(Path(__file__).resolve()), "--window"],
        cwd=work,
        env=gui_env,
        input=data,
        text=True,
        timeout=140,
        check=True,
    )
    assert "STOPPED" in call("status")


def window():
    import base64
    import traceback

    if Path.home() != Path.cwd() / "tester home":
        raise RuntimeError("Run through the isolated loopback fixture")
    lib = Path.home() / ".local/share/watchdog-desktop/current"
    cli = runpy.run_path(str(lib / "watchdog"))
    import gui
    from gui import Gio, GLib, Gtk
    from gui_model import snapshot

    failures = []

    def error(*args):
        traceback.print_exception(*args)
        failures.append(True)

    sys.excepthook = error
    address, second, url, mixed = json.load(sys.stdin)
    app = Gtk.Application(
        application_id="org.example.TestWatchdog", flags=Gio.ApplicationFlags.NON_UNIQUE
    )
    app.register()
    assert not snapshot(cli, 1)["rows"]
    context = GLib.MainContext.default()

    def wait(test, timeout=18):
        end = time.monotonic() + timeout
        while True:
            while context.pending():
                context.iteration(False)
            assert not failures
            if test():
                return
            if time.monotonic() > end:
                print(win.message.get_label(), win.busy and win.busy.detail.get_label())
                for w in Gtk.Window.list_toplevels():
                    if w.get_visible():
                        print(
                            w.get_title(),
                            [
                                x.get_text()
                                for x in walk(w)
                                if isinstance(x, Gtk.Label) and x.has_css_class("pink")
                            ],
                        )
                raise TimeoutError("Window did not reach expected state")
            time.sleep(0.025)

    def walk(w):
        yield w
        child = w.get_first_child()
        while child:
            yield from walk(child)
            child = child.get_next_sibling()

    def modal():
        return next(
            (w for w in Gtk.Window.list_toplevels() if w.get_visible() and w.get_modal()), None
        )

    def click(w, name):
        btn = next(b for b in walk(w) if isinstance(b, Gtk.Button) and b.get_label() == name)
        assert btn.get_sensitive()
        btn.emit("clicked")

    def idle():
        return win.busy is None and not win.loading and not modal()

    win = gui.Window(app, cli, True)
    wait(lambda: win.data and win.window.get_mapped())
    assert win.data["cc"] == "PL" and win.scene.visual["online"]
    assert all(win.scene.visual["levels"])
    settings = win.scene.get_settings()
    motion = settings.get_property("gtk-enable-animations")
    settings.set_property("gtk-enable-animations", False)
    win.draw()
    assert win.scene.tick is None
    settings.set_property("gtk-enable-animations", True)
    win.draw()
    wait(lambda: win.scene.frame > 0)
    win.navigate(2)
    wait(lambda: win.scene.tick is None)
    win.navigate(0)
    win.hop()
    click(modal(), "Test and connect")
    click(modal(), "Close")
    assert win.data["cc"] == "DE" and win.scene.selection == win.data["selected"]
    # Repeated redraws of the same route must not prolong the reaction.
    changed = win.scene.changed_at
    assert changed is not None
    win.draw()
    assert win.scene.changed_at == changed
    wait(lambda: win.scene.changed_at is None, 4)
    win.draw()
    assert win.scene.changed_at is None
    win.demo.fail()
    win.poll()
    assert win.scene.visual["lost"] and win.scene.recovering
    win.demo.failed -= 5
    win.poll()
    assert win.scene.visual["online"] and win.scene.changed_at is not None
    assert not win.scene.recovering
    settings.set_property("gtk-enable-animations", motion)
    for tab in win.tabs:
        tab.emit("clicked")
    win.mode.set_selected(0)
    win.save_settings()
    win.navigate(0)
    assert win.data["mode"] == "Professional" and win.scene.visual["online"]
    assert win.scene.visual["mode"] == "Professional"
    win.disconnect()
    click(modal(), "Disconnect")
    assert win.data["status"] == "stopped"
    assert win.scene.tick is None and win.scene.visual["levels"] == (0, 0)
    win.window.close()
    print("Demo, tabs, hop and offline settings passed", flush=True)
    win = gui.Window(app, cli, False)
    wait(lambda: win.data)
    win.add()
    entries = [x for x in walk(modal()) if isinstance(x, Gtk.Entry)]
    hidden = next(x for x in entries if x.get_placeholder_text() == "Address or list")
    assert not hidden.get_visibility()
    hidden.set_text(address + "\n" + second)
    click(modal(), "Test proxies")
    wait(lambda: win.busy and win.busy.review)
    assert len(win.busy.passing) == 2
    buf = win.busy.log.get_buffer()
    for secret in ("proxy-secret", "private-user", "127.0.0.1"):
        assert secret not in buf.get_text(*buf.get_bounds(), True)
    click(modal(), "Cancel")
    wait(idle)
    assert not snapshot(cli)["rows"]
    path = Path.cwd() / "list.txt"
    path.write_text(address + "\n" + second)
    win.add(Gio.File.new_for_path(str(path)))
    click(modal(), "Test proxies")
    wait(lambda: win.busy and win.busy.review)
    click(modal(), "Save and connect")
    wait(lambda: idle() and win.data["status"] == "verified", 35)
    first = win.data["current"]
    assert win.data["cc"] == "PT"
    assert next(r["protocol"] for r in win.data["rows"] if r["path"] == first) == "HTTPS"
    print("Add, discard, file import, review and first authenticated connection passed", flush=True)
    win.auto.set_active(False)
    wait(lambda: idle() and not win.data["auto"])
    win.auto.set_active(True)
    wait(lambda: idle() and win.data["auto"])
    win.bench.emit("clicked")
    click(modal(), "Test only")
    assert win.scene.visual["state"] == "checking"
    wait(lambda: not win.busy and modal())
    assert win.scene.visual["state"] != "checking"
    click(modal(), "Close")
    assert snapshot(cli)["current"] == first
    win.navigate(1)
    click(win.listing, "Connect")
    wait(lambda: idle() and win.data["current"] != first and win.data["status"] == "verified", 35)
    print("Auto-switch toggle, benchmark and exact SOCKS5 selection passed", flush=True)
    win.navigate(2)
    wait(lambda: idle() and win.data["events"])
    win.navigate(3)
    win.fields["failover", "standby_servers"].set_value(2)
    win.save_settings()
    assert snapshot(cli)["options"]["failover"]["standby_servers"] == 2
    win.job("doctor", {}, "Diagnostics")
    wait(lambda: not win.busy and modal())
    click(modal(), "Close")
    win.job("subscription", dict(name="home", url=url), "Subscription")
    wait(lambda: idle() and "home" in win.data["providers"])
    win.job(
        "list", dict(name="file", protocol="http", url=base64.b64decode(mixed).decode()), "VLESS"
    )
    wait(lambda: idle() and "file" in win.data["providers"])
    win.job("remove", dict(name="file"), "Remove")
    wait(lambda: idle() and "file" not in win.data["providers"])
    win.navigate(0)
    print("History, preferences, diagnostics, VLESS and subscription management passed", flush=True)
    win.disconnect()
    click(modal(), "Disconnect")
    wait(lambda: idle() and win.data["status"] == "stopped")
    win.connect_row(next(r for r in win.data["rows"] if r["path"] == first))
    click(modal(), "Reconnect and switch")
    wait(lambda: idle() and win.data["status"] == "verified" and win.data["current"] == first, 35)
    win.job("stop", {}, "Disconnect")
    wait(lambda: idle() and win.data["status"] == "stopped")
    win.window.close()
    assert not failures
    print("Stop, reconnect to a different proxy and shutdown passed", flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--window"]:
        window()
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import local

        with tempfile.TemporaryDirectory() as work:
            local.run(Path(work), Path(sys.argv[1]).resolve(), dashboard=check)
