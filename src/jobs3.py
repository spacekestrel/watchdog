# SPDX-License-Identifier: MPL-2.0
"""Run dashboard jobs outside the drawing loop, using the existing Watchdog commands."""

import argparse
import contextlib
import ctypes
import io
import json
import os
import re
import signal
import sqlite3
import stat
import subprocess
import sys
import time
from multiprocessing import Pipe
from pathlib import Path

import console2 as ui
import policy2 as policy
import records2 as rec

LIB = Path(__file__).resolve().parent


class Channel:
    """Two private one-way pipes, carrying only framed UTF-8 bytes."""

    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer

    @classmethod
    def pair(cls):
        left, right = Pipe(False)
        other_left, other_right = Pipe(False)
        return cls(left, other_right), cls(other_left, right)

    def send(self, data):
        self.writer.send_bytes(data)

    def recv(self, limit):
        try:
            return self.reader.recv_bytes(limit)
        except EOFError:
            return b""

    def fileno(self):
        return self.reader.fileno()

    def close(self):
        self.reader.close()
        self.writer.close()


def send(sock, kind, **data):
    sock.send(json.dumps(dict(kind=kind, **data), ensure_ascii=False).encode())


def prior_failures(result, before):
    """Count previous checks of this exact profile, excluding duplicate survey imports."""
    if not result.get("id"):
        return 0
    try:
        with rec.db() as c:
            rows = c.execute(
                "SELECT ok FROM trials WHERE server=? AND at<? AND source!='survey' ORDER BY at DESC LIMIT 3",
                (result["id"], before),
            ).fetchall()
    except (OSError, sqlite3.Error):
        return 0
    return next((i for i, r in enumerate(rows) if r[0]), len(rows))


def execute(cli, channel, action, options):
    """Only allow measurements and display labels onto the UI socket."""

    started = time.time()

    def progress(kind, **fields):
        nonlocal started
        if kind == "start":
            started = time.time()
        if kind == "result":
            result = fields["result"]
            fields["result"] = {
                key: result.get(key) for key in ("ok", "ms", "speed", "country", "reason")
            }
            fields["result"]["prior_failures"] = prior_failures(result, started)
        send(channel, kind, **fields)
        if kind == "authorize":
            # The UI must acknowledge entry into the non-cancellable commit phase.
            if channel.recv(1) != b"y":
                raise KeyboardInterrupt

    err = io.StringIO()
    out = io.StringIO()
    cli["INTERACTIVE"] = cli["USE_COLOR"] = False
    cli["notice"] = lambda message: print(message, file=err)
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        if action == "add":
            import onboard

            def choose():
                send(channel, "review")
                return channel.recv(8)

            try:
                return onboard.dashboard_import(
                    options,
                    lambda kind, **fields: send(channel, kind, **fields),
                    choose,
                    cli["cancel"].protect,
                )
            except ValueError as exc:
                # The parser never relays raw exceptions for private fields.
                if type(exc) is ValueError and str(exc).startswith(
                    (
                        "Paste ",
                        "Line ",
                        "Bare address",
                        "Duplicate detected",
                        "Already saved",
                        "Use a short",
                        "Use #labels",
                        "No working",
                        "Provider limit",
                        "Too many profiles",
                        "Restart Watchdog",
                        "Upgrade Watchdog",
                        "Country rules",
                        "Xray rejected",
                        "Selection or profiles",
                    )
                ):
                    return 1, str(exc)
                return 1, "Check the proxy and saved provider settings."
            except (OSError, subprocess.SubprocessError):
                return 1, "Could not save · check storage and try again"
        if action in ("hop", "sniff"):
            args = argparse.Namespace(
                command=action, dry=False, verbose=False, progress=progress, **options
            )
            with cli["command_lock"](args):
                rc = cli["cmd_switch"](args) if action == "hop" else cli["cmd_sniff"](args)
            # Errors are shown as brief reasons, never raw Xray output.
            reason = err.getvalue().strip().splitlines()
            return rc, reason[0] if reason else ""
        if action == "ping":
            wd = cli["load_watchdog"]()
            if wd.foreign_port_owner():
                return 1, "Another application owns the proxy port."
            if not wd.probe():
                return 1, "Tunnel check failed" if wd.network_ready() else wd.network_issue
            _, country = wd.exit_info()
            if country in wd.BLOCKED_COUNTRIES:
                return 1, "Blocked exit · " + country
            return 0, f"{wd.latency} ms  ·  Exit {country or 'unverified'}"
        if action == "doctor":
            wd = cli["load_watchdog"]()
            ui.diagnostics(wd, argparse.Namespace(command="report", days=7))
            send(channel, "report", text=out.getvalue())
            return 0, ""
        if action in ("refresh", "dry", "rollback"):
            flags = {"refresh": [], "dry": ["--dry"], "rollback": ["--rollback"]}[action]
            cmd = [sys.executable, "-IB", str(LIB / "xray-refresh.py"), *flags]
            result = subprocess.run(cmd, capture_output=True, text=True)
            send(channel, "output", text=(result.stdout + result.stderr).strip())
            return result.returncode, "Refresh failed" if result.returncode else "Done"
    raise ValueError("Invalid job")


def worker(cli, channel, parent, action, options, mask):
    # The login observer and the system daemon stay entirely outside this process.
    try:
        if (
            ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGTERM, 0, 0, 0)
            or os.getppid() != parent
        ):
            return
        signal.pthread_sigmask(signal.SIG_SETMASK, mask)
        rc, message = execute(cli, channel, action, options)
    except KeyboardInterrupt:
        rc, message = 130, cli["cancel"].outcome or "Cancelled"
    except SystemExit as exc:
        rc, message = 1, str(exc.code).split("\n")[0]
    except Exception as exc:
        rc, message = 1, f"{type(exc).__name__} · check Watchdog diagnostics"
    with contextlib.suppress(OSError):
        send(channel, "done", rc=rc, message=message)


class Job:
    """One foreground operation. The launcher is single-threaded when it forks."""

    def __init__(self, cli, action, options):
        self.started = time.monotonic()
        self.action = action
        self.options = options
        self.cancelled = False
        self.authorized = False
        self.sock, child = Channel.pair()
        parent = os.getpid()
        mask = signal.pthread_sigmask(signal.SIG_BLOCK, cli["CANCEL_SIGNALS"])
        try:
            self.pid = os.fork()
            if not self.pid:
                try:
                    self.sock.close()
                    worker(cli, child, parent, action, options, mask)
                finally:
                    os._exit(0)
        finally:
            child.close()
            signal.pthread_sigmask(signal.SIG_SETMASK, mask)

    def recv(self):
        data = self.sock.recv(262144)
        return json.loads(data) if data else dict(kind="done", rc=1, message="Job interrupted")

    def cancel(self):
        if not self.cancelled:
            self.cancelled = True
            with contextlib.suppress(ProcessLookupError):
                os.kill(self.pid, signal.SIGTERM)

    def finish(self):
        # Close our endpoints first. An exiting reader must not leave the child
        # waiting for the UI to confirm the commit phase.
        self.sock.close()
        with contextlib.suppress(ChildProcessError):
            os.waitpid(self.pid, 0)


# Gtk provides the clipboard on this GNOME installation. Keep ownership after
# the TUI exits if the compositor has no clipboard manager of its own.
GTK_COPY = """
import sys,gi
gi.require_version("Gtk","3.0")
from gi.repository import Gtk,Gdk,GLib
if not Gtk.init_check()[0]:
    sys.exit(1)
clip=Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
clip.set_text(sys.stdin.read(),-1)
clip.store()
if not clip.wait_is_text_available():
    sys.exit(1)
print("ready",flush=True)
while Gtk.events_pending():Gtk.main_iteration_do(False)
clip.connect("owner-change",lambda *a: Gtk.main_quit())
GLib.timeout_add_seconds(300,Gtk.main_quit)
Gtk.main()
"""


def copy_report(text):
    """Only called on an explicit C keypress in the sanitized report view."""
    import select
    import shutil

    for name, args in [
        ("wl-copy", []),
        ("xclip", ["-selection", "clipboard"]),
        ("xsel", ["--clipboard", "--input"]),
    ]:
        path = shutil.which(name)
        if path:
            try:
                result = subprocess.run(
                    [path, *args],
                    input=text,
                    text=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=3,
                )
                if result.returncode == 0:
                    return "Report copied"
            except (OSError, subprocess.TimeoutExpired):
                pass
    try:
        proc = subprocess.Popen(
            [sys.executable, "-IB", "-c", GTK_COPY],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            text=True,
        )
        proc.stdin.write(text)
        proc.stdin.close()
        if select.select([proc.stdout], [], [], 3)[0] and proc.stdout.readline().strip() == "ready":
            proc.stdout.close()
            return "Report copied"
        proc.terminate()
        proc.wait(timeout=1)
    except (OSError, subprocess.TimeoutExpired):
        pass
    policy.write(policy.STORE / "report.txt", text)
    return (
        "Clipboard unavailable · saved ~/snap/watchdog/common/watchdog/state/report.txt"
        if policy.SNAPPED
        else "Clipboard unavailable · saved ~/.local/share/watchdog-desktop/state/report.txt"
    )


def inbox_text(filename):
    """Only direct, regular, owned files in the opt-in Watchdog inbox."""
    import onboard

    if not re.fullmatch(onboard.AI_FILENAME, filename):
        raise ValueError("Invalid basename")
    with contextlib.ExitStack() as stack:
        parent = None
        for part in (policy.HOME, "Downloads", "Watchdog", filename):
            directory = part != filename
            mode = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            fd = os.open(part, mode | (os.O_DIRECTORY if directory else 0), dir_fd=parent)
            stack.callback(os.close, fd)
            info = os.fstat(fd)
            if info.st_uid != os.getuid() or info.st_mode & (
                0o077 if part == "Watchdog" else 0o002
            ):
                raise ValueError("Use a privately owned folder and file")
            parent = fd
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Expected a single regular file")
        with os.fdopen(fd, "rb", closefd=False) as file:
            data = file.read((4 << 20) + 1)
        if len(data) > 4 << 20:
            raise ValueError("File too large")
        return data.decode("utf-8-sig")


def machine_import(cli, options):
    import onboard

    try:
        text = inbox_text(options.get("filename", "proxies.txt"))
    except (ValueError, OSError):
        return dict(error="inbox_unavailable")
    totals = dict(
        tested=0, passed=0, failed=0, saved=0, duplicates=0, metered=options.get("metered", True)
    )

    def observe(kind, **data):
        if kind == "plan":
            totals["duplicates"] = data["skipped"]
        elif kind == "checked":
            totals["tested"] += 1
            totals["passed" if data["ok"] else "failed"] += 1
        elif kind == "saved":
            totals["saved"] = data["count"]

    try:
        result, _ = onboard.dashboard_import(
            dict(
                text=text,
                default_type=options.get("protocol"),
                metered=totals["metered"],
                allow_existing=True,
            ),
            observe,
            lambda: b"s",
            cli["cancel"].protect,
            allow_sample=False,
        )
    except ValueError as exc:
        if str(exc).startswith("Bare address"):
            return dict(error="protocol_required")
        line = re.fullmatch(r"Line ([0-9]+) · check protocol, login and port", str(exc))
        if line:
            return dict(error="invalid_proxy", line=int(line[1]))
        return dict(error="import_rejected")
    if result:
        totals["error"] = "no_working_proxies"
    return totals


def machine_race(cli, name, options):
    """Reuse the manual hop transaction, pinning the exact eligible profiles."""
    country = options.get("country")
    server_id = options.get("server_id")
    speed = options.get("fastest", False)
    wd = cli["load_watchdog"]()
    opts = policy.settings(strict=True)
    if country in opts["preferences"]["blocked_countries"]:
        return dict(error="blocked_country")
    with rec.db() as c:
        rows = rec.ranking(c, wd, opts, "fast" if speed else None)
    if server_id:
        rows = [r for r in rows if r["id"] == server_id]
    order = cli["race_order"](rows, wd.last_config(), country, benchmark=True)
    ids = {r["path"]: r["id"] for r in rows}
    picks = {path: ids[path] for path in order[: options.get("count", 3)]}
    if not picks:
        return dict(error="no_eligible_alternative")
    result = dict(tests=[], switched=False)

    def progress(kind, **data):
        if kind == "result":
            r = data["result"]
            cc = rec.exit_code(r.get("country"))
            result["tests"].append(
                dict(
                    server_id=ids[order[data["index"]]],
                    passed=bool(r["ok"]),
                    eligible=bool(
                        r["ok"] and (not country or country == cc) and (not speed or r.get("speed"))
                    ),
                    country=cc,
                    latency_ms=rec.metric(r.get("ms")),
                    mbps=rec.metric(r.get("speed")),
                )
            )
        elif kind == "winner":
            result["winner_id"] = ids[order[data["index"]]]
        elif kind == "connected":
            result.update(switched=True, country=rec.exit_code(data.get("country")))

    args = argparse.Namespace(
        command="hop",
        best=len(picks) if speed else 0,
        preview=name == "test",
        check_all=name == "test",
        country=country,
        fast=speed,
        stable=False,
        verbose=False,
        dry=False,
        picks=picks,
        progress=progress,
    )
    if cli["cmd_switch"](args):
        result["error"] = "switch_failed" if "winner_id" in result else "no_passing_alternative"
    return result


def machine_action(cli, name, options):
    with cli["change_lock"]():
        if name == "import":
            return machine_import(cli, options)
        return machine_race(cli, name, options)
