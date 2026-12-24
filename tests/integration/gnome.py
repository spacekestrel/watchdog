# SPDX-License-Identifier: MPL-2.0
"""Run the unmodified watchdog CLI with private GNOME settings and fake service commands."""

import os
import signal
import subprocess
import tempfile
import time
from pathlib import Path

source = Path(__file__).resolve().parents[2] / "src"
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    import shutil

    command = d / "watchdog"
    for filename in [
        "watchdog",
        "agent2.py",
        "policy2.py",
        "records2.py",
        "console2.py",
        "probe2.py",
        "xray-watchdog.py",
    ]:
        shutil.copy(source / filename, d)
    state_root = d / ".local/share/watchdog-desktop"
    (state_root / "state").mkdir(parents=True)
    (state_root / "installed.json").write_text("{}")
    (d / "runtime.py").write_text("""
from pathlib import Path
def status():
    return {name: Path(name).read_text() for name in ('xray','xray-watchdog')}
def active_engine():
    return "Built-in" if status()["xray"] == "active" else None
def apply(action,state):
    if any(Path(f'deny-{action}-{unit}').exists() for unit in status()):
        raise OSError('fixture refused operation')
    for unit in status():
        Path(unit).write_text(state)
def start(): apply('start','active')
def stop(): apply('stop','inactive')
""")
    (d / "bin").mkdir()
    env = {
        "PATH": str(d / "bin") + ":/usr/bin:/bin",
        "TMPDIR": str(d),
        "HOME": str(d),
        "LANG": "C.UTF-8",
        "GSETTINGS_BACKEND": "keyfile",
        "GIO_USE_PROXY_RESOLVER": "gnome",
        "XDG_CONFIG_HOME": str(d / "config"),
        "XDG_STATE_HOME": str(d / "state"),
        "XDG_CURRENT_DESKTOP": "ubuntu:GNOME",
        "PYTHONUNBUFFERED": "1",
    }
    state = state_root / "state/gnome-proxy.json"
    units = ("xray", "xray-watchdog")
    for u in units:
        (d / u).write_text("active")

    def fake(name, code):
        path = d / "bin" / name
        path.write_text('#!/bin/sh\nset -eu\ncd "$HOME"\n' + code)
        path.chmod(0o700)

    fake(
        "gsettings",
        """if test "$1" = set; then
    if test -e "deny-$4"; then exit 1; fi
    if test -e interrupt; then
        touch reached
        while ! test -e released; do sleep .01; done
    fi
fi
exec /usr/bin/gsettings "$@"
""",
    )

    def gs(*args):
        return (
            subprocess.check_output(["/usr/bin/gsettings", *args], env=env, text=True)
            .strip()
            .strip("'")
        )

    schema = "org.gnome.system.proxy"

    def setmode(mode):
        gs("set", schema, "mode", mode)

    def getmode():
        return gs("get", schema, "mode")

    def endpoint(scheme, host, port):
        gs("set", schema + "." + scheme, "host", host)
        gs("set", schema + "." + scheme, "port", str(port))

    def resolution():
        return subprocess.check_output(
            [
                "/usr/bin/python3",
                "-c",
                """from gi.repository import Gio
print(Gio.ProxyResolver.get_default().lookup('https://example.com/',None)[0])""",
            ],
            env=env,
            text=True,
        ).strip()

    def call(args, rc=0, interrupt=False):
        if interrupt:
            for n in ("reached", "released"):
                (d / n).unlink(missing_ok=True)
            (d / "interrupt").touch()
        p = subprocess.Popen(
            [command, *args.split()],
            cwd=d,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            text=True,
        )
        if interrupt:
            stop = time.monotonic() + 4
            while not (d / "reached").exists():
                assert time.monotonic() < stop and p.poll() is None, args
                time.sleep(0.005)
            os.killpg(p.pid, signal.SIGINT)
            time.sleep(0.03)
            os.killpg(p.pid, signal.SIGINT)
            (d / "released").touch()
            (d / "interrupt").unlink()
        out = p.communicate(timeout=10)[0]
        assert p.returncode == rc and "Traceback" not in out, (args, p.returncode, rc, out)
        return out

    def verify(running, mode, marker):
        expected = "active" if running else "inactive"
        assert [(d / u).read_text() for u in units] == [expected] * 2
        assert getmode() == mode, (getmode(), mode)
        assert state.exists() == marker, (state.exists(), marker)

    endpoint("http", "127.0.0.1", 10809)
    endpoint("https", "127.0.0.1", 10809)
    endpoint("socks", "127.0.0.1", 10808)
    gs("set", schema, "ignore-hosts", "['localhost','127.0.0.0/8','::1','demo.lan']")
    setmode("manual")
    baseline = gs("list-recursively", schema)
    assert "127.0.0.1:10809" in resolution(), resolution()
    call("stop --d", 2)
    verify(True, "manual", False)
    call("start --direct", 2)
    verify(True, "manual", False)
    call("stop")
    verify(False, "manual", False)
    print("Plain stop leaves GNOME unchanged.", flush=True)
    call("stop --direct")
    verify(False, "none", True)
    assert resolution() == "direct://", resolution()
    assert state.stat().st_mode & 0o777 == 0o600
    assert "Restore pending" in call("status")
    call("stop --direct")
    verify(False, "none", True)
    call("start")
    verify(True, "manual", False)
    assert baseline == gs("list-recursively", schema) and "127.0.0.1:10809" in resolution()
    print(
        "Repeated direct stop uses direct://, start restores exact settings and proxy resolution.",
        flush=True,
    )
    call("stop --direct", 130, True)
    verify(False, "none", True)
    call("start", 130, True)
    verify(True, "manual", False)
    print("Ctrl+C twice during each mode change leaves a consistent pair.", flush=True)
    setmode("none")
    call("stop --direct")
    verify(False, "none", False)
    call("start")
    verify(True, "none", False)
    print("Already direct stays direct.", flush=True)
    setmode("auto")
    call("stop --direct", 1)
    verify(True, "auto", False)
    setmode("manual")
    endpoint("https", "example.invalid", 9900)
    call("stop --direct", 1)
    verify(True, "manual", False)
    endpoint("https", "127.0.0.1", 10809)
    call("stop --direct")
    endpoint("https", "localhost", 10809)
    assert "untouched" in call("start")
    verify(True, "none", False)
    setmode("manual")
    endpoint("https", "127.0.0.1", 10809)
    call("stop --direct")
    setmode("auto")
    call("start")
    verify(True, "auto", False)
    print("Auto, mixed, and edited proxy settings preserved.", flush=True)
    setmode("manual")
    (d / "deny-stop-xray").touch()
    call("stop --direct", 1)
    verify(True, "manual", False)
    (d / "deny-stop-xray").unlink()
    (d / "deny-none").touch()
    call("stop --direct", 1)
    verify(True, "manual", False)
    (d / "xray-watchdog").write_text("inactive")
    call("stop --direct", 1)
    verify(True, "manual", False)
    assert getmode() == "manual"
    (d / "deny-none").unlink()
    call("start")
    verify(True, "manual", False)
    print("Denied stop or GNOME write restores service state.", flush=True)
    call("stop --direct")
    (d / "deny-start-xray-watchdog").touch()
    call("start", 1)
    verify(False, "none", True)
    (d / "deny-start-xray-watchdog").unlink()
    (d / "deny-manual").touch()
    assert "Retry watchdog start" in call("start", 1)
    verify(True, "none", True)
    (d / "deny-manual").unlink()
    call("start")
    verify(True, "manual", False)
    assert baseline == gs("list-recursively", schema)
    print(
        "Failed start or settings restore keeps retry state. Subsequent start restores exact profile.",
        flush=True,
    )
