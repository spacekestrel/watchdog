# SPDX-License-Identifier: MPL-2.0
"""Drive the real Servers → Add proxy dialog on an isolated pseudo-terminal."""

import json
import os
import pty
import select
import subprocess
import termios
import time
from urllib.parse import urlsplit

from proxy_pool import listeners


def exercise(work, state, call, start_provider, url, env, server):
    endpoints, inbounds = listeners(work)
    service = start_provider("regular", inbounds)
    boot = state.parents[2] / "bin/watchdog"
    call("settings", "failover.standby_servers", "0")
    call("setup", "--name", "main", "--stdin", secret=url + "secret-one\n")
    master, slave = pty.openpty()
    termios.tcsetwinsize(slave, (26, 96))
    history = bytearray()
    position = 0
    before = (state / "active.json").read_bytes()

    def expect(word):
        nonlocal position
        deadline = time.monotonic() + 25
        while word.encode() not in history[position:]:
            assert proc.poll() is None and time.monotonic() < deadline, ("Stopped before", word)
            if select.select([master], [], [], 0.1)[0]:
                history.extend(os.read(master, 65536))
        position = history.find(word.encode(), position) + len(word.encode())

    def send(text):
        os.write(master, text.encode())

    def paste(text):
        assert not termios.tcgetattr(slave)[3] & termios.ECHO
        send("\x1b[200~" + text + "\x1b[201~")

    try:
        proc = subprocess.Popen(
            [boot],
            env=dict(env, TERM="xterm-256color"),
            cwd=work,
            stdin=slave,
            stdout=slave,
            stderr=slave,
            start_new_session=True,
        )
        try:
            expect("STANDBY")
            send("2a")
            expect("ADD PROXY")
            send("\t")
            expect("Username")
            socks = urlsplit(endpoints["SocksAuth"])
            send("127.0.0.1\t" + str(socks.port) + "\tprivate-user\tproxy-secret:@+\x1b[D\r")
            expect("Proxy working")
            expect("Save only")
            assert b"Mbit/s" in history, server.samples
            assert server.samples == 1
            send("\x1b")
            expect("nothing saved")
            assert not list((state / "library/profiles").glob("quick--*"))
            send("a")
            expect("ADD PROXY")
            uri = endpoints["SecureAuth"].split("#")[0]
            paste(uri)
            send("\x12\r")
            expect("Proxy working")
            expect("Save only")
            assert b"Exit  PT" in history
            send("\r")
            expect("Finished")
            expect("SELECTED")
            assert "quick--" in (state / "state.json").read_text()
            active = (state / "active.json").read_bytes()
            assert active != before and json.loads(active)["watchdogMetered"]
            assert "● VERIFIED" in call("status")
            assert server.samples == 1
            print(
                "Hidden credentials, cancel, speed sample, naming and metered HTTPS connect passed",
                flush=True,
            )
            send("\ra")
            expect("ADD PROXY")
            paste(uri + "#NewName")
            send("\r")
            expect("Already saved")
            paste(
                "\r\n".join(
                    [
                        uri,
                        endpoints["WebAuth"],
                        endpoints["SocksAuth"],
                        endpoints["WebAuth"],
                        endpoints["SecureAuth"].replace("proxy-secret", "wrong"),
                    ]
                )
            )
            send("\r")
            expect("Review proxies")
            expect("Save 2 passing")
            assert b"2 duplicates skipped" in history
            send("s")
            expect("Saved 2")
            assert server.samples == 1
            assert active == (state / "active.json").read_bytes()
            assert "3 profiles" in call("providers", "list")
            assert service.poll() is None
            assert all(
                value.encode() not in history
                for value in (
                    "private-user",
                    "proxy-secret",
                    "secret-one",
                    "Traceback",
                    "\x1b[?1049l",
                )
            )
            send("q")
            assert proc.wait(timeout=10) == 0
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    finally:
        os.close(master)
        os.close(slave)
    call("refresh")
    assert "3 profiles" in call("providers", "list")
    assert "Residential mode" in call("sniff", "--dry")
    call("uninstall", "--yes")
    print(
        "Bulk deduplication, bad login, save only, refresh and scan exclusions passed", flush=True
    )
