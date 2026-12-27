# SPDX-License-Identifier: MPL-2.0
"""Offline regression tests. All switches use temporary files and fake restarts."""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


class Tests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location(
            "wd", Path(__file__).resolve().parents[1] / "src/xray-watchdog.py"
        )
        w = self.w = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(w)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        w.BASE = tmp.name
        for key in (
            "STATE_FILE",
            "ACTIVE_CONFIG",
            "SURVEY_FILE",
            "BACKUP",
            "PENDING",
            "GOOD",
            "LOCK",
            "STATUS",
        ):
            setattr(w, key, tmp.name + "/" + key)
        w.CONFIG_DIR = tmp.name
        self.a, self.b = [tmp.name + "/" + x + ".json" for x in ("a", "b")]
        for p in (self.a, self.b):
            Path(p).write_text(json.dumps(dict(remarks=p, outbounds=[dict(protocol="vless")])))
        Path(w.ACTIVE_CONFIG).write_bytes(b"old")
        w.save_state(self.a, "PL")
        w.share_credentials = lambda: None
        w.network_ready = lambda: True
        w.foreign_port_owner = lambda: None
        w.restart = Mock()
        w.log = Mock()
        w.SETTLE_DELAY = 0
        w.preflight = lambda path: dict(ok=True)
        w.awake_clock = lambda: 0
        settings = patch.object(w.policy, "SETTINGS", Path(tmp.name) / "settings.toml")
        settings.start()
        self.addCleanup(settings.stop)
        manual = patch.object(w.policy, "MANUAL_ONLY", Path(tmp.name) / "manual-only")
        manual.start()
        self.addCleanup(manual.stop)
        w.configure()
        store = patch.object(w.policy, "STORE", Path(tmp.name))
        store.start()
        self.addCleanup(store.stop)
        plan = patch.object(w.policy, "PLAN", Path(tmp.name) / "plan")
        plan.start()
        self.addCleanup(plan.stop)
        actual = w.atomic
        w.atomic = lambda path, data, mode=0o644, group=None: actual(path, data, mode)
        uid = patch.object(w.os, "geteuid", return_value=1000)
        uid.start()
        self.addCleanup(uid.stop)
        run = patch.object(w.subprocess, "run")
        self.run = run.start()
        self.addCleanup(run.stop)

    def test_rollback(self):
        self.w.BLOCKED_COUNTRIES = {"RU"}
        w = self.w
        w.probe = lambda: False
        w.verify = lambda: (False, "RU")
        self.assertFalse(w.rotate(self.a)[0])
        self.assertEqual(Path(w.ACTIVE_CONFIG).read_bytes(), b"old")
        self.assertEqual(w.last_config(), self.a)
        self.assertFalse(Path(w.PENDING).exists())
        self.assertNotIn(self.b, w.candidates(self.a))

    def test_success(self):
        w = self.w
        w.verify = lambda: (True, "DE")
        self.assertTrue(w.rotate(self.a, self.b)[0])
        self.assertEqual(w.last_config(), self.b)
        self.assertEqual(Path(w.GOOD).read_bytes(), Path(w.ACTIVE_CONFIG).read_bytes())
        self.assertEqual(self.run.call_args.args[0][2], "-test")

    def test_interrupt(self):
        w = self.w
        Path(w.PENDING).write_bytes(Path(w.STATE_FILE).read_bytes())
        Path(w.BACKUP).write_bytes(b"original")
        w.save_state(self.b, "DE")
        w.restore()
        self.assertEqual(Path(w.ACTIVE_CONFIG).read_bytes(), b"original")
        self.assertEqual(w.last_config(), self.a)

    def test_invalid(self):
        w = self.w
        Path(self.b).write_text("{")
        self.assertNotIn(self.b, w.candidates(None))
        self.assertFalse(w.rotate(self.a, self.b)[0])
        w.restart.assert_not_called()

    def test_xray_rejects(self):
        w = self.w
        self.run.side_effect = w.subprocess.CalledProcessError(1, "test")
        self.assertFalse(w.rotate(self.a, self.b)[0])
        w.restart.assert_not_called()

    def test_majority(self):
        w = self.w
        w.fetch = lambda url: None if url == w.PROBE_URL else ""
        self.assertTrue(w.probe())
        w.fetch = lambda url: "" if url == w.PROBE_URL else None
        self.assertFalse(w.probe())

    def test_geo(self):
        w = self.w
        w.fetch = Mock(side_effect=['{"country":"PL"}', None, '{"country":"DE"}'])
        with patch.object(w.time, "monotonic", return_value=0) as clock:
            for _ in range(2):
                self.assertEqual(w.country_of("192.0.2.1"), "PL")
            self.assertEqual(w.fetch.call_count, 1)
            clock.return_value = 601
            self.assertEqual(w.country_of("192.0.2.1"), "DE")

    def test_unknown(self):
        w = self.w
        w.probe = lambda: True
        w.exit_info = Mock(return_value=(None, None))
        self.assertEqual(w.verify(), (True, None))
        w.exit_info.reset_mock()
        with (
            patch.object(w.time, "monotonic", side_effect=[0, 0, 0, 30, 30, 30]),
            patch.object(w.time, "sleep", side_effect=[None, KeyboardInterrupt]) as pause,
        ):
            with self.assertRaises(KeyboardInterrupt):
                w.main()
        pause.assert_called_with(30)
        self.assertEqual(w.exit_info.call_count, 2)
        w.restart.assert_not_called()

    def test_rank(self):
        w = self.w
        w.remember(self.b, True, "PL", 3600, 100)
        self.assertEqual(w.candidates(None)[0], self.b)
        w.remember(self.b, False, None)
        self.assertEqual(w.candidates(None)[0], self.a)

    def test_restart_failure(self):
        w = self.w
        w.restart.side_effect = [w.subprocess.CalledProcessError(1, "restart"), None]
        self.assertFalse(w.rotate(self.a, self.b)[0])
        self.assertEqual(w.restart.call_count, 2)
        self.assertEqual(Path(w.ACTIVE_CONFIG).read_bytes(), b"old")

    def test_mid_switch_offline(self):
        w = self.w
        w.probe = lambda: False
        Path(w.BASE + "/c.json").write_bytes(Path(self.b).read_bytes())
        w.network_ready = Mock(side_effect=[True, True, False])
        w.verify = lambda: (False, None)
        self.assertFalse(w.rotate(self.a)[0])
        self.assertEqual(Path(w.ACTIVE_CONFIG).read_bytes(), b"old")
        self.assertEqual(w.last_config(), self.a)

    def test_standby(self):
        w = self.w
        w.foreign_port_owner = lambda: "Happ"
        self.assertFalse(w.rotate(self.a)[0])
        w.restart.assert_not_called()

    def test_stats(self):
        w = self.w
        w.report("down", None, True)
        w.report("verified", "PL", True, 6)
        self.assertEqual(len(w.load_json(w.STATUS, {})["history"]), 2)

    def test_group_support_tracks_the_monitor_not_the_supervisor(self):
        rt = self.w.runtime
        with patch.object(rt, "request", side_effect=lambda _: {"xray-watchdog": "active"}):
            self.assertFalse(rt.status().get("server_groups"))
            with rt.lock("server-groups.lock"):
                self.assertTrue(rt.status().get("server_groups"))
                with patch.object(rt, "request", return_value={"xray-watchdog": "inactive"}):
                    self.assertFalse(rt.status().get("server_groups"))
            self.assertFalse(rt.status().get("server_groups"))

    def group_profiles(self):
        w = self.w
        self.c = w.BASE + "/c.json"
        self.other = w.BASE + "/other.json"
        for path in (self.a, self.b, self.c, self.other):
            Path(path).write_text(
                json.dumps(
                    dict(
                        remarks=path,
                        outbounds=[
                            dict(
                                protocol="vless",
                                settings=dict(address="example.invalid"),
                                streamSettings={},
                            )
                        ],
                    )
                )
            )
        return dict(
            id="d" + "0" * 32,
            auto=False,
            members=[w.policy.fingerprint(p) for p in (self.a, self.b, self.c)],
        )

    def test_group_only_manual_fast_and_exhausted(self):
        w = self.w
        group = self.group_profiles()
        w.remember(self.b, True, "DE", delay=305)
        w.remember(self.c, True, "DE", delay=115)
        w.remember(self.other, True, "FR", delay=5)
        self.assertEqual(list(w.group_order(group, w.configs(), self.a, False)), [self.b, self.c])
        group["auto"] = True
        self.assertEqual(list(w.group_order(group, w.configs(), self.a, False)), [self.c, self.b])
        w.save_state(self.a, "PL", group)
        w.preflight = Mock(return_value=dict(ok=False, reason="unreachable"))
        self.assertFalse(w.rotate(self.a)[0])
        self.assertEqual([x.args[0] for x in w.preflight.call_args_list], [self.c, self.b])
        self.assertEqual(w.load_json(w.STATE_FILE, {})["group"], group)
        w.restart.assert_not_called()

    def test_group_never_widens_after_refresh_or_invalid_data(self):
        w = self.w
        group = self.group_profiles()
        w.save_state(self.a, "PL", group)
        Path(self.b).unlink()
        Path(self.c).write_bytes(Path(self.other).read_bytes())
        w.preflight = Mock()
        self.assertFalse(w.rotate(self.a)[0])
        w.save_state(self.a, "PL", dict(group, members=[]))
        self.assertFalse(w.rotate(self.a)[0])
        w.preflight.assert_not_called()
        w.restart.assert_not_called()

    def test_group_rejects_metered_blocked_and_changed_id(self):
        w = self.w
        group = self.group_profiles()
        cfg = json.loads(Path(self.c).read_text())
        cfg["watchdogMetered"] = True
        Path(self.c).write_text(json.dumps(cfg))
        group["members"][2] = w.policy.fingerprint(self.c)
        w.save_state(self.a, "PL", group)
        self.assertFalse(w.group_order(group, w.configs(), self.a, True))
        w.preflight = Mock(return_value=dict(ok=True, id=w.policy.fingerprint(self.other)))
        self.assertFalse(w.rotate(self.a)[0])
        w.preflight.assert_called_once_with(self.b)
        w.BLOCKED_COUNTRIES = {"DE"}
        w.remember(self.b, True, "DE")
        self.assertFalse(w.rotate(self.a)[0])
        w.preflight.assert_called_once_with(self.b)
        w.restart.assert_not_called()

    def test_group_rollback_and_explicit_switch(self):
        w = self.w
        group = self.group_profiles()
        w.save_state(self.a, "PL", group)
        w.preflight = lambda path: dict(ok=True, id=w.policy.fingerprint(path))
        w.probe = lambda: False
        w.verify = lambda: (False, None)
        self.assertFalse(w.rotate(self.a)[0])
        self.assertEqual(w.load_json(w.STATE_FILE, {})["group"], group)
        self.assertEqual(Path(w.ACTIVE_CONFIG).read_bytes(), b"old")
        w.verify = lambda: (True, "NL")
        self.assertTrue(w.rotate(self.a, self.other)[0])
        self.assertNotIn("group", w.load_json(w.STATE_FILE, {}))

    def test_isolated_failures_are_bounded(self):
        w = self.w
        for n in range(10):
            Path(w.BASE + f"/p{n}.json").write_bytes(Path(self.b).read_bytes())
        w.preflight = Mock(return_value=dict(ok=False, reason="TLS error"))
        w.OPTIONS = w.policy.validate({"failover": {"max_consecutive_failures": 3}})
        self.assertFalse(w.rotate(self.a)[0])
        self.assertEqual(w.preflight.call_count, 3)
        w.restart.assert_not_called()

    def test_suspend_mid_preflight(self):
        w = self.w
        w.awake_clock = Mock(side_effect=[0, 0, 120])
        self.assertFalse(w.rotate(self.a)[0])
        w.restart.assert_not_called()

    def test_recovered_before_replacement(self):
        w = self.w
        w.probe = lambda: True
        self.assertFalse(w.rotate(self.a)[0])
        w.restart.assert_not_called()

    def test_wrong_country_rolls_back(self):
        w = self.w
        w.verify = lambda: (True, "NL")
        self.assertFalse(w.rotate(self.a, self.b, "PL")[0])
        self.assertEqual(w.last_config(), self.a)
        self.assertEqual(Path(w.ACTIVE_CONFIG).read_bytes(), b"old")
        self.assertEqual(w.restart.call_count, 2)

    def test_changed_profile_rejected(self):
        w = self.w
        self.assertFalse(w.rotate(self.a, self.b, expected_id="stale")[0])
        w.restart.assert_not_called()

    def test_offline_never_rotates(self):
        w = self.w
        w.probe = lambda: False
        w.network_ready = lambda: False
        w.network_issue = "DNS unavailable"
        w.rotate = Mock()
        with patch.object(w.time, "sleep", side_effect=[None, KeyboardInterrupt]):
            with self.assertRaises(KeyboardInterrupt):
                w.main()
        self.assertEqual(w.load_json(w.STATUS, {})["status"], "DNS unavailable")
        w.restart.assert_not_called()
        w.rotate.assert_not_called()

    def test_daemon_crash_restarts_same_profile(self):
        w = self.w
        w.probe = Mock(side_effect=[False, False, True])
        w.xray_main_pid = lambda: None
        w.exit_info = lambda: ("192.0.2.1", "PL")
        w.rotate = Mock()
        with patch.object(w.time, "sleep", side_effect=[None, None, KeyboardInterrupt]):
            with self.assertRaises(KeyboardInterrupt):
                w.main()
        self.assertEqual(w.load_json(w.STATUS, {})["status"], "verified")
        w.restart.assert_called_once()
        w.rotate.assert_not_called()

    def test_manual_mode_reports_outage_without_rotating(self):
        w = self.w
        w.policy.MANUAL_ONLY.touch()
        w.xray_main_pid = lambda: 12
        w.probe = lambda: False
        w.rotate = Mock()
        with patch.object(w.time, "sleep", side_effect=[None, KeyboardInterrupt]):
            with self.assertRaises(KeyboardInterrupt):
                w.main()
        self.assertEqual(w.load_json(w.STATUS, {})["status"], "down")
        w.rotate.assert_not_called()

    def test_manual_mode_still_enforces_exit_blocks(self):
        w = self.w
        w.policy.MANUAL_ONLY.touch()
        w.policy.write(w.policy.SETTINGS, '[preferences]\nblocked_countries = ["PL"]\n')
        w.probe = lambda: True
        w.exit_info = lambda: ("192.0.2.1", "PL")
        w.rotate = Mock(return_value=(True, "DE"))
        with patch.object(w.time, "sleep", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                w.main()
        w.rotate.assert_called_once_with(self.a, force_country=True)

    def test_backoff(self):
        w = self.w
        w.xray_main_pid = lambda: 12
        w.rotate = Mock(return_value=(False, None))
        w.probe = lambda: False
        with patch.object(w.time, "sleep", side_effect=[None, None, None, KeyboardInterrupt]):
            with self.assertRaises(KeyboardInterrupt):
                w.main()
        w.rotate.assert_called_once()
        self.assertIn("backoff", [e[1] for e in w.events])

    def test_no_observer_report_growth(self):
        w = self.w
        for i in range(40):
            w.event("test", str(i))
            w.report("verified", "PL", True)
        d = w.load_json(w.STATUS, {})
        self.assertEqual(len(d["observations"]), 16)
        self.assertEqual(len(d["events"]), 32)
        self.assertEqual(len(d["history"]), 16)


if __name__ == "__main__":
    unittest.main()
