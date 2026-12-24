# SPDX-License-Identifier: MPL-2.0
"""Temporary desktop, local Xray, mock Ollama HTTP API and a real stdio client."""

import contextlib
import http.server
import json
import os
import pty
import select
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.resolve()))
import local
from proxy_pool import listeners


class Model(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def answer(self, obj):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(obj).encode())

    def do_GET(self):
        assert self.path == "/api/tags"
        self.answer(dict(models=[dict(name="fixture:1"), dict(name="test-cloud")]))

    def do_POST(self):
        assert self.path == "/api/generate"
        body = self.rfile.read(int(self.headers["Content-Length"]))
        assert not any(
            word in body for word in (b"secret", b"private-user", b"192.0.2.1", b"Lisbon")
        )
        req = json.loads(body)
        assert req["model"] == "fixture:1" and req["stream"] is False
        assert req["format"]["additionalProperties"] is False
        choice = dict(tool="watchdog_diagnose", period="yesterday")
        if "fastest" in req["prompt"]:
            choice = dict(tool="watchdog_switch", country="PT", fastest=True, count=2)
        self.answer(dict(response=json.dumps(choice)))


def wizard(boot, home, env):
    master, slave = pty.openpty()
    try:
        proc = subprocess.Popen(
            [boot, "ai", "setup"], cwd=home, env=env, stdin=slave, stdout=slave, stderr=slave
        )
        try:
            os.write(master, b"1 2 3 4 5\n1\n\n\ny\ny\ny\ny\n")
            transcript = b""
            deadline = time.monotonic() + 15
            while proc.poll() is None:
                assert time.monotonic() < deadline, transcript[-200:]
                if select.select([master], [], [], 0.1)[0]:
                    transcript += os.read(master, 65536)
            assert (
                proc.returncode == 0
                and b"intelligent being" in transcript
                and b"test-cloud" not in transcript
            ), transcript[-200:]
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
    finally:
        os.close(master)
        os.close(slave)


def exercise(work, state, call, start_provider, url, env, server):
    endpoints, inbounds = listeners(work)
    service = start_provider("assistant", inbounds)
    boot = state.parents[2] / "bin/watchdog"
    home = Path(env["HOME"])
    assert not json.loads(call("ai", "status", "--json"))["enabled"]
    assert json.loads(call("ai", "tools")) == dict(tools=[])
    assert json.loads(call("status", "--json"))["state"] == "stopped"
    assert json.loads(call("ai", "call", "watchdog_status", rc=1))["error"] == "permission_denied"
    call("settings", "failover.standby_servers", "0")
    call("setup", "--name", "main", "--stdin", secret=url + "secret-one\n")
    before = (state / "active.json").read_bytes()
    with contextlib.ExitStack() as stack:
        stub = http.server.HTTPServer(("127.0.0.1", 0), Model)
        threading.Thread(target=stub.serve_forever, daemon=True).start()
        stack.callback(stub.server_close)
        stack.callback(stub.shutdown)
        # Bind to a fresh port, never the default Ollama port.
        client = state.parent / "current/onboard.py"
        body = client.read_text()
        assert body.count("11434") == 1
        client.write_text(body.replace("11434", str(stub.server_port)))
        wizard(boot, home, env)
        cfg = json.loads(call("ai", "status", "--json"))
        assert cfg["local_model"] and len(cfg["clients"]) == 4
        assert "yesterday" in call("ai", "ask", "why was it slow yesterday?")
        assert "watchdog_switch" in call("ai", "ask", "--preview", "fastest in Portugal")
        assert "No changes" in call("ai", "ask", "fastest in Portugal", rc=1)
        assert (state / "active.json").read_bytes() == before
        assert "invalid_request" in call(
            "ai", "call", "watchdog_import", secret="proxy-secret", rc=1
        )
        print(
            "Opt-in assistant setup, local structured intents and noninteractive refusal passed.",
            flush=True,
        )
        proc = stack.enter_context(
            subprocess.Popen(
                [boot, "ai", "mcp"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
                cwd=home,
            )
        )
        stack.callback(lambda: proc.kill() if proc.poll() is None else None)
        count = 0

        def rpc(method, **params):
            nonlocal count
            msg = dict(jsonrpc="2.0", method=method, params=params)
            if not method.startswith("notifications/"):
                count += 1
                msg.update(id=count)
            proc.stdin.write((json.dumps(msg) + "\n").encode())
            proc.stdin.flush()
            if "id" not in msg:
                return
            assert select.select([proc.stdout], [], [], 55)[0], method
            raw = proc.stdout.readline()
            assert raw and not any(
                word in raw
                for word in (
                    b"127.0.",
                    b"192.0.2.",
                    b"proxy-secret",
                    b"private-user",
                    b"secret-one",
                    b"Lisbon",
                    b"Auth",
                    b"tester home",
                )
            )
            response = json.loads(raw)
            assert response["id"] == count and "error" not in response, response
            return response["result"]

        def tool(name, **args):
            result = rpc("tools/call", name="watchdog_" + name, arguments=args)
            data = result["structuredContent"]
            assert data == json.loads(result["content"][0]["text"]) and result["isError"] == (
                "error" in data
            )
            return data

        assert (
            rpc(
                "initialize",
                protocolVersion="2025-11-25",
                capabilities={},
                clientInfo=dict(name="fixture", version="1"),
            )["serverInfo"]["name"]
            == "watchdog"
        )
        rpc("notifications/initialized")
        assert rpc("ping") == {}
        assert len(rpc("tools/list")["tools"]) == 7
        assert tool("status")["profiles"] == 1
        assert tool("import", filename="../private-user.txt") == dict(error="invalid_arguments")
        assert tool("switch", count=True) == dict(error="invalid_arguments")
        assert tool("uninstall") == dict(error="permission_denied")
        inbox = home / "Downloads/Watchdog"
        assert inbox.is_dir() and inbox.stat().st_mode & 0o777 == 0o700
        sample = inbox / "proxies.txt"
        sample.write_text(
            "\n".join(
                [
                    endpoints["SecureAuth"],
                    endpoints["WebAuth"],
                    endpoints["SecureAuth"],
                    endpoints["SocksAuth"].replace("proxy-secret", "bad-pass"),
                ]
            )
        )
        samples = server.samples
        result = tool("import", metered=False)
        assert result == dict(tested=3, passed=2, failed=1, saved=2, duplicates=1, metered=False), (
            result
        )
        sample.write_text(endpoints["SecureAuth"])
        assert tool("import")["duplicates"] == 1
        sample.write_text(endpoints["SocksAuth"])
        result = tool("import")
        assert result["metered"] and result["saved"] == 1 and server.samples == samples, result
        assert (state / "active.json").read_bytes() == before
        rows = tool("servers")["servers"]
        assert len(rows) == 4
        excluded = next(r for r in rows if r["metered"])
        assert tool("test", server_id=excluded["server_id"])["error"] == "no_eligible_alternative"
        assert tool("switch", server_id=excluded["server_id"])["error"] == "no_eligible_alternative"
        result = tool("test", country="PT", count=2)
        assert (
            len(result["tests"]) == 2
            and not result["switched"]
            and (state / "active.json").read_bytes() == before
        ), result
        result = tool("switch", country="PT", fastest=True, count=2)
        assert result["switched"] and result["country"] == "PT" and server.samples == samples + 2, (
            result
        )
        assert (state / "active.json").read_bytes() != before
        assert json.loads(call("rank", "--json"))["total"] == 4
        assert json.loads(call("doctor", "--json"))["selected_id"] == result["winner_id"]
        assert (
            json.loads(call("history", "--json", "--period", "yesterday"))["period"] == "yesterday"
        )
        print(
            "MCP, credential redaction, real proxy imports, metered exclusions, test-only and verified switch passed.",
            flush=True,
        )
        call("ai", "disable")
        assert rpc("tools/list")["tools"] == []
        assert tool("status") == dict(error="permission_denied")
        assert not (home / ".claude.json").exists()
        wizard(boot, home, env)
        assert tool("switch") == dict(error="permission_denied")
        call("uninstall", "--yes")
        assert (
            not (home / ".codex/config.toml").exists()
            and not (home / ".agents/skills/watchdog/SKILL.md").exists()
        )
        assert (
            not (home / ".gemini/settings.json").exists() and not state.exists() and sample.exists()
        )
        assert service.poll() is None
        proc.stdin.close()
        assert proc.wait(timeout=10) == 0 and not proc.stderr.read()
        print(
            "Live revocation, stale session rejection and uninstall with an idle client passed.",
            flush=True,
        )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        local.run(Path(tmp), Path(sys.argv[1]).resolve(), dashboard=exercise)
