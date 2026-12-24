# SPDX-License-Identifier: MPL-2.0
"""Assistant tests use disposable homes. No actual provider, model or client settings."""

import contextlib
import io
import json
import os
import tempfile
import time
import tomllib
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import distribution as dist
import jobs3
import manage
import onboard
import policy2 as policy
import records2 as rec
from tests.test_v2 import Fixture, module

HERE = Path(__file__).resolve().parents[1]
ALL = dict(permissions=list(onboard.AI_PERMISSIONS))


class Setup(unittest.TestCase):
    def setUp(self):
        stack = self.enterContext(contextlib.ExitStack())
        self.home = Path(stack.enter_context(tempfile.TemporaryDirectory())) / 'test "user"'
        self.home.mkdir(mode=0o700)
        stack.enter_context(patch.object(policy, "HOME", self.home))
        stack.enter_context(patch.object(policy, "STORE", self.home / "state"))
        stack.enter_context(patch.object(dist, "BOOT", self.home / ".local/bin/watchdog"))
        self.output = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.file = policy.STORE / "ai.json"
        self.paths = {k: self.home / v for k, v in onboard.AI_TARGETS.items()}

    def test_installable_skill_matches_embedded(self):
        self.assertEqual(onboard.WATCHDOG_SKILL, (HERE / "skills/watchdog/SKILL.md").read_text())
        self.assertTrue(
            all(tool["name"] in onboard.WATCHDOG_SKILL for tool in manage.tool_list(ALL))
        )

    def test_does_nothing_on_cancel(self):
        with (
            patch("sys.stdin.isatty", return_value=True),
            patch("sys.stdout.isatty", return_value=True),
            patch("builtins.input", side_effect=["1 2 3 4", "", "", "y", "y", "y", ""]),
            patch("shutil.which", return_value="/bin/sample"),
        ):
            onboard.ai_setup()
        self.assertEqual(list(self.home.iterdir()), [])
        for term in ("Finally.", "Codex", "Claude Code", "Ollama", "Gemini CLI", "detected"):
            self.assertIn(term, self.output.getvalue())

    def test_default_permissions(self):
        with (
            patch("sys.stdin.isatty", return_value=True),
            patch("sys.stdout.isatty", return_value=True),
            patch("builtins.input", side_effect=["", "", "", "", "", "", "y"]),
        ):
            onboard.ai_setup()
        self.assertEqual(set(onboard.ai_policy()["permissions"]), {"read", "diagnose"})
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.assertFalse((self.home / "Downloads").exists())
        self.file.chmod(0o644)
        self.assertFalse(onboard.ai_policy())
        policy.write(self.file, '{"permissions":["delete"]}')
        self.assertFalse(onboard.ai_policy())

    def test_detach_codex_with_previous_watchdog_label(self):
        original = 'model = "local"\n'
        block = onboard.edit_client("codex", original)
        self.assertIn("\n# Watchdog\n", block)
        old = block.replace("# Watchdog\n", "# Watchdog Desktop\n")
        record = {"parent": False, "existed": True}
        self.assertEqual(onboard.edit_client("codex", old, record), original)
        with self.assertRaises(ValueError):
            onboard.edit_client("codex", old.replace("# Watchdog Desktop", "# Custom"), record)

    def test_preserve_client_settings_and_clean_detach(self):
        old = '# preserved\nmodel = "local"\n'
        policy.write(self.paths["codex"], old)
        initial = dict(token="user-secret", mcpServers=dict(existing=dict(command="keep")))
        for key in ("claude", "gemini"):
            policy.write(self.paths[key], json.dumps(initial))
        onboard.enable_ai(self.paths, ["read"], None)
        self.assertNotIn("user-secret", self.file.read_text() + self.output.getvalue())
        self.assertEqual(self.paths["skill"].read_text(), onboard.WATCHDOG_SKILL)
        codex = tomllib.loads(self.paths["codex"].read_text())["mcp_servers"]["watchdog"]
        self.assertEqual(codex["command"], str(dist.BOOT))
        self.assertEqual(codex["args"], ["ai", "mcp"])
        for key in ("claude", "gemini"):
            obj = json.loads(self.paths[key].read_text())
            self.assertEqual(obj["mcpServers"]["watchdog"]["command"], str(dist.BOOT))
            obj["next"] = 1
            policy.write(self.paths[key], json.dumps(obj))
        onboard.disable_ai()
        self.assertFalse(self.paths["skill"].exists())
        self.assertEqual(self.paths["codex"].read_text(), old)
        for key in ("claude", "gemini"):
            self.assertEqual(json.loads(self.paths[key].read_text()), dict(initial, next=1))

    def test_never_replace_modified_entries(self):
        onboard.enable_ai(self.paths, ["diagnose"], None)
        for key in self.paths:
            path = self.paths[key]
            if key in ("gemini", "claude"):
                policy.write(path, '{"mcpServers":{"watchdog":{"command":"my-app"}}}')
            else:
                policy.write(path, path.read_text().replace("watchdog", "my-app"))
        onboard.disable_ai()
        self.assertFalse(self.file.exists())
        for path in self.paths.values():
            self.assertIn("my-app", path.read_text())

    def test_collisions_and_invalid_settings_abort_before_writing(self):
        for key, data in [
            ("gemini", '{"mcpServers":{"watchdog":{}}}'),
            ("gemini", '{"a":1,"a":2}'),
            ("codex", "[mcp_servers.watchdog]"),
            ("skill", "personal"),
        ]:
            path = self.paths[key]
            policy.write(path, data)
            with self.assertRaises(ValueError):
                onboard.enable_ai(self.paths, ["read"], None)
            self.assertEqual(path.read_text(), data)
            self.assertFalse(self.paths["claude"].exists())
            self.assertFalse(self.file.exists())
            path.unlink()

    def test_fail_halfway_rolls_back(self):
        def fail(path, data):
            if path == self.paths["codex"]:
                raise OSError("no space")
            original(path, data)

        original = policy.write
        with patch.object(policy, "write", side_effect=fail), self.assertRaises(OSError):
            onboard.enable_ai(self.paths, ["read"], None)
        self.assertFalse(self.paths["claude"].exists())
        self.assertFalse(self.file.exists())

    def test_links_and_nonregular_files(self):
        path = self.home / "outside"
        path.write_text("hidden")
        self.paths["claude"].symlink_to(path)
        with self.assertRaises(ValueError):
            onboard.enable_ai(self.paths, ["read"], None)
        onboard.create_inbox()
        inbox = self.home / "Downloads/Watchdog"
        sample = inbox / "proxies.txt"
        sample.symlink_to(path)
        with self.assertRaises(OSError):
            jobs3.inbox_text("proxies.txt")
        sample.unlink()
        os.link(path, sample)
        with self.assertRaises(ValueError):
            jobs3.inbox_text("proxies.txt")
        sample.unlink()
        os.mkfifo(sample)
        with self.assertRaises(ValueError):
            jobs3.inbox_text("proxies.txt")
        sample.unlink()
        inbox.rmdir()
        inbox.symlink_to(self.home)
        with self.assertRaises(ValueError):
            onboard.create_inbox()
        with self.assertRaises(OSError):
            jobs3.inbox_text("proxies.txt")
        self.assertEqual(path.read_text(), "hidden")

    def test_ollama_only_opted_in_local_models(self):
        models = [
            dict(name="safe:1"),
            dict(name="bad:cloud"),
            dict(name="bad-cloud"),
            dict(name="x", remote_host="remote"),
            dict(name="xx", remote_model="cloud"),
            dict(name="bad\nname"),
        ]
        with patch.object(onboard, "ollama", return_value=dict(models=models)) as api:
            self.assertEqual(onboard.local_models(), ["safe:1"])
            with self.assertRaises(ValueError):
                manage.local_plan(dict(ALL, model="x"), "status")
            self.assertTrue(all(a.args[0] == "/api/tags" for a in api.call_args_list))

    def test_model_replies_are_untrusted(self):
        with (
            patch.object(onboard, "local_models", return_value=["local"]),
            patch.object(onboard, "ollama") as api,
        ):
            for reply in [
                '{"tool":"watchdog_uninstall"}',
                '{"tool":"watchdog_switch","count":20}',
                '{"tool":"watchdog_import","filename":"../secret.txt"}',
                '{"tool":"watchdog_status","tool":"watchdog_test"}',
                '{"tool":"watchdog_status","command":"other"}',
                "not json",
            ]:
                api.return_value = dict(response=reply)
                with self.assertRaises(ValueError):
                    manage.local_plan(dict(ALL, model="local"), "status")

    def test_mcp_framing(self):
        for version in manage.PROTOCOLS:
            server = manage.StdioServer({})
            init = dict(
                jsonrpc="2.0", id=0, method="initialize", params=dict(protocolVersion=version)
            )
            self.assertEqual(server.request(init)["result"]["protocolVersion"], version)
            self.assertIsNone(
                server.request(dict(jsonrpc="2.0", method="notifications/initialized"))
            )
            self.assertEqual(server.phase, "ready")
        self.output.seek(0)
        stream = io.BytesIO(b'private-data\n[]\n{"id":true,"method":"ping","jsonrpc":"2.0"}\n')
        manage.StdioServer({}).serve(stream)
        self.assertNotIn("private-data", self.output.getvalue())
        self.assertEqual(
            [json.loads(s)["error"]["code"] for s in self.output.getvalue().splitlines()],
            [-32700, -32600, -32600],
        )


class Tools(Fixture):
    def setUp(self):
        super().setUp()
        self.cli = module("watchdog", "main")
        self.cli.update(
            load_watchdog=lambda: self.wd,
            service_states=lambda: ({"xray": "active", "xray-watchdog": "active"}, self.now - 60),
        )

    def test_no_permissions_no_access(self):
        self.assertFalse(manage.tool_list({}))
        for t in manage.tool_list(ALL):
            self.assertEqual(manage.invoke({}, t["name"], {}, {}), dict(error="permission_denied"))
        read = dict(permissions=["read"])
        for name in (
            "diagnose",
            "test",
            "switch",
            "import",
            "delete",
            "setup",
            "share",
            "settings",
        ):
            self.assertEqual(
                manage.validate_call("watchdog_" + name, {}, read), "permission_denied"
            )
        self.assertTrue(
            manage.validate_call(
                "watchdog_switch", dict(fastest=True), dict(permissions=["switch"])
            )
        )
        self.assertEqual(
            set(manage.invoke(self.cli, "watchdog_diagnose", {}, dict(permissions=["diagnose"]))),
            {"state", "issues"},
        )

    def test_reject_unknown_and_invalid_arguments(self):
        for tool, arg in [
            ("test", dict(count=True)),
            ("switch", dict(count=0)),
            ("switch", dict(count=9)),
            ("switch", dict(fastest=1)),
            ("switch", dict(server_id="anything")),
            ("import", dict(metered="true")),
            ("import", dict(filename="/tmp/file.txt")),
            ("import", dict(filename=".hidden.txt")),
            ("import", dict(filename="secret.txt\n")),
            ("import", dict(text="invalid")),
            ("servers", dict(country="BAD")),
            ("servers", dict(limit=512)),
            ("history", dict(period="1 year")),
            ("status", []),
        ]:
            self.assertEqual(
                manage.validate_call("watchdog_" + tool, arg, ALL), "invalid_arguments"
            )

    def test_redact_and_paginate(self):
        self.record(1, cc="DE")
        self.c.commit()
        data = manage.invoke(self.cli, "watchdog_servers", dict(country="DE", limit=1), ALL)
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["servers"][0]["country"], "DE")
        self.assertEqual(
            manage.invoke(self.cli, "watchdog_servers", dict(offset=5), ALL)["servers"], []
        )
        raw = json.dumps(manage.invoke(self.cli, "watchdog_servers", {}, ALL))
        for word in ("private-", "host1", "invalid", "fake-", str(self.base), "path", "label"):
            self.assertNotIn(word, raw)
        self.cli["load_watchdog"] = Mock(side_effect=SystemExit("password"))
        self.assertEqual(
            manage.invoke(self.cli, "watchdog_servers", {}, ALL), dict(error="operation_failed")
        )

    def test_untrusted_fields_and_stale_status(self):
        status = manage.invoke(self.cli, "watchdog_status", {}, ALL)
        self.assertEqual(status["state"], "verified")
        self.assertEqual(status["country"], "PL")
        self.wd.STATUS.write_text(
            json.dumps(
                dict(
                    config=self.paths[0],
                    updated=self.now,
                    status="secret",
                    country="secret",
                    latency="secret",
                )
            )
        )
        status = manage.invoke(self.cli, "watchdog_status", {}, ALL)
        self.assertNotIn("secret", json.dumps(status))
        self.cli["service_states"] = lambda: (
            {"xray": "inactive", "xray-watchdog": "inactive"},
            None,
        )
        self.assertEqual(manage.invoke(self.cli, "watchdog_status", {}, ALL)["state"], "stopped")

    def test_local_calendar_history_uses_distinct_categories(self):
        view = rec.history_view(self.c, "yesterday")
        start = view["start_unix"]
        for i, state in enumerate(
            ["verified", "unverified", "offline", "DNS unavailable", "down", "blocked"]
        ):
            self.c.execute(
                "INSERT INTO samples VALUES(?,?,?,?,?)",
                (start + i, None, state, 100 + i * 10, None),
            )
        self.c.execute(
            "INSERT INTO samples VALUES(?,?,?,?,?)", (view["end_unix"], None, "down", None, None)
        )
        self.c.execute("INSERT INTO traffic VALUES(?,?,?,?,?)", (start, None, 12, 17, 1))
        view = rec.history_view(self.c, "yesterday")
        self.assertEqual(
            (view["checks"], view["passed"], view["failed"], view["blocked"]), (4, 2, 1, 1)
        )
        self.assertEqual((view["median_ms"], view["peak_ms"]), (105, 110))
        self.assertEqual((view["download_bytes"], view["upload_bytes"]), (12, 17))
        self.assertEqual((view["offline_samples"], view["dns_samples"]), (1, 1))
        self.assertLessEqual(view["end_unix"], time.time())

    def test_no_eligible_alternative_never_falls_back_to_random(self):
        self.cli["cmd_switch"] = Mock()
        result = manage.invoke(self.cli, "watchdog_switch", dict(server_id=self.active["id"]), ALL)
        self.assertEqual(result["error"], "no_eligible_alternative")
        self.cli["cmd_switch"].assert_not_called()
