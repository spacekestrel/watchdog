# SPDX-License-Identifier: MPL-2.0
"""Pseudo-terminal integration check using a temporary catalog and simulated Xray."""

import os
import pty
import select
import subprocess
import sys
import tempfile
import termios
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]


def sandbox_session(audit):
    import json
    from unittest.mock import patch

    import policy2 as policy
    import tui3
    from tests.test_tui import Dashboard

    case = Dashboard()
    case.setUp()
    sys.stdout = sys.__stdout__
    cli = case.cli
    wd = case.wd
    for i in range(5, 11):
        path = case.dir / f"main--{i:02d}_mock.json"
        data = json.loads(Path(case.paths[1]).read_bytes())
        data["remarks"] = f"test {i}"
        path.write_text(json.dumps(data))
        case.paths.append(str(path))

    def record(line):
        with audit.open("a") as out:
            out.write(line + "\n")

    def fake(wd, path, args, source):
        i = case.paths.index(path)
        record("probe")
        time.sleep(0.075)
        if i == 3:
            return dict(ok=False, reason="TLS error")
        return dict(
            ok=True,
            country="PL",
            id=policy.fingerprint(path),
            ms=80,
            speed=50 if i == 5 else 1,
            reason="ok",
        )

    def auth():
        attr = termios.tcgetattr(sys.stdin.fileno())
        assert attr[3] & termios.ICANON and attr[3] & termios.ECHO
        record("auth")
        return True

    def deploy(path, country, identity):
        assert identity == policy.fingerprint(path)
        record("deploy " + str(case.paths.index(path)))
        wd.STATE_FILE.write_text(json.dumps(dict(config=path, country="PL", at=time.time())))
        wd.last_config.return_value = path
        return subprocess.CompletedProcess([], 0, "", "")

    cli.update(ready_to_commit=auth, deploy=deploy, isolated=fake)
    try:
        with (
            patch.object(
                tui3.Terminal, "service", side_effect=AssertionError("unexpected service change")
            ),
            cli["cancel"].handle(),
        ):
            return tui3.run(cli)
    finally:
        case.doCleanups()


def run():
    with tempfile.TemporaryDirectory() as td:
        audit = Path(td) / "test.log"
        master, slave = pty.openpty()
        termios.tcsetwinsize(slave, (24, 80))
        attr = termios.tcgetattr(slave)
        p = subprocess.Popen(
            [sys.executable, "-B", __file__, "--fixture", str(audit)],
            cwd=ROOT,
            env=dict(os.environ, NO_COLOR="1", TERM="xterm-256color"),
            stdin=slave,
            stdout=slave,
            stderr=slave,
        )
        buf = b""

        def wait_for(text, limit=8):
            nonlocal buf
            deadline = time.monotonic() + limit
            while text.encode() not in buf:
                if select.select([master], [], [], 0.15)[0]:
                    buf += os.read(master, 65536)
                elif p.poll() is not None or time.monotonic() > deadline:
                    raise AssertionError((text, p.poll(), buf[-500:]))
            assert b"Traceback" not in buf
            seen, _, buf = buf.partition(text.encode())
            return seen

        def key(text):
            os.write(master, text.encode())

        try:
            wait_for("[H] Hop")
            termios.tcsetwinsize(slave, (53, 228))
            wait_for("STANDBY")
            wait_for("Score")
            wait_for("[Q] Quit")
            key("h7")
            wait_for("Choose a route")
            assert b"7 " in wait_for("Up to 448 MiB")
            termios.tcsetwinsize(slave, (16, 42))
            wait_for("448 MiB")
            termios.tcsetwinsize(slave, (24, 80))
            wait_for("Up to 448 MiB")
            key("\r")
            wait_for("BENCHMARK")
            wait_for("Connecting to")
            wait_for("Finished")
            wait_for("WINNER")
            wait_for("Such speed. Much wow.")
            assert audit.read_text().splitlines() == ["probe"] * 7 + ["auth", "deploy 5"]
            print("Seven probes, one correct winner and a cooked terminal for the commit gate")
            key("\rh")
            wait_for("Choose a route")
            assert b"7 " in wait_for("Up to 448 MiB")
            key("2t")
            wait_for("Preview complete")
            assert audit.read_text().splitlines() == ["probe"] * 7 + [
                "auth",
                "deploy 5",
                "probe",
                "probe",
            ]
            print("Remembered count and preview without the commit gate")
            key("\rh7t")
            wait_for("Testing…")
            key("\x1b")
            wait_for("Cancelled")
            key("\r2")
            wait_for("SERVERS")
            termios.tcsetwinsize(slave, (18, 52))
            wait_for("marked")
            key("4")
            wait_for("PREFERENCES")
            wait_for("‹ Cheems ›")
            wait_for("‹ Amber ›")
            key("t\x1b[C")
            wait_for("‹ Classic ›")
            key("\x1b[D")
            wait_for("‹ Amber ›")
            key("i\x1b[C")
            wait_for("‹ Fast Hop ›")
            key("\x1b[C")
            wait_for("‹ One Eye Open ›")
            key("\x1b[C")
            wait_for("‹ Unhinged ›")
            key("\x1b[C")
            wait_for("‹ Night Shift ›")
            key("4m\x1b[C")
            wait_for("‹ Unhinged ›")
            key("\x1b[C")
            wait_for("‹ Professional ›")
            key("\x1b[D")
            wait_for("‹ Unhinged ›")
            key("q")
            assert p.wait(timeout=4) == 0
            assert termios.tcgetattr(slave) == attr
            print("Preview cancellation, navigation, resize and terminal restoration passed")
        finally:
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=5)
            os.close(slave)
            os.close(master)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--fixture":
        sys.exit(sandbox_session(Path(sys.argv[2])))
    run()
