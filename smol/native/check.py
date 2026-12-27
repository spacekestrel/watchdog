#!/usr/bin/python3 -I
# SPDX-License-Identifier: MPL-2.0
"""One user-requested proxy check, without modifying browser or desktop routes."""

import ipaddress
import json
import re
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MANIFEST = "io.github.spacekestrel.watchdog_smol_checks.json"
TRACE = "https://www.cloudflare.com/cdn-cgi/trace"
DESTINATION = "https://www.gstatic.com/generate_204"


def quote(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def settings(message):
    if (
        type(message) is not dict
        or set(message) != {"action", "scheme", "host", "port", "auth"}
        or message["action"] not in ("check", "exit")
    ):
        raise ValueError
    host, port, scheme = message["host"], message["port"], message["scheme"]
    if type(host) is not str or len(host) > 253 or type(port) is not int or not 1 <= port <= 65535:
        raise ValueError
    if host.startswith("[") and host.endswith("]") and "%" not in host:
        host = f"[{ipaddress.IPv6Address(host[1:-1])}]"
    elif not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", s) for s in host.split(".")):
        raise ValueError
    protocol = {"http": "http", "https": "https", "socks5": "socks5h"}[scheme]
    lines = ["proxy = " + quote(f"{protocol}://{host}:{port}")]
    login = message["auth"]
    if login is not None:
        if scheme == "socks5" or type(login) is not dict or set(login) != {"username", "password"}:
            raise ValueError
        if (
            not all(
                type(v) is str and 0 < len(v) <= 512 and not re.search(r"[\x00-\x1f\x7f]", v)
                for v in login.values()
            )
            or ":" in login["username"]
        ):
            raise ValueError
        lines.append("proxy-user = " + quote(login["username"] + ":" + login["password"]))
    return ("\n".join(lines) + "\n").encode("utf-8")


def check(message):
    # No shell, user curlrc, proxy bypass, ambient credentials, redirects or unbounded output.
    # The proxy and any credentials enter curl only through its private stdin.
    data = settings(message)
    lookup = message["action"] == "exit"
    cmd = [
        "/usr/bin/curl",
        "-q",
        "--config",
        "-",
        "--silent",
        "--noproxy",
        "",
        "--proto",
        "=https",
        *(["--max-filesize", "4096", "--fail"] if lookup else ["--head"]),
        "--connect-timeout",
        "5",
        "--max-time",
        "8",
        *(
            []
            if lookup
            else ["--output", "/dev/null", "--write-out", "%{http_connect} %{response_code}"]
        ),
        TRACE if lookup else DESTINATION,
    ]
    try:
        p = subprocess.run(
            cmd,
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={"PATH": "/usr/bin:/bin"},
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unavailable"
    if lookup:
        if p.returncode:
            return "failed"
        fields = {}
        for line in p.stdout.decode("ascii", "ignore").splitlines():
            key, _, value = line.partition("=")
            if key in ("ip", "loc"):
                fields[key] = value
        try:
            if "%" in fields["ip"]:
                return "failed"
            ip = str(ipaddress.ip_address(fields["ip"]))
        except (KeyError, ValueError):
            return "failed"
        cc = fields.get("loc", "")
        return dict(result="passed", ip=ip, cc=cc if re.fullmatch("[A-Z]{2}", cc) else "XX")
    if p.stdout.startswith(b"407 "):
        return "login"
    if p.returncode == 0 and p.stdout.endswith(b" 204"):
        return "passed"
    if p.returncode in (35, 51, 60):
        return "certificate"
    if p.returncode == 28:
        return "timeout"
    return "failed"


def main():
    access = json.loads((HERE / "access.json").read_text())
    args = sys.argv[1:]
    if not (
        args == [access["origin"]]
        or (len(args) == 2 and Path(args[0]).name == MANIFEST and args[1] == access["gecko"])
    ):
        return 2
    head = sys.stdin.buffer.read(4)
    if len(head) != 4 or not 1 <= (length := struct.unpack("=I", head)[0]) <= 16384:
        return 2
    payload = sys.stdin.buffer.read(length)
    if len(payload) != length:
        return 2
    try:
        reply = check(json.loads(payload))
        result = {"ok": True, **(reply if isinstance(reply, dict) else {"result": reply})}
    except (ValueError, TypeError, KeyError, RecursionError):
        result = {"error": "invalid_request"}
    reply = json.dumps(result).encode()
    sys.stdout.buffer.write(struct.pack("=I", len(reply)) + reply)
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
