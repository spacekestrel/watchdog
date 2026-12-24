# SPDX-License-Identifier: MPL-2.0
"""Public distribution behavior. All accounts, files and services are synthetic."""

import base64
import io
import tempfile
import time
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import Mock, patch

import distribution
import onboard
import policy2 as policy
import runtime
from tests.test_v2 import Fixture


class Providers(Fixture):
    def setUp(self):
        super().setUp()
        self.args = Namespace(dry=False, rollback=False)
        self.feed = {
            "https://example.invalid/": self.uris,
            "https://other.invalid/private": self.uris,
        }
        self.sub["fetch_entries"] = self.feed.__getitem__
        self.apply = self.sub["apply"]
        self.second = "https://other.invalid/private"

    def profiles(self):
        return self.sub["load"](self.dir)

    def test_namespace_and_remove(self):
        self.apply(self.args, "add", "test", self.second)
        items = self.profiles()
        self.assertEqual(len(items), 10)
        self.assertEqual(len([v for v in items.values() if v["remarks"].endswith(" · test")]), 5)
        with self.assertRaisesRegex(ValueError, "Switch away"):
            self.apply(self.args, "remove", "main")
        self.apply(self.args, "remove", "test")
        self.assertEqual(self.profiles(), self.initial)
        with self.assertRaisesRegex(ValueError, "At least one"):
            self.apply(self.args, "remove", "main")
        self.assertNotIn("private", self.output.getvalue())

    def test_floor_checked_per_source_and_all_or_none(self):
        self.apply(self.args, "add", "test", self.second)
        old = self.profiles()
        self.feed[self.second] = self.uris[:3]
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.apply(self.args)
        self.assertEqual(self.profiles(), old)
        self.feed[self.second] = self.uris
        self.feed.pop("https://example.invalid/")
        self.apply(self.args, "remove", "test")
        self.assertEqual(self.profiles(), self.initial)

    def test_replacement_pin_and_no_snapshot_of_removed_url(self):
        self.feed["https://example.invalid/"] = self.uris[:4]
        self.apply(self.args)
        saved = self.sub["SNAPSHOTS"]
        self.assertTrue(list(saved.glob("saved-*")))
        self.feed[self.second] = [s.replace("fake", "different") for s in self.uris]
        self.apply(self.args, "replace", "main", self.second)
        self.assertFalse(list(saved.iterdir()))
        self.assertEqual(self.sub["sources"](self.dir.parent), {"main": self.second})
        item = Path(self.paths[0]).name
        self.assertEqual(self.profiles()[item], self.initial[item])
        before = self.profiles()
        self.apply(self.args)
        self.assertEqual(self.profiles(), before)
        self.assertEqual(len(before), 6)

    def test_provider_change_rolls_back_on_invalid_profile(self):
        self.sub["validate_profiles"].side_effect = ValueError("Xray rejected a profile")
        with self.assertRaisesRegex(ValueError, "Xray"):
            self.apply(self.args, "add", "extra", self.second)
        self.assertEqual(self.profiles(), self.initial)
        self.assertFalse((self.dir.parent / "pinned").read_text())
        self.assertEqual(list(self.sub["sources"](self.dir.parent)), ["main"])

    def test_unsupported_transport_does_not_block_usable_entries(self):
        unknown = self.uris[0].replace("type=tcp", "type=kcp")
        self.feed["https://example.invalid/"] = self.uris + [unknown, "vmess://ignore"]
        self.apply(self.args)
        self.assertEqual(self.profiles(), self.initial)
        self.assertIn("VLESS settings", self.output.getvalue())
        self.assertFalse((self.base / "share.json").exists())
        self.assertFalse(self.opts["preferences"]["blocked_countries"])

    def test_source_validation_and_duplicates(self):
        for url in (
            "http://example.invalid",
            "https://a@b",
            "https://a#bad",
            "https://b:99999",
            "https://bad host",
            "file:///tmp",
            "https://a\n",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.sub["valid_source"]("main", url)
        for key in ("../path", "a--b", "A", "a" * 25, "", "_main"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.sub["valid_source"](key, self.second)
        with self.assertRaisesRegex(ValueError, "already configured"):
            self.apply(self.args, "add", "another", "https://example.invalid/")
        with self.assertRaisesRegex(ValueError, "Name already"):
            self.apply(self.args, "add", "main", self.second)
        for handler in (self.sub["HTTPSRedirect"], distribution.HTTPSOnly):
            with self.assertRaisesRegex(ValueError, "Insecure"):
                handler().redirect_request(None, None, 302, "", {}, "http://example.invalid")

    def test_hidden_provider_errors(self):
        fake = dict(self.sub)
        fake["apply"] = Mock(side_effect=OSError("the-secret-url"))
        with (
            patch.object(onboard, "catalog", return_value=fake),
            patch.object(policy, "LIBRARY", self.dir.parent),
            patch.object(onboard, "read_url", return_value=self.second),
        ):
            with self.assertRaisesRegex(ValueError, "Provider import failed") as err:
                onboard.providers("add", "other")
        self.assertNotIn("the-secret", str(err.exception))
        self.assertNotIn("private", self.output.getvalue())

    def test_plain_bom_and_unpadded_base64(self):
        raw = "\n".join(self.uris).encode()
        # Load an unpatched parser, without external traffic.
        fetch = onboard.catalog()["fetch_entries"]
        for body in (b"\xef\xbb\xbf" + raw, base64.urlsafe_b64encode(raw).rstrip(b"=")):
            with patch("urllib.request.build_opener") as opener:
                opener.return_value.open.return_value = io.BytesIO(body)
                self.assertEqual(fetch(self.second), self.uris)


class Schedule(unittest.TestCase):
    def test_jobs_launch_only_when_due(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(policy, "STORE", Path(tmp)),
            patch.object(runtime, "spawn") as spawn,
        ):

            def worker(*args):
                return Mock(poll=lambda: 0)

            spawn.side_effect = worker
            instance = runtime.Supervisor()
            now = time.time()
            with patch("time.time", return_value=now):
                instance.maintain()
                instance.maintain()
            self.assertEqual(spawn.call_count, 4)
            self.assertEqual(spawn.call_args.args[-1], "--scheduled")
            with patch("time.time", return_value=now + 3601):
                instance.maintain()
            self.assertEqual(spawn.call_count, 7)
            self.assertEqual(spawn.call_args.args[-1].name, "xray-refresh.py")

    def test_no_unsafe_versions(self):
        for text in ("../1.0.0", "-1.0.0", "0.1.2\n", "1.2", "latest"):
            with self.assertRaises(ValueError):
                distribution.version_number(text)
        self.assertGreater(
            distribution.version_number("4.10.1"), distribution.version_number("4.9.9")
        )
