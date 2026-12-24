# SPDX-License-Identifier: MPL-2.0
"""Loopback-only acceptance test. Pass an official Linux Xray ZIP as the argument.

A disposable desktop copy uses local addresses for every probe, including IP
metadata. Two fake providers point through a real VLESS server whose only exit
is redirected to a local HTTPS test endpoint. No desktop settings are used.
"""

import base64
import contextlib
import hashlib
import http.server
import json
import os
import pty
import select
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import termios
import threading
import time
import zipfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2]
# Also used to preview an unpacked, flat release ZIP.
sys.path[:0] = [str(SOURCE / "src"), str(SOURCE), str(Path(__file__).resolve().parent)]
import distribution as dist

UUID = "c81e728d-9d4c-4f63-af06-7f89cc14862c"


class Reply(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        code = 200
        if self.path.startswith("/feed/"):
            code, body = self.server.feeds[self.path]
        elif self.path.endswith("204"):
            code, body = 204, b""
        elif self.path == "/success":
            body = b"<body>Success</body>"
        elif self.path == "/speed":
            self.server.samples += 1
            body = b"x" * 65536
        elif self.path == "/ip":
            body = b"192.0.2.1"
        elif self.path == "/192.0.2.1/json":
            body = b'{"country":"PT"}'
        else:
            code, body = 404, b""
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def fixture_code(source, port):
    """Change destinations in the test copy, never in the release tree."""
    # The pinned Xray uses its own root pool. Trust this ephemeral CA only
    # inside the disposable copy, leaving hostname and chain verification on.
    script = source / "xray-refresh.py"
    original = script.read_text()
    modified = original.replace(
        '"serverName": host,',
        '"serverName": host, "certificates": '
        + repr([{"usage": "verify", "certificateFile": str(source.parent / "cert.pem")}])
        + ",",
    )
    assert original != modified
    script.write_text(modified)
    with socket.socket() as first, socket.socket() as second:
        first.bind(("127.0.0.1", 0))
        second.bind(("127.0.0.1", 0))
        lan_ports = (first.getsockname()[1], second.getsockname()[1])
    for name in ("probe2.py", "xray-watchdog.py"):
        p = source / name
        text = p.read_text()
        for old, new in {
            "SHARE_SOCKS_PORT = 10818": f"SHARE_SOCKS_PORT = {lan_ports[0]}",
            "SHARE_HTTP_PORT = 10819": f"SHARE_HTTP_PORT = {lan_ports[1]}",
            '"0.0.0.0"': '"127.0.0.1"',
            "www.gstatic.com/generate_204": "127.0.0.1/first204",
            "cp.cloudflare.com/generate_204": "127.0.0.1/second204",
            "captive.apple.com/hotspot-detect.html": "127.0.0.1/success",
            "speed.cloudflare.com/__down?bytes=1048576": "127.0.0.1/speed",
            "speed.cloudflare.com/__down?bytes=67108864": "127.0.0.1/speed",
            "api.ipify.org": "127.0.0.1/ip",
            "https://ipinfo.io/": f"https://127.0.0.1:{port}/",
            'HTTPSConnection("ipinfo.io",': 'HTTPSConnection("127.0.0.1",' + str(port) + ",",
            'NET_HOST = "1.1.1.1"': 'NET_HOST = "127.0.0.1"',
            "NET_PORT = 443": f"NET_PORT = {port}",
            'DNS_HOST = "cloudflare.com"': 'DNS_HOST = "localhost"',
            '"8.8.8.8"': '"127.0.0.1"',
            '"www.gstatic.com"': '"localhost"',
        }.items():
            text = text.replace(old, new)
        assert "https://www." not in text and "ipinfo.io" not in text and "0.0.0.0" not in text
        assert "speed.cloudflare.com" not in text
        p.write_text(text)


def wizard(boot, home, env, secret, call, *, single=False):
    """Drive the first launch, including a real hidden terminal input."""
    master, slave = pty.openpty()
    termios.tcsetwinsize(slave, (40, 135))
    transcript = bytearray()
    position = 0

    def expect(prompt):
        nonlocal position
        end = time.monotonic() + 35
        while prompt.encode() not in transcript[position:]:
            assert time.monotonic() < end and proc.poll() is None, (
                "Wizard stopped before",
                prompt,
                proc.poll(),
            )
            if select.select([master], [], [], 0.1)[0]:
                transcript.extend(os.read(master, 65536))
        position = len(transcript)

    try:
        proc = subprocess.Popen(
            [boot],
            stdin=slave,
            stdout=slave,
            stderr=slave,
            cwd=home,
            env=dict(env, TERM="xterm-256color"),
            start_new_session=True,
        )
        try:
            for prompt, answer in [
                ("Choose 1–6", "6"),
                ("Short provider name", "one"),
                ("Source [M]", "p" if single else "s"),
                *(
                    [
                        ("URLs only", ""),
                        ("Proxy address (hidden)", secret),
                        ("Residential or pay per GB?", "n"),
                    ]
                    if single
                    else [("URL (hidden)", secret), ("Install verified copy", "i")]
                ),
                ("Add another", "n"),
                ("Disable standby", "y"),
                ("Start Watchdog now", "y"),
                ("desktop login", "n"),
                ("Ready. Press Enter", ""),
            ]:
                expect(prompt)
                if answer == secret:
                    assert not termios.tcgetattr(slave)[3] & termios.ECHO
                os.write(master, (answer + chr(10)).encode())
            expect("STANDBY")
            assert secret.encode() not in transcript and UUID.encode() not in transcript
            assert "Close the dashboard" in call("uninstall", "--yes", rc=1)
            os.write(master, b"q")
            assert proc.wait(timeout=10) == 0
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    finally:
        os.close(slave)
        os.close(master)


def run(work, archive, proxies=False, dashboard=None, *, native=False):
    home = work / "tester home"
    home.mkdir()
    source = work / "release"
    source.mkdir()
    # Do not inherit a desktop session, login credentials, proxy or service bus.
    env = {
        "HOME": str(home),
        "PATH": str(Path(sys.executable).parent) + ":/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "SSL_CERT_FILE": str(work / "cert.pem"),
        "NO_COLOR": "1",
        "XDG_CONFIG_HOME": str(home / ".config"),
    }
    shutil.copy(SOURCE / "install.sh", source)
    for name in dist.PROGRAM:
        shutil.copy(dist.program_file(name), source)
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            "key.pem",
            "-out",
            "cert.pem",
        ],
        cwd=work,
        check=True,
        capture_output=True,
    )
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(work / "cert.pem", work / "key.pem")
    with socket.socket() as sock, socket.socket() as second:
        sock.bind(("127.0.0.1", 0))
        vless = sock.getsockname()[1]
        second.bind(("127.0.0.1", 0))
        other = second.getsockname()[1]
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Reply)
    server.samples = 0
    port = server.server_port
    url = f"https://127.0.0.1:{port}/feed/"
    profile = f"vless://{UUID}@127.0.0.1:{vless}?type=tcp&security=none#Lisbon"
    secondary = profile.replace(f":{vless}?", f":{other}?")
    server.feeds = {
        "/feed/secret-one": (200, profile.encode()),
        "/feed/secret-two": (200, base64.b64encode(secondary.encode())),
    }
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    fixture_code(source, port)
    root = home / ".local/share/watchdog-desktop"
    boot = home / ".local/bin/watchdog"
    state = root / "state"

    def call(*args, secret=None, rc=0, program=boot, timeout=50):
        p = subprocess.run(
            [program, *args],
            input=secret or "",
            text=True,
            cwd=home,
            env=env,
            capture_output=True,
            timeout=timeout,
        )
        output = p.stdout + p.stderr
        assert "secret-one" not in output and "secret-two" not in output and UUID not in output
        assert "private-user" not in output and "proxy-secret" not in output
        assert p.returncode == rc and "Traceback" not in output, (
            args,
            p.returncode,
            output[-1200:],
        )
        return output

    with contextlib.ExitStack() as stack:
        stack.callback(server.server_close)
        stack.callback(server.shutdown)
        # Keep the mock provider outside Watchdog. A regular installation
        # must work with no copy of Xray anywhere in its private directory.
        if hashlib.sha256(archive.read_bytes()).hexdigest() != dist.xray_release(source)[1]:
            raise ValueError("Wrong Xray archive")
        provider = work / "external-xray"
        with zipfile.ZipFile(archive) as z:
            provider.write_bytes(z.read("xray"))
        provider.chmod(0o700)
        # Stub only the download in this private copy. The signed release pin,
        # checksum and executable validation still apply to the real archive.
        script = source / "distribution.py"
        with script.open("a") as out:
            out.write(
                "\ndef download(url, limit):\n"
                "    assert url == xray_release(LIB)[0]\n"
                f"    return policy.limited(Path({str(archive)!r}), limit)\n"
            )
        call("--no-setup", program=source / "install.sh")
        assert "unavailable" in call("xray")
        assert not (root / "current/xray").exists()
        if dashboard and not native:
            assert "private" in call("xray", "install", "--zip", str(archive))
        call("update", "--auto", "off")
        call("settings", "monitoring.check_interval", "10")
        call("settings", "monitoring.confirm_delay", "1")
        call("autostart", "on")
        assert (home / ".config/autostart/watchdog-desktop.desktop").is_file()
        cfg = {
            "log": {"loglevel": "none"},
            "inbounds": [
                {
                    "listen": "127.0.0.1",
                    "port": vless,
                    "protocol": "vless",
                    "settings": {"users": [{"id": UUID}], "decryption": "none"},
                }
            ],
            "outbounds": [
                {
                    "protocol": "freedom",
                    "settings": {
                        "redirect": f"127.0.0.1:{port}",
                        "firewall": [
                            {
                                "action": "allow",
                                "ip": ["127.0.0.1"],
                                "port": port,
                                "network": "tcp",
                            },
                            {"action": "block"},
                        ],
                    },
                }
            ],
        }

        def start_provider(listener, inbounds=None):
            if inbounds is None:
                cfg["inbounds"][0]["port"] = listener
            configuration = work / f"fixture-{listener}.json"
            configuration.write_text(json.dumps(dict(cfg, inbounds=inbounds or cfg["inbounds"])))
            process = stack.enter_context(
                subprocess.Popen(
                    [provider, "run", "-config", configuration],
                    env=env,
                    cwd=work,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            )
            stack.callback(process.terminate)
            return process

        proxy = start_provider(vless)
        alternate = start_provider(other)

        def shutdown():
            if boot.exists():
                subprocess.run([boot, "stop"], env=env, cwd=work, capture_output=True, timeout=30)

        stack.callback(shutdown)
        if dashboard:
            return dashboard(work, state, call, start_provider, url, env, server)
        if proxies:
            from proxy_pool import exercise

            exercise(
                work,
                state,
                call,
                start_provider,
                proxy,
                url,
                lambda uri: wizard(boot, home, env, uri, call, single=True),
                boot,
                env,
                provider,
            )
            assert provider.exists() and provider.stat().st_mode & 0o777 == 0o700
            return
        wizard(boot, home, env, url + "secret-one", call)
        assert "private" in call("xray")
        assert proxy.poll() is None
        print("Installed in a fresh home and connected through a local VLESS server", flush=True)
        call("providers", "add", "two", "--stdin", secret=url + "secret-two\n")
        assert all(n in call("providers", "list") for n in ("one", "two"))
        assert "· one" in call("jump", "--list")
        assert "· two" in call("jump", "--list")
        assert (state / "library/providers.json").stat().st_mode & 0o777 == 0o600
        assert all(
            i["listen"] == "127.0.0.1"
            for i in json.loads((state / "active.json").read_text())["inbounds"]
        )
        call("providers", "remove", "one", rc=1)
        call("refresh", "--dry")
        old = (state / "state.json").read_bytes()
        server.feeds["/feed/secret-one"] = (503, b"secret-one")
        call("refresh", rc=1)
        assert (state / "state.json").read_bytes() == old
        server.feeds["/feed/secret-one"] = (200, profile.encode())
        print(
            "Private multi-provider add, protected refresh and active removal guard passed",
            flush=True,
        )
        call("share")

        def shared_accounts():
            cfg = json.loads((state / "active.json").read_text())
            return [
                i["settings"]["accounts"][0]
                for i in cfg["inbounds"]
                if i["tag"].startswith("share-")
            ]

        before = shared_accounts()
        assert len(before) == 2
        call("share", "--rotate")
        rotated = shared_accounts()
        assert rotated != before
        call("jump", "two")
        assert shared_accounts() == rotated
        call("share", "--disable")
        assert not shared_accounts()
        print(
            "Opt-in sharing, password change, persistence and disable passed on loopback",
            flush=True,
        )
        assert "two--" in (state / "state.json").read_text()
        assert alternate.poll() is None
        alternate.terminate()
        alternate.wait(timeout=5)
        for _ in range(45):
            status = call("status")
            if (
                "one--" in (state / "state.json").read_text()
                and "● VERIFIED" in status
                and "PT" in status
            ):
                break
            time.sleep(1)
        else:
            raise AssertionError(call("status"))
        call("providers", "remove", "two")
        assert "secret-two" not in (state / "library/providers.json").read_text()
        print(
            "Live switch, automatic recovery from a provider outage and removal passed", flush=True
        )
        assert "✓ Traffic counters" in call("report")
        assert "Lisbon" not in call("report")
        call("stop")
        assert "STOPPED" in call("live", "--once")
        assert "STOPPED" in call("status")
        call("start")
        call("uninstall", "--yes")
        assert not root.exists() and not boot.is_symlink() and proxy.poll() is None
        assert not (home / ".config/autostart/watchdog-desktop.desktop").exists()
        print("Restart and clean removal left the independent test server running")


if __name__ == "__main__":
    from add import exercise

    with tempfile.TemporaryDirectory() as tmp:
        run(
            Path(tmp),
            Path(sys.argv[1]).resolve(),
            "--proxies" in sys.argv,
            exercise if "--dashboard" in sys.argv else None,
        )
