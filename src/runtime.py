# SPDX-License-Identifier: MPL-2.0
"""One private process supervisor per Linux user. No system service or PID files."""

import contextlib
import fcntl
import json
import os
import signal
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
import policy2 as policy

ACTIVE = policy.STORE / "active.json"
CONTROL = policy.STORE / "control.sock"
UNITS = ("xray", "xray-watchdog")


@contextlib.contextmanager
def lock(name, nonblocking=False):
    with (policy.STORE / name).open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0))
        yield


def ports_free(ports=None):
    """Check all three listeners without sending any traffic to other proxies."""
    try:
        with contextlib.ExitStack() as stack:
            for port in ports or policy.ports():
                sock = stack.enter_context(socket.socket())
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind(("127.0.0.1", port))
                sock.listen(1)
        return True
    except OSError:
        return False


@contextlib.contextmanager
def address():
    # Keep sockaddr_un short even when the user's home path exceeds 108 bytes.
    fd = os.open(CONTROL.parent, os.O_DIRECTORY | os.O_RDONLY)
    try:
        yield f"/proc/self/fd/{fd}/{CONTROL.name}"
    finally:
        os.close(fd)


def same_user(sock):
    creds = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
    return struct.unpack("3i", creds)[1] == os.getuid()


def request(command):
    try:
        with address() as path, socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as client:
            client.settimeout(2 if command == "status" else 25)
            client.connect(path)
            if not same_user(client):
                raise PermissionError("Unexpected control socket owner")
            client.sendall(command.encode())
            return json.loads(client.recv(4096))
    except (FileNotFoundError, ConnectionRefusedError):
        return dict.fromkeys(UNITS, "inactive")
    except (OSError, ValueError):
        return dict.fromkeys(UNITS, "unknown")


def status():
    return request("status")


def live_state(observed, updated):
    """Do not show a cached success after stopping or restarting the supervisor."""
    if ACTIVE.is_file():
        services = status()
        if services.get("xray-watchdog") == "inactive":
            return "stopped"
        if services.get("xray") != "active":
            return "down" if services.get("xray") == "inactive" else "unknown"
        if updated < services.get("since", 0):
            return "pending"
    return observed


def start():
    state = status()
    if all(state.get(key) == "active" for key in UNITS):
        return
    if state.get("xray") != "inactive" or state.get("xray-watchdog") != "inactive":
        raise OSError("Supervisor already running. Check watchdog doctor or stop and start again.")
    if not ACTIVE.is_file():
        raise OSError("Run watchdog setup to select a working profile first.")
    if not ports_free():
        raise OSError("A local proxy port is in use. No existing program was stopped.")
    proc = subprocess.Popen(
        [sys.executable, "-IB", str(LIB / "runtime.py")],
        start_new_session=True,
        cwd=policy.ROOT,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(120):
        if proc.poll() is not None:
            break
        state = status()
        if all(state.get(key) == "active" for key in UNITS):
            return
        time.sleep(0.1)
    if proc.poll() is None:
        proc.terminate()
        proc.wait(timeout=12)
    raise OSError(
        "Could not start the private proxy. Check the Xray binary, ports and active profile."
    )


def stop():
    # A running switch may need the supervisor for rollback. Let it finish first.
    with lock("switch.lock"):
        if not request("stop").get("ok") and status().get("xray-watchdog") != "inactive":
            raise OSError("Could not stop the managed processes. No files removed.")
    for _ in range(50):
        try:
            with lock("supervisor.lock", True):
                return
        except BlockingIOError:
            time.sleep(0.1)
    raise OSError("Supervisor has not exited. No files removed.")


def spawn(*argv):
    return subprocess.Popen(
        ["setpriv", "--pdeathsig", "KILL", *map(str, argv)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def terminate(child):
    if child is None or child.poll() is not None:
        return
    child.terminate()
    try:
        child.wait(timeout=3)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait(timeout=3)


class Supervisor:
    def __init__(self):
        self.children = {}
        self.closing = False
        self.since = time.time()
        self.next_check = {}
        self.instance = None

    def live(self, name):
        child = self.children.get(name)
        return child is not None and child.poll() is None

    def state(self):
        return {
            "xray": "active" if self.live("xray") else "inactive",
            "xray-watchdog": "active" if self.live("monitor") else "inactive",
            "pid": self.children["xray"].pid if self.live("xray") else None,
            "instance": self.instance,
            "since": self.since,
            "version": LIB.name,
        }

    def restart(self):
        terminate(self.children.get("xray"))
        if not ports_free():
            return False
        proc = self.children["xray"] = spawn(policy.XRAY, "run", "-config", ACTIVE)
        self.instance = f"{proc.pid}-{time.time_ns()}"
        for _ in range(80):
            if proc.poll() is not None or self.closing:
                break
            try:
                for port in policy.ports():
                    socket.create_connection(("127.0.0.1", port), 0.1).close()
            except OSError:
                time.sleep(0.05)
            else:
                return proc.poll() is None
        terminate(proc)
        return False

    def maintain(self):
        now = time.time()
        for name, args in (
            ("monitor", [LIB / "xray-watchdog.py"]),
            ("observer", [LIB / "watchdog", "--observe"]),
        ):
            if not self.live(name) and now >= self.next_check.get(name, 0):
                self.children[name] = spawn(sys.executable, "-IB", *args)
                self.next_check[name] = now + 5
        for name, period, args in (
            ("refresh", 3600, [LIB / "xray-refresh.py"]),
            ("update", 86400, [policy.ROOT / "current" / "manage.py", "update", "--scheduled"]),
        ):
            if now < self.next_check.get(name, 0) or self.live(name):
                continue
            stamp = policy.STORE / (name + "-status.json")
            last = stamp.stat().st_mtime if stamp.exists() else 0
            if now - last >= period or last > now:
                self.children[name] = spawn(sys.executable, "-IB", *args)
                self.next_check[name] = now + period
            else:
                self.next_check[name] = last + period

    def close(self, *_):
        self.closing = True

    def serve(self):
        signal.signal(signal.SIGTERM, self.close)
        signal.signal(signal.SIGINT, self.close)
        with (
            lock("supervisor.lock", nonblocking=True),
            address() as path,
            socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as server,
        ):
            CONTROL.unlink(missing_ok=True)
            server.bind(path)
            server.listen(16)
            server.settimeout(0.5)
            try:
                # Restore a transaction interrupted by a logout before opening listeners.
                pending = policy.STORE / "pending.json"
                if pending.exists():
                    policy.write(ACTIVE, (policy.STORE / "previous.json").read_text())
                    policy.write(policy.STORE / "state.json", pending.read_text())
                    pending.unlink()
                if not self.restart():
                    return 1
                while not self.closing:
                    self.maintain()
                    try:
                        connection, _ = server.accept()
                    except TimeoutError:
                        continue
                    with connection:
                        if not same_user(connection):
                            continue
                        connection.settimeout(1)
                        try:
                            action = connection.recv(64)
                            if action == b"restart":
                                result = {"ok": self.restart()}
                            elif action == b"stop":
                                self.close()
                                self.shutdown()
                                result = {"ok": True}
                            else:
                                result = self.state()
                            connection.sendall(json.dumps(result).encode())
                        except (TimeoutError, BrokenPipeError, ConnectionResetError):
                            pass
            finally:
                self.shutdown()
                CONTROL.unlink(missing_ok=True)

    def shutdown(self):
        for proc in reversed(list(self.children.values())):
            terminate(proc)


if __name__ == "__main__":
    os.umask(0o077)
    if os.geteuid() == 0:
        sys.exit("Run Watchdog as your regular user.")
    sys.exit(Supervisor().serve())
