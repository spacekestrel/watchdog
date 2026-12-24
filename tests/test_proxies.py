# SPDX-License-Identifier: MPL-2.0
"""Offline upstream catalog tests. All accounts, addresses and providers are synthetic."""

import contextlib
import io
import json
import sys
import unittest
from argparse import Namespace
from unittest.mock import Mock, patch

import distribution as dist
import manage
import onboard
import policy2 as policy
import records2 as rec
from tests.test_v2 import Fixture


class Addresses(unittest.TestCase):
    def setUp(self):
        self.parse = onboard.catalog()["local_profiles"]

    def test_auth_and_display(self):
        [(label, cfg)] = self.parse(
            "https://a%40b:private%23%3A%40%2B@ExAmple.invalid:443#North%20West"
        )
        self.assertEqual(label, "North West")
        self.assertEqual(cfg["remarks"], label)
        out = cfg["outbounds"][0]
        self.assertEqual(out["settings"]["user"], "a@b")
        self.assertEqual(out["settings"]["pass"], "private#:@+")
        self.assertEqual(
            out["streamSettings"]["tlsSettings"],
            {"serverName": "example.invalid", "alpn": ["http/1.1"]},
        )
        self.assertEqual(out["streamSettings"]["security"], "tls")
        self.assertEqual(policy.outbound_mode(out), "https")

    def test_plain_auth_and_no_udp_fallback(self):
        for kind in ("http", "socks5", "https"):
            with self.subTest(kind=kind):
                [(label, cfg)] = self.parse(f"{kind}://example.invalid:8000")
                self.assertEqual(label, f"{kind.upper()} 01")
                out, blocked = cfg["outbounds"]
                self.assertEqual(out["tag"], "proxy")
                self.assertEqual(policy.outbound_mode(out), kind)
                self.assertNotIn("user", out["settings"])
                self.assertNotIn("pass", out["settings"])
                self.assertEqual(blocked["protocol"], "blackhole")
                self.assertFalse(cfg["inbounds"][0]["settings"]["udp"])
                self.assertEqual(cfg["routing"]["domainStrategy"], "AsIs")
                self.assertIn({"network": "udp", "outboundTag": "block"}, cfg["routing"]["rules"])
                self.assertNotIn("dns", cfg)

    def test_bare_rows_mixed_schemes_and_ipv6(self):
        rows = self.parse(
            "\ufeff # test\r\n[2001:db8::1]:1080:usr:p#@%:2\r\n\r\nexample.invalid:88\nhttp://proxy.invalid:443#Office\n",
            "socks5",
        )
        self.assertEqual(
            [policy.outbound_mode(c["outbounds"][0]) for _, c in rows], ["socks5", "socks5", "http"]
        )
        out = rows[0][1]["outbounds"][0]
        self.assertEqual(out["settings"]["address"], "2001:db8::1")
        self.assertEqual(out["settings"]["pass"], "p#@%:2")
        self.assertEqual(rows[1][0], "SOCKS5 02")
        self.assertEqual(rows[2][0], "Office")

    def test_reject_incomplete_or_ambiguous_values_without_echo(self):
        for address in (
            "secret.invalid:80",
            "socks4://secret.invalid:8383",
            "https://secret.invalid/",
            "http://secret.invalid:0",
            "http://secret.invalid:65536",
            "http://secret.invalid:-1",
            "http://secret.invalid:10/path",
            "https://secret.invalid:443?insecure=1",
            "https://secret.invalid:443?",
            "https://secret.invalid:8443#%1Bhi",
            "http://user%3Aname:secret@host:80",
            "http://user:secret%00@host:80",
            "socks5://secret@host:80",
            "http://:secret@host:80",
            "http://secret:@host:80",
            "http://secret:x%ff@host:80",
            "http://secret:x%z@host:80",
            "socks5://u:" + ("é" * 128) + "@secret.invalid:1080",
            "http://a:secr@et@example.invalid:88",
            "https://[::1]secret:443",
            "http://foo..secret:92",
            "http://:123",
            "http://127.0.0.1:" + str(policy.HTTP),
            "http://[::1]:" + str(policy.SOCKS),
            "http://secret.invalid:123#x%40y",
            "vless://@host:88",
            "https://a:1#" + ("x" * 8192),
        ):
            with self.subTest(address=address), self.assertRaisesRegex(ValueError, "line 3") as exc:
                self.parse("#Test\nhttp://host:80\n" + address)
            self.assertNotIn("secret", str(exc.exception))

    def test_empty_oversize_and_duplicates(self):
        for text in (
            "",
            "  # comment\n\n",
            "X" * ((4 << 20) + 1),
            "\n".join(f"http://h:{n}" for n in range(1, 514)),
            "https://proxy:89#One\nhttps://PROXY:89#Two",
        ):
            with self.assertRaises(ValueError):
                self.parse(text)

    def test_private_cli(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            manage.parser().parse_args(
                ["providers", "add", "test", "--proxy", "https://user:secret@host:443"]
            )
        self.assertNotIn("secret", err.getvalue())
        with (
            patch.object(sys, "stdin", io.StringIO("http://server:80\nsocks5://second:1080\n")),
            self.assertRaisesRegex(ValueError, "--file -"),
        ):
            onboard.read_url(True, proxy=True)
        args = manage.parser().parse_args(
            ["setup", "--name", "test", "--file", "-", "--type", "https"]
        )
        self.assertEqual((args.file, args.default_type), ("-", "https"))


class Mixed(Fixture):
    def setUp(self):
        super().setUp()
        self.args = Namespace(rollback=False, dry=False)
        self.sub["fetch_entries"] = Mock(return_value=self.uris)
        self.source = (
            "https://secret:private@one.invalid:443#West\nsocks5://host:1080\nhttp://two.invalid:80\n"
            + self.uris[0]
        )
        for name, path in (
            ("PROVIDERS", self.dir.parent / "providers.json"),
            ("LIBRARY", self.dir.parent),
            ("PROFILES", self.dir),
        ):
            self.enterContext(patch.object(policy, name, path))

    def add(self, text=None, action="add"):
        self.sub["apply"](
            self.args,
            action,
            "office",
            local=("txt", self.sub["local_profiles"](text or self.source)),
        )

    def test_mixed_pool_snapshot_and_inventory(self):
        self.add()
        self.sub["fetch_entries"].assert_not_called()
        marker = self.sub["sources"](policy.LIBRARY)["office"]
        self.assertEqual(set(marker), {"kind", "revision"})
        self.assertEqual(marker["kind"], "txt")
        self.assertNotIn("secret", policy.PROVIDERS.read_text())
        self.assertNotIn("secret", self.output.getvalue())
        files = sorted(self.dir.glob("office--*.json"))
        self.assertEqual(len(files), 4)
        self.assertTrue(
            all(f.stat().st_mode & 0o777 == 0o600 and "secret" not in f.name for f in files)
        )
        self.wd.configs.return_value = [str(x) for x in files]
        items = rec.inventory(self.wd)
        self.assertEqual(
            {i["transport"] for i in items.values()}, {"tcp", "socks5", "https", "http"}
        )
        self.assertNotIn("secret", str(items))
        self.sub["refresh"](self.args)
        self.sub["fetch_entries"].assert_called_once_with("https://example.invalid/")
        self.assertEqual(items, rec.inventory(self.wd))

    def test_feed_lines_cannot_become_local_proxies(self):
        result = self.sub["prepare"](
            "main", self.uris + self.source.splitlines()[:3], self.initial, 80
        )
        self.assertEqual(result, self.initial)
        self.assertNotIn("private", self.output.getvalue())

    def test_atomic_reject_and_reorder(self):
        self.add()
        before = self.sub["load"](self.dir)
        before_marker = policy.PROVIDERS.read_bytes()
        with self.assertRaisesRegex(ValueError, "line 2"):
            self.add("http://host:80\nhttps://secret@host:443", "replace")
        self.sub["validate_profiles"].side_effect = ValueError("validation failed")
        with self.assertRaisesRegex(ValueError, "validation failed"):
            self.add("socks5://new:93", "replace")
        self.assertEqual(before_marker, policy.PROVIDERS.read_bytes())
        self.assertEqual(before, self.sub["load"](self.dir))
        self.sub["validate_profiles"].side_effect = None
        self.add("http://host:80#A\nhttp://host:81#B", "replace")
        before = self.sub["load"](self.dir)
        self.add("http://host:81#B\nhttp://host:80#A", "replace")
        self.assertEqual(before, self.sub["load"](self.dir))

    def test_snapshot_rollback_and_pin(self):
        self.add("https://user:old@host:443#Test")
        active = next(self.dir.glob("office--*"))
        previous = active.read_bytes()
        self.wd.STATE_FILE.write_text(json.dumps(dict(config=str(active))))
        self.add("https://user:new@host:443#Test", "replace")
        self.assertEqual(active.read_bytes(), previous)
        self.assertEqual((policy.LIBRARY / "pinned").read_text(), active.name)
        with self.assertRaisesRegex(ValueError, "Switch away"):
            self.sub["apply"](self.args, "remove", "office")
        self.wd.STATE_FILE.write_text(json.dumps(dict(config=self.paths[0])))
        self.sub["refresh"](self.args)
        self.assertFalse(active.exists())
        self.sub["refresh"](Namespace(dry=False, rollback=True))
        self.assertNotIn('"pass": "old"', json.dumps(self.sub["load"](self.dir)))
        self.sub["apply"](self.args, "remove", "office")
        self.assertEqual(self.sub["load"](self.dir), self.initial)
        self.assertFalse(list(self.sub["SNAPSHOTS"].glob("saved-*")))

    def test_file_boundaries(self):
        secret = self.base / "private.txt"
        secret.write_bytes(b"\xff")
        with self.assertRaisesRegex(ValueError, "UTF-8") as exc:
            onboard.read_list(secret)
        self.assertNotIn("private.txt", str(exc.exception))
        secret.write_text("https://host:443")
        link = self.base / "link"
        link.symlink_to(secret)
        with self.assertRaises(ValueError):
            onboard.read_list(link)
        self.assertEqual(onboard.read_list(secret), "https://host:443")

    def test_upgrade_requires_restart_and_guards_rollback(self):
        with (
            patch("runtime.status", return_value=dict(version="0.1.0")),
            self.assertRaisesRegex(ValueError, "Restart"),
        ):
            onboard.providers("add", "office", proxy=True)
        self.add()
        versions = self.base / "versions"
        old = versions / "0.1.0"
        old.mkdir(parents=True)
        prev = self.base / "previous"
        prev.symlink_to(old)
        with (
            patch.object(dist, "VERSIONS", versions),
            patch.object(dist, "PREVIOUS", prev),
            self.assertRaisesRegex(ValueError, "subscriptions only"),
        ):
            dist.rollback()
