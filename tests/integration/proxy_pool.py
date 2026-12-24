# SPDX-License-Identifier: MPL-2.0
"""Real upstream proxy tests called by tests/integration/local.py --proxies."""

import contextlib
import json
import socket
import subprocess
import time
from copy import deepcopy


def listeners(work):
    endpoints = {}
    inbounds = []
    with contextlib.ExitStack() as reservations:
        for label, scheme in (("Web", "http"), ("Secure", "https"), ("Socks", "socks5")):
            for auth in (False, True):
                sock = reservations.enter_context(socket.socket())
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
                name = label + ("Auth" if auth else "Open")
                creds = "private-user:proxy-secret%3A%40%2B@" if auth else ""
                endpoints[name] = f"{scheme}://{creds}127.0.0.1:{port}#{name}"
                settings = {}
                if auth:
                    settings["accounts"] = [{"user": "private-user", "pass": "proxy-secret:@+"}]
                if scheme == "socks5":
                    settings["auth"] = "password" if auth else "noauth"
                inbound = dict(
                    listen="127.0.0.1",
                    port=port,
                    settings=settings,
                    protocol="socks" if scheme == "socks5" else "http",
                )
                if scheme == "https":
                    cert = {
                        "certificateFile": str(work / "cert.pem"),
                        "keyFile": str(work / "key.pem"),
                    }
                    inbound["streamSettings"] = dict(
                        network="tcp",
                        security="tls",
                        tlsSettings=dict(alpn=["http/1.1"], certificates=[cert]),
                    )
                inbounds.append(inbound)
        # Same IP and port format with a different, untrusted issuer.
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
                "bad.key",
                "-out",
                "bad.pem",
            ],
            cwd=work,
            check=True,
            capture_output=True,
        )
        untrusted = deepcopy(inbounds[2])
        sock = reservations.enter_context(socket.socket())
        sock.bind(("127.0.0.1", 0))
        untrusted["port"] = sock.getsockname()[1]
        untrusted["streamSettings"]["tlsSettings"]["certificates"] = [
            {"certificateFile": str(work / "bad.pem"), "keyFile": str(work / "bad.key")}
        ]
        inbounds.append(untrusted)
    return endpoints, inbounds


def exercise(work, state, call, start_provider, vless, url, first_launch, boot, env, provider):
    from manual import dialog

    endpoints, inbounds = listeners(work)
    proxies = start_provider("regular", inbounds)
    first_launch(endpoints["SecureAuth"])
    assert "● VERIFIED" in call("status")
    print("Connected through an authenticated HTTPS proxy from hidden first-run input", flush=True)
    txt = work / "test list.txt"
    txt.write_text(
        "# disposable pool\n\n"
        + "\n".join(uri for label, uri in endpoints.items() if label != "SecureAuth")
    )
    call("providers", "add", "pool", "--file", str(txt))
    txt.unlink()
    call("refresh")
    assert "TXT snapshot" in call("providers", "list")
    assert "SocksAuth" in call("jump", "--list")
    library = state / "library"
    assert "proxy-secret" not in (library / "providers.json").read_text()
    assert all(f.stat().st_mode & 0o777 == 0o600 for f in (library / "profiles").glob("*.json"))

    def active():
        return (state / "active.json").read_bytes()

    for name in ("WebAuth", "SocksAuth", "SecureAuth"):
        call("jump", name)
        status = json.loads(call("status", "--json"))
        assert status["engine"] == "Built-in" and status["xray"] == "inactive", status
        assert status["proxy"] == "active" and status["state"] == "verified", status
    assert "unavailable" in call("xray")
    call("share")
    assert len(json.loads(active())["inbounds"]) == 5
    call("share", "--disable")
    call("stop")
    call("start")
    assert "Built-in" in call("status")
    old = active()
    assert "VLESS needs Xray" in call(
        "providers", "add", "vless", "--stdin", secret=url + "secret-one\n", rc=1
    )
    assert "compatible" in call("xray", "use", "/usr/bin/true", rc=1)
    prompts = [("Source [M]", "s"), ("URL (hidden)", url + "secret-one")]
    dialog(
        boot, env, ["providers", "add", "vless"], [*prompts, ("Install verified copy", "")], rc=1
    )
    assert "unavailable" in call("xray") and "vless" not in call("providers", "list")
    assert old == active()
    dialog(
        boot,
        env,
        ["providers", "add", "vless"],
        [*prompts, ("Install verified copy", "u"), ("Trusted Xray executable path", str(provider))],
    )
    assert "external" in call("xray") and old == active()
    assert (state.parent / "current/xray").resolve() == provider
    print(
        "Native imports, switches, LAN sharing, restart, VLESS cancellation and external Xray selection passed",
        flush=True,
    )
    trial = call("hop", "--best", "6", "--country", "PT", "--preview", timeout=120)
    assert trial.count("Mbit/s · ") == 6, trial
    assert old == active()
    call("hop", "--country", "ZZ", "--preview", rc=1)
    assert old == active()
    ranked = call("rank")
    assert all(name in ranked for name in endpoints), ranked
    print(
        "All six proxy variants, mixed VLESS benchmark, ranking and country selection passed",
        flush=True,
    )
    report = call("report")
    assert "✓ Traffic counters" in report and "SecureAuth" not in report
    old = active()
    rejected = [
        endpoints[label + "Auth"].replace("proxy-secret", "wrong").split("#")[0] + "#Bad" + label
        for label in ("Web", "Secure", "Socks")
    ]
    rejected.append(
        endpoints["SecureOpen"].replace("127.0.0.1", "localhost").split("#")[0] + "#BadCert"
    )
    rejected.append(f"https://127.0.0.1:{inbounds[-1]['port']}#Untrusted")
    call("providers", "add", "rejected", "--file", "-", secret="\n".join(rejected))
    for label in ("BadWeb", "BadSecure", "BadSocks", "BadCert", "Untrusted"):
        call("jump", label, rc=1)
        assert old == active() and "● VERIFIED" in call("status")
    print(
        "Wrong passwords and mismatched TLS certificate left the live route untouched", flush=True
    )
    call("providers", "remove", "rejected")
    call("providers", "remove", "pool")

    def outage(process, target):
        assert process.poll() is None
        process.terminate()
        process.wait(timeout=5)
        for _ in range(50):
            if target + "--" in (state / "state.json").read_text() and "● VERIFIED" in call(
                "status"
            ):
                return
            time.sleep(1)
        raise AssertionError(call("status"))

    outage(proxies, "vless")
    assert json.loads(call("status", "--json"))["engine"] == "Xray"
    print("Loss of the HTTPS proxy automatically switched to the VLESS subscription", flush=True)
    restored = start_provider("restored", inbounds)
    call("settings", "failover.standby_servers", "1")
    outage(vless, "one")
    assert json.loads(call("status", "--json"))["engine"] == "Built-in"
    assert restored.poll() is None
    print("Loss of VLESS automatically switched back to authenticated HTTPS", flush=True)
    call("providers", "remove", "vless")
    call("refresh", "--dry")
    call("uninstall", "--yes")
