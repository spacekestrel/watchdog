# SPDX-License-Identifier: MPL-2.0
"""Single-use, authenticated, localhost-only Xray checks. No systemd changes."""

import base64
import concurrent.futures
import contextlib
import fcntl
import http.client
import ipaddress
import json
import os
import secrets
import socket
import ssl
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import policy2 as policy

TESTS = (
    "https://www.gstatic.com/generate_204",
    "https://cp.cloudflare.com/generate_204",
    "https://captive.apple.com/hotspot-detect.html",
)
XRAY = policy.XRAY


def reason(exc):
    if isinstance(exc, ssl.SSLError):
        return "TLS error"
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, socket.gaierror):
        return "DNS failure"
    return type(exc).__name__


class Client:
    def __init__(self, port, token):
        self.port = port
        self.auth = "Basic " + base64.b64encode(("test:" + token).encode()).decode()

    def get(self, url, seconds=0, limit=64 * 1024 * 1024):
        target = urlsplit(url)
        conn = http.client.HTTPSConnection("127.0.0.1", self.port, timeout=8)
        conn.set_tunnel(target.hostname, 443, headers={"Proxy-Authorization": self.auth})
        try:
            path = target.path + ("?" + target.query if target.query else "")
            start = time.monotonic()
            conn.request("GET", path, headers={"Connection": "close", "User-Agent": "Watchdog/2"})
            resp = conn.getresponse()
            if resp.status not in (200, 204):
                raise OSError("HTTP response")
            if seconds:
                n = 0
                while time.monotonic() - start < seconds and n < limit:
                    chunk = resp.read1(min(65536, limit - n))
                    if not chunk:
                        break
                    n += len(chunk)
                if not n:
                    raise OSError("empty response")
                return round(8 * n / 1e6 / max(0.001, time.monotonic() - start), 2)
            payload = resp.read(4096).decode("utf-8", "replace").strip()
            if url in TESTS:
                if url == TESTS[-1]:
                    if "<body>success</body>" not in payload.lower():
                        raise ValueError("unexpected page")
                elif resp.status != 204:
                    raise ValueError("expected empty response")
            return payload
        finally:
            conn.close()

    def test(self, url):
        start = time.monotonic()
        try:
            self.get(url)
            return round(1000 * (time.monotonic() - start)), None
        except Exception as e:
            return None, reason(e)

    def check(self, blocked, speed):
        with concurrent.futures.ThreadPoolExecutor(3) as executor:
            tests = list(executor.map(self.test, TESTS))
        lat = sorted(ms for ms, _ in tests if ms is not None)
        errors = [err for _, err in tests if err]
        details = [
            f"{urlsplit(url).hostname} · {err or str(ms) + ' ms'}"
            for url, (ms, err) in zip(TESTS, tests, strict=True)
        ]
        if len(lat) < 2:
            return dict(ok=False, reason=max(errors, key=errors.count), details=details)
        cc = None
        ip = None
        try:
            ip = str(ipaddress.ip_address(self.get("https://api.ipify.org")))
            # Query the same provider as the desktop with no inherited proxy.
            geo = http.client.HTTPSConnection("ipinfo.io", timeout=6)
            try:
                geo.request("GET", "/" + ip + "/json")
                r = geo.getresponse()
                if r.status == 200:
                    cc = json.loads(r.read(4096)).get("country")
            finally:
                geo.close()
            if not isinstance(cc, str) or not __import__("re").fullmatch("[A-Z]{2}", cc):
                cc = None
        except Exception as exc:
            details.append("Country unavailable · " + reason(exc))
        result = dict(
            ok=cc not in blocked,
            country=cc,
            ms=lat[1],
            ip=ip,
            details=details,
            reason="blocked exit" if cc in blocked else "ok" if cc else "unverified",
        )
        if speed and result["ok"]:
            try:
                if speed == "sample":
                    result["speed"] = self.get(
                        "https://speed.cloudflare.com/__down?bytes=1048576", 3, 1048576
                    )
                else:
                    result["speed"] = self.get(
                        "https://speed.cloudflare.com/__down?bytes=67108864", 6
                    )
            except Exception as e:
                result["reason"] = "speed test failed"
                details.append("Download · " + reason(e))
        return result


@contextlib.contextmanager
def sidecar(path, guard=contextlib.nullcontext):
    data = path if isinstance(path, dict) else json.loads(policy.limited(path, 1024 * 1024))
    out = data["outbounds"][0]
    if not policy.outbound_mode(out):
        raise ValueError("Unsupported outbound")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    password = secrets.token_urlsafe(24)
    cfg = dict(
        log={"loglevel": "none"},
        outbounds=[out],
        inbounds=[
            dict(
                listen="127.0.0.1",
                port=port,
                protocol="http",
                tag="trial",
                settings={"accounts": [{"user": "test", "pass": password}]},
            )
        ],
    )
    proc = None
    try:
        with guard(), os.fdopen(os.memfd_create("watchdog-check"), "w+b") as f:
            f.write(json.dumps(cfg).encode())
            f.seek(0)
            proc = subprocess.Popen(
                [
                    "setpriv",
                    "--pdeathsig",
                    "KILL",
                    XRAY,
                    "run",
                    "-format",
                    "json",
                    "-config",
                    "stdin:",
                ],
                stdin=f,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        end = time.monotonic() + 4
        while proc.poll() is None and time.monotonic() < end:
            try:
                socket.create_connection(("127.0.0.1", port), 0.15).close()
                break
            except OSError:
                time.sleep(0.05)
        else:
            raise OSError("sidecar startup")
        yield Client(port, password)
    finally:
        if proc is not None:
            with guard():
                proc.terminate()
                try:
                    proc.wait(2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def measure(path, speed=False, background=False, guard=contextlib.nullcontext, *, failover=False):
    start = time.monotonic()
    policy.STORE.mkdir(parents=True, mode=0o700, exist_ok=True)
    lockpath = policy.STORE / "probe.lock"
    with lockpath.open("rb" if lockpath.exists() else "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | (fcntl.LOCK_NB if background else 0))
        except BlockingIOError:
            return dict(ok=False, reason="busy")
        try:
            draft = isinstance(path, dict)
            identity = None if draft else policy.fingerprint(path)
            cfg = path if draft else json.loads(policy.limited(path, 1024 * 1024))
            if cfg.get("watchdogMetered") and (
                speed or (background and not draft and not failover)
            ):
                return dict(ok=False, reason="metered")
            with sidecar(cfg, guard) as client:
                result = client.check(policy.settings()["preferences"]["blocked_countries"], speed)
            if not draft and identity != policy.fingerprint(path):
                return dict(ok=False, reason="profile changed")
            result["id"] = identity
        except Exception as e:
            return dict(ok=False, reason="invalid profile or startup failure", details=[reason(e)])
        result["elapsed"] = round(time.monotonic() - start, 1)
        return result


if __name__ == "__main__":
    print(json.dumps(measure(sys.argv[1], background=True, failover=True)))
