# SPDX-License-Identifier: MPL-2.0
"""One private process supervisor per Linux user. No system service or PID files."""

import asyncio
import base64
import contextlib
import fcntl
import functools
import hmac
import ipaddress
import json
import os
import re
import signal
import socket
import ssl
import struct
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
import policy2 as policy

ACTIVE = policy.STORE / "active.json"
CONTROL = policy.STORE / "control.sock"
# Keep the original socket keys so older dashboards and supervisors can
# communicate across an update. "xray" is the managed proxy slot.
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
    state = request("status")
    if state.get("xray-watchdog") == "active":
        # A monitor can be upgraded independently of the long-running supervisor.
        # Its exclusive lock disappears on exit, even after a crash. A stale
        # file or a concurrent reader must never advertise group support.
        with contextlib.suppress(OSError):
            with (policy.STORE / "server-groups.lock").open("rb") as marker:
                try:
                    fcntl.flock(marker, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    state["server_groups"] = True
    return state


def active_engine():
    state = status()
    if state.get("xray") == "active":
        # Old supervisors only ever ran Xray.
        return "Built-in" if state.get("engine") == "Built-in" else "Xray"
    return None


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
    if needs_xray(json.loads(policy.limited(ACTIVE, 1 << 20))) and not os.access(
        policy.XRAY, os.X_OK
    ):
        raise OSError(policy.XRAY_HELP)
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
    raise OSError("Could not start the private proxy. Check the ports and active profile.")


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


# Keep the worker in the runtime module. Older signed updaters extract only
# the original file manifest. Trials and live traffic must use the same code.
def needs_xray(cfg):
    return cfg["outbounds"][0]["protocol"] == "vless"


def proxy_command(cfg, path=None):
    if needs_xray(cfg):
        args = ["-config", path] if path else ["-format", "json", "-config", "stdin:"]
        return [policy.XRAY, "run", *args]
    return [sys.executable, "-IB", str(LIB / "runtime.py"), "--forward", str(path or "-")]


def validate_profile(cfg, *, binary=None):
    if not needs_xray(cfg):
        Forwarder(cfg)
        return
    try:
        subprocess.run(
            [binary or policy.XRAY, "run", "-test", "-format", "json", "-config", "stdin:"],
            input=json.dumps(cfg).encode(),
            check=True,
            timeout=12,
            capture_output=True,
        )
    except (FileNotFoundError, PermissionError):
        raise ValueError(policy.XRAY_HELP) from None
    except subprocess.CalledProcessError:
        raise ValueError("Xray rejected a profile") from None


def credentials(account):
    if "user" not in account and "pass" not in account:
        return None
    pair = account.get("user"), account.get("pass")
    if not all(isinstance(s, str) and s and s.isprintable() for s in pair):
        raise ValueError("Invalid proxy login")
    return tuple(s.encode() for s in pair)


def basic(pair):
    return b"Basic " + base64.b64encode(b":".join(pair))


def sized(data):
    if not 0 < len(data) <= 255:
        raise ValueError("Invalid SOCKS5 field")
    return bytes([len(data)]) + data


def socks_target(host, port):
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        address = b"\x03" + sized(host.encode("ascii"))
    else:
        address = (b"\x01" if ip.version == 4 else b"\x04") + ip.packed
    return address + struct.pack("!H", port)


async def read_sized(reader):
    return await reader.readexactly((await reader.readexactly(1))[0])


async def read_target(reader):
    kind = await reader.readexactly(1)
    if kind == b"\x03":
        host = (await read_sized(reader)).decode("ascii")
    elif kind in (b"\x01", b"\x04"):
        raw = await reader.readexactly(4 if kind == b"\x01" else 16)
        host = str(ipaddress.ip_address(raw))
    else:
        raise ValueError("Invalid address type")
    port = int.from_bytes(await reader.readexactly(2), "big")
    return host, port


async def socks_client(reader, writer, auth):
    if await reader.readexactly(1) != b"\x05":
        raise ValueError
    method = b"\x02" if auth else b"\x00"
    if method not in await read_sized(reader):
        writer.write(b"\x05\xff")
        return
    writer.write(b"\x05" + method)
    if auth:
        if await reader.readexactly(1) != b"\x01":
            raise ValueError
        login = sized(await read_sized(reader)) + sized(await read_sized(reader))
        if not hmac.compare_digest(login, sized(auth[0]) + sized(auth[1])):
            writer.write(b"\x01\x01")
            return
        writer.write(b"\x01\x00")
    if await reader.readexactly(3) != b"\x05\x01\x00":
        writer.write(b"\x05\x07" + SOCKS_BOUND)
        return
    host, port = await read_target(reader)
    if not port:
        raise ValueError
    return policy.proxy_host(host), port, None


SOCKS_BOUND = b"\x00\x01" + bytes(6)


async def socks_connect(reader, writer, auth, host, port):
    method = b"\x02" if auth else b"\x00"
    writer.write(b"\x05\x01" + method)
    if await reader.readexactly(2) != b"\x05" + method:
        raise OSError
    if auth:
        writer.write(b"\x01" + sized(auth[0]) + sized(auth[1]))
        if await reader.readexactly(2) != b"\x01\x00":
            raise OSError
    writer.write(b"\x05\x01\x00" + socks_target(host, port))
    if await reader.readexactly(3) != b"\x05\x00\x00":
        raise OSError
    await read_target(reader)


async def headers(reader):
    block = await reader.readuntil(b"\r\n\r\n")
    lines = block[:-4].split(b"\r\n")
    if len(lines) > 101 or any(b"\r" in s or b"\n" in s or b"\0" in s for s in lines):
        raise ValueError
    return lines


def authority(host, port):
    return (f"[{host}]:{port}" if ":" in host else f"{host}:{port}").encode("ascii")


async def http_client(reader, writer, auth):
    first, *lines = await headers(reader)
    method, target, version = first.split(b" ")
    if version not in (b"HTTP/1.0", b"HTTP/1.1") or not method.isalpha():
        raise ValueError
    fields = {}
    for line in lines:
        key, sep, val = line.partition(b":")
        if not sep or not re.fullmatch(rb"[!#$%&'*+.^_`|~0-9a-zA-Z-]+", key):
            raise ValueError
        fields.setdefault(key.lower(), []).append(val.strip(b" \t"))
    login = fields.pop(b"proxy-authorization", [])
    if auth and (len(login) != 1 or not hmac.compare_digest(login[0], basic(auth))):
        writer.write(
            b'HTTP/1.1 407 Proxy Authentication Required\r\nProxy-Authenticate: Basic realm="Watchdog"\r\nConnection: close\r\nContent-Length: 0\r\n\r\n'
        )
        return
    if not target or any(b < 33 or b > 126 for b in target):
        raise ValueError
    tunnel = method == b"CONNECT"
    url = urlsplit((b"//" if tunnel else b"") + target)
    if not url.hostname or url.username is not None or url.fragment or url.port == 0:
        raise ValueError
    host = policy.proxy_host(url.hostname.decode("ascii"))
    if tunnel:
        if not url.port or url.path or url.query:
            raise ValueError
        return host, url.port, None
    if url.scheme != b"http":
        raise ValueError
    # Forward one absolute-form HTTP request per connection. Never pass a
    # client's Proxy-Authorization header or a pipelined second request on.
    port = url.port or 80
    path = (url.path or b"/") + (b"?" + url.query if url.query else b"")
    lengths = fields.get(b"content-length", [])
    transfer = fields.get(b"transfer-encoding", [])
    if transfer:
        if lengths or len(transfer) != 1 or transfer[0].lower() != b"chunked":
            raise ValueError
        size = None
    elif lengths:
        if len(lengths) != 1 or not re.fullmatch(rb"[0-9]{1,18}", lengths[0]):
            raise ValueError
        size = int(lengths[0])
    else:
        size = 0
    for name in (b"host", b"connection", b"proxy-connection", b"keep-alive", b"upgrade", b"te"):
        fields.pop(name, None)
    destination = authority(host, port)
    if port == 80:
        destination = destination[:-3]
    data = b"Host: " + destination + b"\r\nConnection: close\r\n"
    data += b"".join(k + b": " + v + b"\r\n" for k, values in fields.items() for v in values)
    return host, port, (method, destination, path, data, size)


async def http_connect(reader, writer, auth, host, port):
    addr = authority(host, port)
    writer.write(b"CONNECT " + addr + b" HTTP/1.1\r\nHost: " + addr + b"\r\n")
    if auth:
        writer.write(b"Proxy-Authorization: " + basic(auth) + b"\r\n")
    writer.write(b"\r\n")
    response = (await headers(reader))[0]
    if not re.fullmatch(rb"HTTP/1\.[01] 2[0-9]{2}(?: .*)?", response):
        raise OSError


class Forwarder:
    """TCP only. The upstream proxy is the sole outbound socket destination."""

    def __init__(self, cfg):
        out = cfg["outbounds"][0]
        self.mode = policy.outbound_mode(out)
        if self.mode not in ("http", "https", "socks5"):
            raise ValueError("Unsupported proxy")
        endpoint = out["settings"]
        self.host = policy.proxy_host(endpoint["address"])
        self.port = endpoint["port"]
        self.auth = credentials(endpoint)
        if type(self.port) is not int or not 1 <= self.port <= 65535:
            raise ValueError("Invalid proxy port")
        if self.auth:
            if self.mode == "socks5":
                for field in self.auth:
                    sized(field)
            elif b":" in self.auth[0]:
                raise ValueError("Invalid HTTP proxy login")
        self.listeners = []
        for entry in cfg["inbounds"]:
            tag = entry["tag"]
            host, port = entry["listen"], entry["port"]
            accounts = entry["settings"].get("accounts", [])
            auth = credentials(accounts[0]) if accounts else None
            expected = {
                "socks": "socks",
                "http": "http",
                "metrics_in": "dokodemo-door",
                "trial": "http",
                "share-socks": "socks",
                "share-http": "http",
            }
            if (
                tag not in expected
                or entry["protocol"] != expected[tag]
                or type(port) is not int
                or not 1 <= port <= 65535
                or len(accounts) > 1
                or (accounts and not auth)
                or (tag.startswith("share-") and (not auth or host not in ("0.0.0.0", "127.0.0.1")))
                or (not tag.startswith("share-") and host != "127.0.0.1")
                or (tag == "trial" and not auth)
            ):
                raise ValueError("Invalid local listener")
            self.listeners.append((host, port, entry["protocol"], auth))
        if not self.listeners or len({p for _, p, _, _ in self.listeners}) != len(self.listeners):
            raise ValueError("Missing or duplicate listener")
        self.stats = {"downlink": 0, "uplink": 0}
        self.clients = 0
        self.tls = None

    async def serve(self):
        if self.mode == "https":
            self.tls = ssl.create_default_context()
            self.tls.hostname_checks_common_name = False
            self.tls.set_alpn_protocols(["http/1.1"])
        async with contextlib.AsyncExitStack() as stack:
            servers = []
            for host, port, protocol, auth in self.listeners:
                callback = functools.partial(self.handle, protocol, auth)
                server = await asyncio.start_server(
                    callback, host, port, limit=32768, start_serving=False
                )
                servers.append(await stack.enter_async_context(server))
            for server in servers:
                await server.start_serving()
            await asyncio.Future()

    async def handle(self, protocol, auth, reader, writer):
        if self.clients >= 512:
            writer.close()
            return
        self.clients += 1
        upstream = None
        socks = protocol == "socks"
        failure = None
        try:
            async with asyncio.timeout(12):
                if protocol == "dokodemo-door":
                    if (await headers(reader))[0] in (
                        b"GET /debug/vars HTTP/1.1",
                        b"GET /debug/vars HTTP/1.0",
                    ):
                        data = json.dumps({"stats": {"outbound": {"proxy": self.stats}}}).encode()
                        writer.write(
                            b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Type: application/json\r\nContent-Length: "
                            + str(len(data)).encode()
                            + b"\r\n\r\n"
                            + data
                        )
                    return
                request = await (socks_client if socks else http_client)(reader, writer, auth)
                if request is None:
                    return
                host, port, plain = request
                failure = (
                    b"\x05\x01" + SOCKS_BOUND
                    if socks
                    else b"HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
                )
                remote, upstream = await asyncio.open_connection(
                    self.host, self.port, ssl=self.tls, limit=32768
                )
                if self.mode == "socks5":
                    await socks_connect(remote, upstream, self.auth, host, port)
                elif not plain:
                    await http_connect(remote, upstream, self.auth, host, port)
                if plain:
                    method, destination, path, fields, size = plain
                    if self.mode != "socks5":
                        path = b"http://" + destination + path
                        if self.auth:
                            fields += b"Proxy-Authorization: " + basic(self.auth) + b"\r\n"
                    head = method + b" " + path + b" HTTP/1.1\r\n" + fields + b"\r\n"
                    upstream.write(head)
                    self.stats["uplink"] += len(head)
                else:
                    writer.write(
                        b"\x05\x00" + SOCKS_BOUND
                        if socks
                        else b"HTTP/1.1 200 Connection established\r\n\r\n"
                    )
                failure = None
            await self.relay(reader, writer, remote, upstream, plain)
        except (OSError, EOFError, ValueError, asyncio.LimitOverrunError):
            if failure and not writer.is_closing():
                writer.write(failure)
        finally:
            self.clients -= 1
            if upstream:
                upstream.close()
            writer.close()

    async def relay(self, reader, writer, remote, upstream, plain):
        # One idle deadline shared by both directions, including one-way downloads.
        async with asyncio.timeout(300) as idle:
            loop = asyncio.get_running_loop()

            async def send(dest, data, key):
                dest.write(data)
                await dest.drain()
                self.stats[key] += len(data)
                idle.reschedule(loop.time() + 300)

            async def pump(src, dest, key, size=None):
                while size is None or size:
                    chunk = await src.read(65536 if size is None else min(65536, size))
                    if not chunk:
                        if size is not None:
                            raise EOFError
                        if dest.can_write_eof():
                            dest.write_eof()
                        return
                    await send(dest, chunk, key)
                    if size is not None:
                        size -= len(chunk)

            async def upload():
                if not plain:
                    return await pump(reader, upstream, "uplink")
                size = plain[-1]
                if size is not None:
                    return await pump(reader, upstream, "uplink", size)
                while True:
                    line = await reader.readuntil(b"\r\n")
                    if not re.fullmatch(rb"[0-9a-fA-F]{1,16}\r\n", line):
                        raise ValueError
                    size = int(line, 16)
                    await send(upstream, line, "uplink")
                    await pump(reader, upstream, "uplink", size)
                    if await reader.readexactly(2) != b"\r\n":
                        raise ValueError
                    await send(upstream, b"\r\n", "uplink")
                    if not size:
                        return

            up = asyncio.create_task(upload())
            down = asyncio.create_task(pump(remote, writer, "downlink"))
            try:
                done, _ = await asyncio.wait((up, down), return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
                if down not in done:
                    await down
            finally:
                for task in (up, down):
                    task.cancel()
                await asyncio.gather(up, down, return_exceptions=True)


class Supervisor:
    def __init__(self):
        self.children = {}
        self.closing = False
        self.since = time.time()
        self.next_check = {}
        self.instance = None
        self.engine = None

    def live(self, name):
        child = self.children.get(name)
        return child is not None and child.poll() is None

    def state(self):
        return {
            "xray": "active" if self.live("xray") else "inactive",
            "xray-watchdog": "active" if self.live("monitor") else "inactive",
            "pid": self.children["xray"].pid if self.live("xray") else None,
            "instance": self.instance,
            "engine": self.engine,
            "since": self.since,
            "version": LIB.name,
            "manual_switching": True,
        }

    def restart(self):
        terminate(self.children.get("xray"))
        if not ports_free():
            return False
        try:
            cfg = json.loads(policy.limited(ACTIVE, 1 << 20))
            self.engine = "Xray" if needs_xray(cfg) else "Built-in"
            proc = self.children["xray"] = spawn(*proxy_command(cfg, ACTIVE))
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            return False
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
            if policy.SNAPPED and name == "update":
                continue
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
    if sys.argv[1:2] == ["--forward"]:
        data = (
            sys.stdin.buffer.read(1 << 20)
            if sys.argv[2] == "-"
            else policy.limited(sys.argv[2], 1 << 20)
        )
        asyncio.run(Forwarder(json.loads(data)).serve())
    else:
        sys.exit(Supervisor().serve())
