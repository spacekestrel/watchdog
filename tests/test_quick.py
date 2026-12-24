# SPDX-License-Identifier: MPL-2.0
"""The isolated dashboard importer never contacts a real provider."""

import contextlib
import json
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import Mock, patch

import agent2
import distribution
import onboard
import policy2 as policy
import probe2
import records2 as rec
import screen3
import tui3
from tests.test_v2 import Fixture, module


class Input(unittest.TestCase):
    def test_fragmented_paste_is_one_value_not_actions(self):
        kb = tui3.Keyboard()
        text = "https://EXAMPLE:8443#München\nsocks5://host:90\rq"
        data = b"\033[200~" + text.encode() + b"\033[201~"
        result = []
        for char in data:
            result.extend(kb.read(bytes([char]), lambda: True))
        self.assertEqual(result, [("paste", text)])
        self.assertEqual(list(kb.read(data)), [])
        self.assertEqual(list(kb.read(b"h7\r")), ["h", "7", "enter"])

    def test_reject_control_sequences_without_playing_them(self):
        form = tui3.ProxyForm()
        form.insert("https://example.invalid:443", True)
        form.insert("\033[2J\x07q", True)
        self.assertTrue(form.error)
        self.assertFalse(form.values["address"])
        form.insert(None, True)
        self.assertIn("4 MiB", form.error)

    def test_fields_quote_and_mask(self):
        f = tui3.ProxyForm()
        f.edit("tab")
        self.assertEqual(f.focus, "host")
        f.insert("host:89:u:private-password", True)
        self.assertFalse(f.values["host"])
        f.insert("2001:db8::1", True)
        for text in ("5555", "u@company", "Pass#%@:/+", "North"):
            f.edit("tab")
            f.insert(text, True)
        with self.assertRaisesRegex(ValueError, "Choose"):
            f.options()
        f.edit("left")
        f.edit("residential")
        self.assertTrue(f.options()["metered"])
        self.assertEqual(
            f.options()["text"], "socks5://u%40company:Pass%23%25%40%3A%2F%2B@[2001:db8::1]:5555"
        )
        self.assertEqual(f.options()["label"], "North")

    def test_auto_recognition_and_no_fallback_to_plaintext(self):
        f = tui3.ProxyForm()
        f.insert("HTTPS://host:8080")
        self.assertEqual(f.mode(), "HTTPS")
        f.edit("right")
        self.assertEqual(f.mode(), "HTTPS")
        f.insert("https://host:443\nsocks5://host:1080", True)
        self.assertEqual(f.mode(), "Mixed")
        self.assertTrue(f.unencrypted())
        f.edit("clear")
        f.edit("left")
        f.insert("host:443:user:private")
        with self.assertRaisesRegex(ValueError, "Bare address"):
            f.options()
        self.assertEqual(f.focus, "protocol")


class Quick(Fixture):
    def setUp(self):
        super().setUp()
        self.fetch = self.sub["fetch_entries"] = Mock(return_value=self.uris)
        self.args = Namespace(dry=False, rollback=False)
        self.parse = self.sub["quick_profiles"]
        self.save = self.sub["quick_save"]
        self.enterContext(patch.object(onboard, "catalog", return_value=self.sub))
        self.enterContext(
            patch.object(onboard.runtime, "status", return_value={"version": "0.3.0"})
        )
        self.enterContext(patch.object(distribution, "CURRENT", self.base / "current"))
        self.address = "https://private-user:password@EXAMPLE.invalid:443"
        self.check = self.enterContext(
            patch.object(
                probe2,
                "measure",
                side_effect=lambda *a, **kw: dict(ok=True, ms=17, country="PT", reason="ok"),
            )
        )
        self.events = []

    def request(self, text, decision=b"s", metered=False):
        return onboard.dashboard_import(
            dict(text=text, metered=metered),
            lambda msg, **kw: self.events.append((msg, kw)),
            lambda: decision,
            contextlib.nullcontext,
        )

    def test_duplicate_accounts_and_scheme(self):
        rows, n, _ = self.parse(
            "\n".join(
                [
                    self.address,
                    self.address.lower() + "#Other",
                    self.address.replace("password", "another"),
                    self.address.replace("https:", "http:"),
                ]
            )
        )
        self.assertEqual((len(rows), n), (3, 1))
        self.request(self.address)
        with self.assertRaisesRegex(ValueError, "Already saved"):
            self.request(self.address + "#NewLabel")
        self.assertEqual(self.check.call_count, 1)
        self.assertNotIn("private-user", str(self.events))
        self.assertNotIn("password", self.output.getvalue())

    def test_100_lines_and_input_limits(self):
        body = "\r\n".join(f"proxy.invalid:{n}:test:p#@:{n}" for n in range(1, 101))
        rows, n, _ = self.parse(body, "socks5")
        self.assertEqual((len(rows), n), (100, 0))
        self.assertEqual(rows[1][1]["outbounds"][0]["settings"]["pass"], "p#@:2")
        creds = self.parse("u:p@proxy.invalid:443", "https")[0][0][1]["outbounds"][0]["settings"]
        self.assertEqual(creds["user"], "u")
        with self.assertRaisesRegex(ValueError, "512"):
            self.parse("\n".join([self.address] * 513))
        with self.assertRaisesRegex(ValueError, "Line 2") as exc:
            self.request(self.address + "\nhttp://secret:nope@bad:0")
        self.assertNotIn("secret", str(exc.exception))
        self.check.assert_not_called()

    def test_confirmation_and_only_passing_saved(self):
        self.check.side_effect = [
            dict(ok=False, reason="TLS error"),
            dict(ok=True, ms=18, country="PT"),
        ]
        rc, _ = self.request(self.address + "\nhttp://second.invalid:80", decision=b"1")
        self.assertEqual(rc, 0)
        self.assertTrue(all(not call.kwargs["speed"] for call in self.check.call_args_list))
        self.assertEqual(len(list(self.dir.glob("quick--*"))), 1)
        kind, item = self.events[-1]
        self.assertEqual(kind, "saved")
        self.assertTrue(item["connect"])
        self.assertEqual(item["identity"], policy.fingerprint(item["path"]))
        self.assertNotIn("password", Path(item["path"]).read_text())
        self.fetch.assert_not_called()
        self.assertEqual(self.sub["active"](), Path(self.paths[0]).name)

    def test_save_uses_one_provider_and_preserves_old_ids(self):
        self.request(self.address)
        self.assertEqual(self.check.call_args.kwargs["speed"], "sample")
        first = self.events[-1][1]
        self.request("socks5://host.invalid:1080", metered=True)
        self.assertFalse(self.check.call_args.kwargs["speed"])
        self.assertFalse(self.events[-1][1]["connect"])
        self.assertTrue(json.loads(Path(self.events[-1][1]["path"]).read_text())["watchdogMetered"])
        self.sub["refresh"](self.args)
        self.assertEqual(policy.fingerprint(first["path"]), first["identity"])
        self.assertEqual(len(self.sub["sources"](self.dir.parent)), 2)
        self.assertEqual(len(list(self.dir.glob("quick--*"))), 2)
        self.assertNotIn("password", (self.dir.parent / "providers.json").read_text())
        self.sub["apply"](self.args, "remove", "quick")
        self.assertEqual(self.initial, self.sub["load"](self.dir))

    def test_interrupted_and_failed_do_not_save(self):
        self.assertEqual(self.request(self.address, b"")[0], 130)
        self.check.side_effect = None
        self.check.return_value = dict(ok=False, reason="blocked exit")
        self.assertEqual(self.request(self.address)[0], 1)
        self.assertEqual(self.initial, self.sub["load"](self.dir))
        self.sub["validate_profiles"].assert_not_called()

    def test_racing_duplicate_is_rejected_atomically(self):
        rows, _, _ = self.parse(self.address + "\nhttp://other.invalid:80")
        self.request(self.address)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.save(rows)
        self.assertEqual(len(list(self.dir.glob("quick--*"))), 1)

    def test_save_validation_failure_does_not_replace_catalog(self):
        self.sub["validate_profiles"].side_effect = ValueError("Xray rejected a profile")
        with self.assertRaisesRegex(ValueError, "Xray"):
            self.request(self.address)
        self.assertEqual(self.initial, self.sub["load"](self.dir))
        self.assertEqual(list(self.sub["sources"](self.dir.parent)), ["main"])

    def test_existing_quick_name_and_pre_030_guard(self):
        self.sub["apply"](
            self.args,
            "add",
            "quick",
            local=("txt", self.sub["local_profiles"]("http://old.invalid:8080")),
        )
        with (
            patch.object(onboard.runtime, "status", return_value={"version": "0.2.0"}),
            self.assertRaisesRegex(ValueError, "Restart"),
        ):
            self.request(self.address)
        self.check.assert_not_called()
        self.request(self.address)
        self.assertIn("quick2--", self.events[-1][1]["path"])
        prev = self.base / "previous"
        old = self.base / "versions" / "0.2.0"
        old.mkdir(parents=True)
        prev.symlink_to(old)
        with (
            patch.object(distribution, "PREVIOUS", prev),
            patch.object(distribution, "VERSIONS", old.parent),
            patch.object(policy, "PROVIDERS", self.dir.parent / "providers.json"),
            self.assertRaisesRegex(ValueError, "dashboard"),
        ):
            distribution.rollback()

    def test_residential_protection(self):
        self.request(self.address, metered=True)
        path = self.events[-1][1]["path"]
        self.wd.configs.return_value = [path]
        items = rec.inventory(self.wd)
        self.assertTrue(items[path]["metered"])
        rows = rec.ranking(self.c, self.wd, self.opts, items=items)
        self.assertFalse(rows[0]["ready"])
        self.assertIsNone(agent2.choose(rows, None, self.opts, self.now))
        order = module("watchdog", "main")["race_order"]
        self.assertEqual(order(rows, None), [path])
        self.assertEqual(order(rows, None, benchmark=True), [])
        with self.assertRaisesRegex(SystemExit, "Residential"):
            order(rows, None, picks={path: items[path]["id"]}, benchmark=True)

    def test_automatic_naming(self):
        used = {"Germany 1"}
        self.assertEqual(onboard.quick_name("", "DE", "http", {"DE": "Germany"}, used), "Germany 2")
        self.assertEqual(onboard.quick_name("", None, "socks5", {}, used), "SOCKS5 1")
        self.assertEqual(onboard.quick_name("Office", "NL", "https", {}, used), "Office")

    def test_render_secrets_and_actions(self):
        cli = module("watchdog", "main")
        cli["load_watchdog"] = lambda: self.wd
        a = tui3.App(cli)
        a.key("2")
        a.key("a")
        a.key(("paste", self.address))
        for theme in ("Amber", "Classic"):
            a.theme = theme
            for w, h in ((42, 16), (54, 18), (70, 24), (145, 48)):
                text = "\n".join(screen3.render(a, w, h).plain())
                self.assertIn("ADD PROXY", text)
                self.assertIn("Test & Add", text)
                self.assertNotIn("private-user", text)
                self.assertNotIn("password", text)
                self.assertNotIn("EXAMPLE", text)
        a.key("esc")
        self.assertIsNone(a.form)
        self.assertIsNone(a.popup)
