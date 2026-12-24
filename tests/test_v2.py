# SPDX-License-Identifier: MPL-2.0
"""Offline v2 integration checks. All catalogs, subscriptions and databases are disposable."""

import contextlib
import io
import json
import runpy
import tempfile
import time
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import Mock, patch

import agent2 as agent
import console2 as ui
import policy2 as policy
import probe2
import records2 as rec

HERE = Path(__file__).resolve().parents[1] / "src"


def module(path, func):
    return runpy.run_path(str(HERE / path))[func].__globals__


class Fixture(unittest.TestCase):
    def setUp(self):
        stack = self.enterContext(contextlib.ExitStack())
        self.base = d = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        for key, path in (
            ("SETTINGS", d / "settings.toml"),
            ("STORE", d),
            ("PLAN", d / "plan.json"),
        ):
            stack.enter_context(patch.object(policy, key, path))
        self.output = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.now = time.time()
        self.opts = policy.settings()
        self.sub = module("xray-refresh.py", "refresh")
        self.dir = d / "library" / "profiles"
        self.dir.mkdir(parents=True)
        (self.dir.parent / "providers.json").write_text('{"main":"https://example.invalid/"}')
        (self.dir.parent / "pinned").write_text("")
        self.sub.update(
            CONFIG_DIR=self.dir,
            STATE=d / "state",
            SURVEY_LOCK=d / "survey.lock",
            SURVEY_FILE=d / "survey",
            SNAPSHOTS=d / "snapshots",
            validate_profiles=Mock(),
        )
        self.uris = [
            f"vless://fake-{n}@host{n}.invalid:443?security=tls&type=tcp#private-{n}"
            for n in range(5)
        ]
        self.initial = self.sub["prepare"]("main", self.uris, {}, 80)
        for k, v in self.initial.items():
            (self.dir / k).write_text(json.dumps(v))
        self.paths = [str(x) for x in sorted(self.dir.glob("*.json"))]
        self.wd = Mock(STATUS=d / "status", STATE_FILE=d / "state", BLOCKED_MEMORY=7 * rec.DAY)
        self.wd.last_config.return_value = self.paths[0]
        self.wd.configs.return_value = self.paths
        self.wd.survey_map.return_value = {}
        self.wd.read_config.side_effect = lambda p: json.loads(Path(p).read_bytes())
        self.wd.load_json.side_effect = lambda p, default: (
            json.loads(Path(p).read_bytes()) if Path(p).exists() else default
        )
        self.items = rec.inventory(self.wd)
        self.active = self.items[self.paths[0]]
        self.wd.STATE_FILE.write_text(json.dumps(dict(config=self.paths[0], at=self.now - 300)))
        self.wd.STATUS.write_text(
            json.dumps(
                dict(
                    config=self.paths[0],
                    updated=self.now,
                    status="verified",
                    country="PL",
                    probed=self.now,
                    history=[[self.now, True, None]],
                    latency=110,
                )
            )
        )
        self.c = stack.enter_context(rec.db())

    def record(self, index, ok=True, cc="DE", age=1, ms=120, speed=None):
        rec.record(
            self.c,
            self.items[self.paths[index]],
            dict(ok=ok, country=cc, ms=ms, speed=speed),
            "standby",
            self.now - age,
        )

    def ranks(self, mode="stable"):
        return rec.ranking(self.c, self.wd, self.opts, mode, self.items)


class Refresh(Fixture):
    def send(self, entries, dry=False, rollback=False):
        self.sub["fetch_entries"] = lambda url: entries
        self.sub["refresh"](Namespace(dry=dry, rollback=rollback))

    def test_reorder_and_unsupported(self):
        self.send(self.uris[::-1] + ["trojan://ignored"])
        self.assertIn("unsupported entries (trojan)", self.output.getvalue())
        self.assertFalse((self.base / "snapshots").exists())
        self.assertEqual(self.sub["load"](self.dir), self.initial)

    def test_suspicious_shrink(self):
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.send(self.uris[:3])
        self.assertEqual(self.sub["load"](self.dir), self.initial)

    def test_malformed_supported(self):
        with self.assertRaisesRegex(ValueError, "malformed"):
            self.send(self.uris + ["vless://@"])
        self.assertEqual(self.sub["load"](self.dir), self.initial)

    def test_refused_validation(self):
        self.sub["validate_profiles"].side_effect = ValueError("bad profile")
        with self.assertRaisesRegex(ValueError, "bad profile"):
            self.send(self.uris[:-1])
        self.assertEqual(self.sub["load"](self.dir), self.initial)

    def test_exchange_rollback_and_private_modes(self):
        self.send(self.uris[:-1], dry=True)
        self.assertEqual(self.sub["load"](self.dir), self.initial)
        self.send(self.uris[:-1])
        self.assertEqual(len(self.sub["load"](self.dir)), 4)
        self.assertEqual(self.dir.stat().st_mode & 0o777, 0o700)
        self.assertEqual(Path(self.paths[1]).stat().st_mode & 0o777, 0o600)
        self.send([], rollback=True)
        self.assertEqual(self.sub["load"](self.dir), self.initial)

    def test_pin_changed_active_even_on_repeated_refresh(self):
        new = [self.uris[0].replace("fake-0", "updated")] + self.uris[1:]
        self.send(new)
        after = self.sub["load"](self.dir)
        name = Path(self.paths[0]).name
        self.assertEqual(after[name], self.initial[name])
        self.assertEqual(len(after), 6)
        self.send(new)
        self.assertEqual(self.sub["load"](self.dir), after)
        self.wd.STATE_FILE.write_text(json.dumps(dict(config=self.paths[2], at=self.now)))
        self.send(new)
        self.assertEqual(len(self.sub["load"](self.dir)), 5)

    def test_failed_exchange_followup_restores_original(self):
        self.sub["forget"] = Mock(side_effect=OSError("full disk"))
        with self.assertRaises(OSError):
            self.send(self.uris[:-1])
        self.assertEqual(self.sub["load"](self.dir), self.initial)

    def test_concurrent_switch_aborts_refresh(self):
        self.sub["validate_profiles"].side_effect = lambda profiles: self.wd.STATE_FILE.write_text(
            json.dumps(dict(config=self.paths[1]))
        )
        with self.assertRaisesRegex(ValueError, "Selection"):
            self.send(self.uris[:-1])
        self.assertEqual(self.sub["load"](self.dir), self.initial)

    def test_no_insecure_download(self):
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            self.sub["fetch_entries"]("http://invalid.local/")


class Ranking(Fixture):
    def test_only_verified_recent_backups(self):
        self.opts["preferences"]["blocked_countries"] = ["RU"]
        self.record(0)
        self.record(1, cc=None)
        self.record(2, age=1300)
        self.record(3, cc="RU")
        self.record(4)
        pool = rec.standby(self.ranks(), self.opts, self.active)
        self.assertEqual([r["path"] for r in pool], [self.paths[4]])

    def test_preferred_order_and_stale_plan(self):
        self.record(1)
        self.record(2, cc="PL")
        self.opts["preferences"]["preferred_countries"] = ["PL"]
        rows = self.ranks()
        self.assertEqual(rows[0]["cc"], "PL")
        rec.publish(rows, self.opts, self.active)
        order, good = policy.plan(self.paths, self.opts)
        self.assertEqual(order[0], self.paths[2])
        self.assertEqual(good, set(self.paths[1:3]))
        Path(order[0]).write_text("{}")
        self.assertNotIn(order[0], policy.plan(self.paths, self.opts)[0])
        with patch.object(time, "time", return_value=self.now + 300):
            self.assertEqual(policy.plan(self.paths, self.opts), ([], set()))

    def test_transport_diversity(self):
        for i in [1, 2, 3]:
            self.record(i, ms=i * 100)
        self.items[self.paths[2]]["transport"] = "grpc"
        self.items[self.paths[1]]["host"] = self.active["host"]
        pool = rec.standby(self.ranks(), self.opts, self.active)
        self.assertEqual([r["path"] for r in pool], [self.paths[2], self.paths[3], self.paths[1]])

    def test_strategy_and_jitter(self):
        for i in range(6):
            self.record(1, ms=110 + 20 * i, age=i + 1, speed=1)
        self.record(2, ms=180, speed=40)
        stable = self.ranks()
        self.assertEqual(stable[0]["path"], self.paths[1])
        self.assertEqual(stable[0]["jitter"], 30)
        self.assertEqual(stable[0]["ms"], 160)
        self.assertEqual(self.ranks("fast")[0]["path"], self.paths[2])

    def test_expired_speed_failure_cooldown(self):
        self.record(1, speed=100, age=90000)
        self.record(1, ok=False)
        row = next(r for r in self.ranks() if r["path"] == self.paths[1])
        self.assertTrue(row["cooldown"])
        self.assertIsNone(row["speed"])
        self.assertNotEqual(
            agent.choose(self.ranks(), self.active, self.opts, self.now)["path"], row["path"]
        )

    def test_background_shutdown_and_replenish(self):
        for i in [1, 2, 3]:
            self.record(i, age=2)
        rows = self.ranks()
        self.assertIsNone(agent.choose(rows, self.active, self.opts, self.now))
        self.assertIsNotNone(agent.choose(rows, self.active, self.opts, self.now + 800))
        self.opts["failover"]["standby_servers"] = 0
        self.assertIsNone(agent.choose(rows, self.active, self.opts, self.now + 800))

    def test_failed_and_stale_trial_rejected(self):
        for result in [dict(ok=False, reason="busy"), dict(ok=True, id="wrong-id")]:
            rec.record(self.c, self.active, result, "standby")
        self.assertEqual(self.c.execute("select count(*) from trials").fetchone()[0], 0)

    def test_sidecar_quorum(self):
        client = probe2.Client(12345, "example")
        client.test = Mock(side_effect=[(88, None), (None, "timeout"), (100, None)])
        client.get = Mock(side_effect=OSError("geo unavailable"))
        result = client.check(["RU"], False)
        self.assertTrue(result["ok"])
        self.assertIsNone(result["country"])
        client.test = Mock(side_effect=[(88, None), (None, "TLS error"), (None, "TLS error")])
        self.assertFalse(client.check(["RU"], False)["ok"])


class Telemetry(Fixture):
    def tick(self, t, values=(1, 2), states=("active", "active", "abc")):
        return agent.tick(self.c, self.wd, self.items, self.opts, states, values, self.now + t)

    def test_ingest_once_and_power_off(self):
        self.tick(0)
        self.tick(5)
        status, messages = self.tick(10, None, ("inactive", "inactive", None))
        self.assertEqual(status, "stopped")
        self.assertEqual(messages, [])
        self.assertEqual(len(rec.recent(self.c)), 1)
        self.assertIn("Services stopped", [r["detail"] for r in ui.logs(self.c, 1, True)])

    def test_traffic_deltas_and_resets(self):
        self.tick(0, (1100, 620))
        self.tick(5, (1200, 640))
        self.tick(10, (300, 120))
        self.tick(15, (1000, 220), ("active", "active", "xyz"))
        self.tick(120, (1100, 235), ("active", "active", "xyz"))
        self.assertEqual(tuple(rec.traffic(self.c)), (100, 20, 5))
        self.assertIn("gap", [r["kind"] for r in ui.logs(self.c, 1)])

    def test_sleep_is_a_separate_event(self):
        self.tick(0)
        rec.save(self.c, "suspend_offset", rec.meta(self.c, "suspend_offset") - 120)
        self.tick(125)
        self.assertIn("sleep", [r["kind"] for r in ui.logs(self.c, 1)])
        self.assertNotIn("gap", [r["kind"] for r in ui.logs(self.c, 1)])

    def test_switch_notification_once_and_session_boundary(self):
        self.tick(0)
        self.tick(5)
        self.wd.STATE_FILE.write_text(json.dumps(dict(config=self.paths[1], at=self.now + 8)))
        self.wd.STATUS.write_text(
            json.dumps(
                dict(
                    config=self.paths[1],
                    updated=self.now + 9,
                    status="verified",
                    history=[[self.now + 9, True, 6]],
                )
            )
        )
        status, messages = self.tick(10)
        self.assertEqual(status, "verified")
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0][0], "switch")
        self.assertIn("6.0s", messages[0][1])
        self.assertEqual(self.tick(15)[1], [])
        self.assertEqual(rec.meta(self.c, "current")["seconds"], 5)
        self.assertEqual(
            self.c.execute("SELECT detail FROM events WHERE kind='session'").fetchone()[0], "5"
        )

    def test_failure_notification_rate_limit(self):
        self.tick(0)
        self.wd.STATUS.write_text(
            json.dumps(dict(config=self.paths[0], updated=self.now, status="down"))
        )
        self.assertEqual(self.tick(5)[1][0][0], "failure")
        self.wd.STATUS.write_text(
            json.dumps(dict(config=self.paths[0], updated=self.now, status="blocked"))
        )
        self.assertEqual(self.tick(10)[1], [])

    def test_notifications_disabled(self):
        with patch.object(agent.subprocess, "run") as run:
            self.opts["notifications"]["enabled"] = False
            agent.notify(self.opts, "switch", "x")
            self.opts["notifications"].update(enabled=True, notify_on_switch=False)
            agent.notify(self.opts, "switch", "x")
            run.assert_not_called()
            agent.notify(self.opts, "failure", "<fake>")
            run.assert_called_once()
            self.assertIn("&lt;fake&gt;", run.call_args.args[0])

    def test_report_and_db_exclude_secrets(self):
        self.tick(0)
        agent.catalog(self.c, self.wd, self.items, self.opts)
        rec.record(
            self.c,
            self.active,
            {"ok": True, "ip": "192.0.2.90", "token": "TOPSECRET", "ms": 90},
            "trial",
        )
        self.assertNotIn("TOPSECRET", "".join(self.c.iterdump()))
        self.assertNotIn("192.0.2.90", "".join(self.c.iterdump()))
        self.c.commit()
        self.output.truncate(0)
        self.output.seek(0)
        with patch.object(ui, "doctor", return_value=[]):
            ui.diagnostics(self.wd, Namespace(command="report", days=7))
        self.assertNotIn("private-", self.output.getvalue())
        self.assertNotIn("host0", self.output.getvalue())
        self.assertIn("Tunnel checks", self.output.getvalue())

    def test_history_retention_and_permissions(self):
        rec.event(self.c, "test", "old", at=self.now - 31 * rec.DAY)
        rec.event(self.c, "test", "new")
        self.record(1, age=32 * rec.DAY)
        rec.cleanup(self.c, 30)
        self.assertEqual([r["detail"] for r in ui.logs(self.c, 60)], ["new"])
        self.assertEqual(self.c.execute("select count(*) from trials").fetchone()[0], 0)
        self.assertEqual((self.base / "history.sqlite3").stat().st_mode & 0o777, 0o600)

    def test_live_frame(self):
        self.record(1)
        self.tick(0)
        self.c.commit()
        picture = "\n".join(ui.frame(self.wd, 78, False))
        for word in (
            "LIVE",
            "VERIFIED",
            "private-0",
            "tcp / tls",
            "110 ms",
            "STANDBY",
            "private-1",
            "EVENTS",
        ):
            self.assertIn(word, picture)
        self.assertNotIn("\x1b", picture)

    def test_settings_validate_and_write_only_on_success(self):
        def set_value(key, value):
            ui.settings(Namespace(command="settings", key=key, value=value, edit=False))

        set_value("preferences.preferred_countries", "pl,de")
        before = policy.SETTINGS.read_bytes()
        self.assertEqual(policy.settings()["preferences"]["preferred_countries"], ["PL", "DE"])
        for key, value in [
            ("preferences.blocked_countries", "PL"),
            ("history.retention_days", "0"),
            ("failover.strategy", "faster"),
            ("unknown.key", "0"),
        ]:
            with self.assertRaises(ValueError):
                set_value(key, value)
        self.assertEqual(before, policy.SETTINGS.read_bytes())
        set_value("preferences.preferred_countries", "")
        self.assertEqual(policy.settings()["preferences"]["preferred_countries"], [])
        self.assertEqual(policy.SETTINGS.stat().st_mode & 0o777, 0o600)

    def test_default_settings_document(self):
        self.assertEqual(
            (HERE / "settings.example.toml").read_text(), policy.as_toml(policy.DEFAULTS)
        )

    def test_unavailable_network_does_not_mark_backup_dead(self):
        self.wd.network_ready.return_value = False
        with patch.object(probe2, "measure", return_value=dict(ok=False, reason="timeout")):
            self.assertEqual(agent.measure_backup(self.wd, self.paths[1])["reason"], "offline")
