# SPDX-License-Identifier: MPL-2.0
"""Manual proxy entry and the examples in the offline setup guides."""

import contextlib
import getpass
import io
import json
import re
import sys
import tomllib
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import distribution
import manage
import onboard
import policy2 as policy
from tests.test_v2 import Fixture
from tools.release import CONTENTS

ROOT = Path(__file__).resolve().parents[1]


class Manual(unittest.TestCase):
    def setUp(self):
        self.log = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(sys.stdin, "isatty", return_value=True))

    def test_setup_shortcut_and_help(self):
        with patch.object(distribution, "require_install"), patch.object(onboard, "setup") as setup:
            manage.dispatch(["setup", "--manual"])
            self.assertTrue(setup.call_args.kwargs["manual"])
            for args in (
                ["setup", "--manual", "--stdin"],
                ["setup", "--name", "test", "--metered", "--stdin"],
            ):
                with self.assertRaises(ValueError):
                    manage.dispatch(args)
            setup.assert_called_once()

    def test_no_arguments_for_password(self):
        with contextlib.redirect_stderr(self.log):
            for args in (
                ["--proxy", "--manual"],
                ["--manual", "--file", "secret"],
                ["--manual", "--password", "secret"],
            ):
                with self.assertRaises(SystemExit):
                    manage.parser().parse_args(["setup", *args])
        self.assertNotIn("secret", self.log.getvalue())

    def test_hidden_input_required(self):
        with (
            patch("getpass.getpass", side_effect=getpass.GetPassWarning),
            self.assertRaisesRegex(ValueError, "hidden input"),
        ):
            onboard.hidden("Username")
        with (
            patch.object(sys.stdin, "isatty", return_value=False),
            self.assertRaisesRegex(ValueError, "interactive"),
        ):
            onboard.manual_proxy()

    def test_protocol_and_host_only(self):
        for proto in ("http", "https", "socks5"):
            with (
                patch("builtins.input", return_value="8443"),
                patch("getpass.getpass", side_effect=["gateway.example", ""]) as prompt,
            ):
                self.assertEqual(onboard.manual_proxy(proto), proto + "://gateway.example:8443")
                self.assertEqual(prompt.call_count, 2)

    def test_manual_literal_ipv6_fields(self):
        password = "a % #@:/+?"
        with (
            patch("builtins.input", side_effect=["3", "1080"]),
            patch("getpass.getpass", side_effect=["2001:db8::1", "private-user", password]),
        ):
            address = onboard.manual_proxy()
        cfg = onboard.catalog()["local_profiles"](address)[0][1]
        settings = cfg["outbounds"][0]["settings"]
        self.assertEqual(settings["address"], "2001:db8::1")
        self.assertEqual(settings["pass"], password)
        self.assertNotIn(password, self.log.getvalue())
        self.assertNotIn("private-user", self.log.getvalue())

    def test_bad_values_rejected(self):
        for args in [
            ("http", "host", "0"),
            ("https", "host", "65536"),
            ("http", "host", "-1"),
            ("http", "socks5://host", "80"),
            ("unknown", "host", "80"),
            ("http", "host", "80", "user", ""),
            ("socks5", "host", "80", "", "password"),
        ]:
            with self.assertRaises(ValueError):
                policy.proxy_address(*args)
        with patch("builtins.input", return_value="h"), self.assertRaises(ValueError):
            onboard.choose_protocol()

    def test_manual_default_and_existing_modes(self):
        for answers, expected in [
            ([""], (True, False, None, None)),
            (["s"], (False, False, None, None)),
            (["p", "1"], (False, True, None, "http")),
            (["f", "", "proxy.txt"], (False, False, "proxy.txt", None)),
        ]:
            with patch("builtins.input", side_effect=answers):
                self.assertEqual(onboard.choose_source(), expected)


class Metered(Fixture):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(policy, "LIBRARY", self.dir.parent))
        self.enterContext(patch.object(onboard, "catalog", return_value=self.sub))
        self.enterContext(patch.object(distribution, "CURRENT", self.base / "current"))
        self.enterContext(patch("runtime.status", return_value={"xray-watchdog": "inactive"}))
        self.sub["apply"] = Mock()

    def test_metered_file_and_replacement(self):
        sample = self.base / "mixed.txt"
        sample.write_text("https://a.example:8080\nsocks5://b.example:1080")
        onboard.providers("replace", "main", file=sample, metered=True)
        kind, profiles = self.sub["apply"].call_args.kwargs["local"]
        self.assertEqual(kind, "txt")
        self.assertEqual(len(profiles), 2)
        self.assertTrue(all(cfg["watchdogMetered"] for _, cfg in profiles))
        sample.write_text(self.uris[0])
        with self.assertRaisesRegex(ValueError, "regular proxies"):
            onboard.providers("add", "other", file=sample, metered=True)
        self.sub["apply"].assert_called_once()

    def test_old_service_never_saves_metered_profiles(self):
        with (
            patch("runtime.status", return_value={"version": "0.2.0"}),
            patch.object(onboard, "read_url", return_value="https://a.example:8080"),
            self.assertRaisesRegex(ValueError, "Restart"),
        ):
            onboard.providers("add", "paid", proxy=True, metered=True)
        self.sub["apply"].assert_not_called()


class Documentation(unittest.TestCase):
    def test_manual_config_examples_match_the_wizard(self):
        readme = (ROOT / "docs/assistants.md").read_text()
        with patch.object(distribution, "BOOT", Path("/home/alex/.local/bin/watchdog")):
            matches = re.findall(r"```(toml|json)\n(.*?)\n```", readme, re.S)
            for (fmt, block), key in zip(matches, ("codex", "claude", "gemini"), strict=True):
                parse = tomllib.loads if fmt == "toml" else json.loads
                self.assertEqual(parse(block), parse(onboard.edit_client(key, None)))

    def test_offline_links_and_screenshots(self):
        for name in CONTENTS:
            if not name.endswith(".md"):
                continue
            doc = ROOT / name
            text = doc.read_text()
            self.assertEqual(text.count("```") % 2, 0)
            links = re.findall(r"\]\(([^)]+)\)", text)
            links.extend(re.findall(r'(?:src|href)="([^"]+)"', text))
            for link in links:
                if link.startswith("https://"):
                    continue
                target, _, anchor = link.partition("#")
                path = (doc.parent / target).resolve() if target else doc
                self.assertIn(str(path.relative_to(ROOT)), CONTENTS)
                self.assertTrue(path.is_file())
                if anchor:
                    headings = re.findall(r"^#+ (.+)$", path.read_text(), re.M)
                    self.assertIn(
                        anchor,
                        [re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings],
                    )
