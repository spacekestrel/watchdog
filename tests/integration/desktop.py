# SPDX-License-Identifier: MPL-2.0
"""Exercise the application menu, quick setup and GNOME actions in a disposable session."""

import json
import shutil
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local
from manual import dialog
from proxy_pool import listeners


def exercise(work, state, call, start_provider, url, env, server):
    home = Path(env["HOME"])
    boot = home / ".local/bin/watchdog"
    env.update(
        XDG_CURRENT_DESKTOP="ubuntu:GNOME",
        GSETTINGS_BACKEND="keyfile",
        GIO_USE_PROXY_RESOLVER="gnome",
    )
    assert "DBUS_SESSION_BUS_ADDRESS" not in env
    env["XDG_RUNTIME_DIR"] = str(work / "runtime")
    Path(env["XDG_RUNTIME_DIR"]).mkdir(mode=0o700)
    assert "GNOME mode" in call("proxy", "status")
    data = home / ".local/share"
    *icons, menu = local.dist.menu_files(data)
    assert "desktop doctor" in menu.read_text()
    assert [path.read_text() for path in icons] == list(local.dist.ICONS.values())

    def check_launcher(name):
        # Resolve by application ID, just as a pinned launcher would.
        resolved = call(
            "-IB",
            "-c",
            """
import sys
try:
    from gi.repository import GioUnix
except ImportError:
    from gi.repository import Gio as GioUnix
app = GioUnix.DesktopAppInfo.new(sys.argv[1])
print(app.get_filename())
print(app.get_icon().get_names()[0])
""",
            menu.name,
            program="/usr/bin/python3",
        )
        assert resolved.splitlines() == [str(menu), local.dist.icon_id(name)], resolved
        if shutil.which("desktop-file-validate"):
            call(menu, program="/usr/bin/desktop-file-validate")

    check_launcher("Night Shift")
    call("desktop", "remove")
    assert not menu.exists() and not any(p.exists() for p in icons)
    menu.write_text("someone else's menu")
    assert "exists" in call("desktop", "install", rc=1)
    assert not any(p.exists() for p in icons) and menu.read_text() == "someone else's menu"
    menu.unlink()
    call("desktop", "install")

    def gs(*words):
        return call(*words, program="/usr/bin/gsettings").strip()

    schema = "org.gnome.system.proxy"
    gs("set", schema, "mode", "auto")
    gs("set", schema, "ignore-hosts", "['localhost','127.0.0.0/8','demo.lan']")
    gs("set", schema + ".https", "host", "proxy.example")
    gs("set", schema + ".https", "port", "8443")
    baseline = gs("list-recursively", schema)
    backup = state / "desktop-proxy.json"
    endpoints, inbounds = listeners(work)
    service = start_provider("quick", inbounds)
    dialog(
        boot,
        env,
        ["setup"],
        [
            ("Choose 1–6", "1"),
            ("Proxy address (hidden)", endpoints["SecureAuth"]),
            ("Residential or pay per GB?", "y"),
            ("Single session", "s"),
            ("desktop login", "n"),
            ("Apply to GNOME?", ""),
            ("Ready. Press Enter", ""),
        ],
    )
    assert gs("list-recursively", schema) == baseline and not backup.exists()

    active = (state / "active.json").read_bytes()
    for name in ("Fast Hop", "One Eye Open", "Unhinged", "Night Shift"):
        dialog(boot, env, [], [("STANDBY", b"4i\x1b[C"), (f"‹ {name} ›", b"q")])
        check_launcher(name)
        assert (state / "active.json").read_bytes() == active
    print(
        "All four icons persisted across dashboard restarts and resolved through GIO.", flush=True
    )

    def enable():
        dialog(boot, env, ["proxy", "enable"], [("Apply to GNOME?", "y")])
        assert backup.stat().st_mode & 0o777 == 0o600
        assert "Watchdog endpoints active · yes" in call("proxy", "status")
        assert "demo.lan" in gs("get", schema, "ignore-hosts")
        assert "127.0.0.1" in gs("get", schema + ".https", "host")
        result = call(
            "-IB",
            "-c",
            "from gi.repository import Gio; print(Gio.ProxyResolver.get_default().lookup('https://example.com/',None)[0])",
            program="/usr/bin/python3",
        )
        assert urlsplit(result.strip()).hostname == "127.0.0.1"

    assert "own terminal" in call("proxy", "enable", rc=1)
    enable()
    call("stop", "--direct")
    assert gs("get", schema, "mode") == "'none'"
    call("proxy", "restore")
    assert not backup.exists() and not (state / "gnome-proxy.json").exists()
    assert gs("list-recursively", schema) == baseline
    call("desktop", "start")
    enable()
    gs("set", schema + ".http", "port", "9911")
    assert "changed" in call("proxy", "restore", rc=1)
    assert "changed" in call("uninstall", "--yes", rc=1)
    assert gs("get", schema + ".http", "port") == "9911" and backup.exists()
    gs("set", schema + ".http", "port", str(json.loads((state / "ports.json").read_text())[1]))
    call("proxy", "restore")
    assert gs("list-recursively", schema) == baseline
    gs("set", schema + ".http", "use-authentication", "true")
    assert "authentication" in call("proxy", "enable", rc=1)
    gs("reset", schema + ".http", "use-authentication")
    enable()
    menu.write_text("personal edits")
    call("uninstall", "--yes")
    assert service.poll() is None
    assert gs("list-recursively", schema) == baseline and not state.exists()
    assert not any(p.exists() for p in icons) and menu.read_text() == "personal edits"
    print(
        "Application actions, quick proxy setup, GNOME opt-in, pause, edit protection, restore and uninstall passed.",
        flush=True,
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        local.run(Path(work), Path(sys.argv[1]).resolve(), dashboard=exercise, native=True)
