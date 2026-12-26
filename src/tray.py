# SPDX-License-Identifier: MPL-2.0
"""The optional desktop indicator. GTK 3 must stay out of the GTK 4 dashboard."""

import fcntl
import os
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import distribution as dist
import policy2 as policy


def serve(enable):
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    try:
        gi.require_version("AyatanaAppIndicator3", "0.1")
        from gi.repository import AyatanaAppIndicator3 as indicator
    except (ImportError, ValueError):
        gi.require_version("AppIndicator3", "0.1")
        from gi.repository import AppIndicator3 as indicator
    from gi.repository import Gdk, Gio, GLib, Gtk

    if not Gtk.init_check()[0]:
        raise ValueError("A graphical session is required.")
    GLib.set_application_name("Watchdog")

    def show(*_):
        # A desktop launch context carries activation information to the window manager.
        context = Gdk.Display.get_default().get_app_launch_context()
        context.set_timestamp(Gtk.get_current_event_time())
        argv = dist.desktop_process(str(dist.CURRENT / "watchdog"), "gui")
        command = " ".join(GLib.shell_quote(arg.replace("%", "%%")) for arg in argv)
        app = Gio.AppInfo.create_from_commandline(
            command, "Watchdog", Gio.AppInfoCreateFlags.SUPPORTS_STARTUP_NOTIFICATION
        )
        app.launch([], context)

    dog = indicator.Indicator.new(
        "watchdog-gui",
        dist.icon_id(dist.selected_icon()),
        indicator.IndicatorCategory.APPLICATION_STATUS,
    )
    dog.set_title("Watchdog")
    menu = Gtk.Menu()
    launch = Gtk.MenuItem.new_with_label("Open Watchdog")
    launch.connect("activate", show)
    menu.append(launch)
    hide = Gtk.MenuItem.new_with_label("Hide tray icon")
    hide.connect("activate", lambda *_: dist.tray_autostart(False))
    menu.append(hide)
    menu.show_all()
    dog.set_menu(menu)
    dog.set_secondary_activate_target(launch)

    # Removing our login entry also stops the current session's icon. No polling,
    # PID files, or commands to the proxy supervisor are needed.
    def changed(*_):
        if not dist.tray_enabled():
            Gtk.main_quit()

    if enable:
        dist.tray_autostart(True)
    monitor = Gio.File.new_for_path(str(dist.TRAY_ENTRY)).monitor_file(Gio.FileMonitorFlags.NONE)
    monitor.connect("changed", changed)
    if not dist.tray_enabled():
        return
    dog.set_status(indicator.IndicatorStatus.ACTIVE)
    if enable:
        print("ready", flush=True)
    try:
        Gtk.main()
    finally:
        monitor.cancel()
        dog.set_status(indicator.IndicatorStatus.PASSIVE)


def main():
    os.umask(0o077)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    if os.geteuid() == 0 or sys.argv[1:] not in ([], ["--enable"]):
        raise SystemExit(1)
    dist.require_install()
    enable = sys.argv[1:] == ["--enable"]
    if not enable and not dist.tray_enabled():
        return
    with (policy.STORE / "tray.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if enable and dist.tray_enabled():
                print("ready", flush=True)
            return
        serve(enable)


if __name__ == "__main__":
    main()
