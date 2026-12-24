# SPDX-License-Identifier: MPL-2.0
"""Desktop UI tests. All connection and authentication operations use test doubles."""

import argparse
import json
import os
import re
import select
import subprocess
import time
from pathlib import Path
from unittest.mock import Mock, patch

import distribution as dist
import jobs3
import policy2 as policy
import records2 as rec
import screen3 as screen
import tui3
from tests.test_v2 import Fixture, module


class Dashboard(Fixture):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(dist, "MENU_STATE", self.base / "menu.json"))
        self.enterContext(patch.object(dist, "BOOT", self.base / "bin/watchdog"))
        self.enterContext(patch.dict(os.environ, XDG_DATA_HOME=str(self.base / "data")))
        self.cli = module("watchdog", "main")
        self.wd.BLOCKED_COUNTRIES = {"RU"}
        self.wd.network_ready.return_value = True
        self.wd.foreign_port_owner.return_value = None
        self.wd.remarks.side_effect = lambda path: Path(path).stem
        self.cli.update(
            load_watchdog=lambda: self.wd,
            check_switch_allowed=Mock(),
            ready_to_commit=Mock(return_value=True),
            deploy=Mock(side_effect=AssertionError("unexpected deploy")),
            isolated=Mock(side_effect=AssertionError("unexpected probe")),
            INTERACTIVE=False,
            USE_COLOR=False,
        )
        self.wd.candidates.return_value = self.paths
        rec.save(self.c, "tick", self.now)
        rec.save(self.c, "current", dict(state="verified", selected=self.now - 300))
        self.c.commit()
        self.a = tui3.App(self.cli)
        self.a.start = Mock()

    def press(self, *keys):
        for k in keys:
            self.a.key(k)

    def test_theme_switch_saves_only_the_theme(self):
        old = json.dumps(dict(number=3, mode=1, country="PL"))
        policy.write(tui3.preference_file(), old)
        self.press("4", "m", "right", "t")
        self.assertEqual(self.a.fields[self.a.cursor][1], "theme")
        self.assertEqual(self.a.theme, "Amber")
        self.assertIn("‹ Amber ›", "\n".join(screen.render(self.a, 70, 24).plain()))
        self.press("right")
        self.assertEqual(self.a.theme, "Classic")
        self.assertIn("‹ Classic ›", "\n".join(screen.render(self.a, 70, 24).plain()))
        self.assertEqual((policy.STORE / "theme").stat().st_mode & 0o777, 0o600)
        reopened = tui3.App(self.cli)
        self.assertEqual(reopened.theme, "Classic")
        self.assertEqual(reopened.voice.mode, "Unhinged")
        self.assertEqual(tui3.preference_file().read_text(), old)
        self.assertFalse(policy.SETTINGS.exists())
        self.press("left", "enter", " ")
        self.assertEqual(tui3.theme_preference(), "Amber")
        self.a.start.assert_not_called()

    def test_icon_shortcut_persistence_and_independent_preferences(self):
        self.press("4", "I")
        self.assertEqual(self.a.fields[self.a.cursor][1], "icon")
        self.assertEqual(self.a.icon, "Night Shift")
        self.assertFalse(dist.MENU_STATE.exists())
        for key, name in [
            ("left", "Unhinged"),
            ("right", "Night Shift"),
            ("right", "Fast Hop"),
            ("enter", "One Eye Open"),
            (" ", "Unhinged"),
        ]:
            self.press(key)
            self.assertEqual(self.a.icon, name)
            self.a.geometry = (42, 16)
            shown = "\n".join(screen.render(self.a, *self.a.geometry).plain())
            self.assertIn(f"‹ {name} ›", shown)
            self.assertIn("I Icon", shown)
            self.assertIn("menu icon · autosaved", shown)
            self.assertEqual(tui3.App(self.cli).icon, name)
        self.assertEqual(self.a.theme, "Amber")
        self.assertEqual(self.a.voice.mode, "Cheems")
        self.press("m", "right", "t", "right")
        self.assertEqual(tui3.App(self.cli).icon, "Unhinged")
        self.assertFalse(policy.SETTINGS.exists())
        self.a.start.assert_not_called()

    def test_icon_shortcut_respects_launcher_edits(self):
        self.press("4", "i", "right")
        entry = dist.menu_path(self.base / "data")
        entry.write_text("custom launcher")
        self.press("right")
        self.assertIn("Menu files changed", self.a.flash)
        self.assertEqual(self.a.icon, "Fast Hop")
        self.assertEqual(entry.read_text(), "custom launcher")

    def test_theme_file_fallback_and_save_failure(self):
        policy.write(policy.STORE / "theme", "bogus")
        self.assertEqual(tui3.theme_preference(), "Amber")
        self.press("4", "t")
        with patch.object(policy, "write", side_effect=OSError("read only")):
            self.press("right")
        self.assertEqual(self.a.theme, "Amber")
        self.assertIn("read only", self.a.flash)

    def test_amber_breakpoints_and_native_background(self):
        self.a.pool = [
            dict(label="PL  Backup-" + str(i), ms=201, at=self.now - 185, transport="grpc")
            for i in range(3)
        ]
        self.a.target = 3
        self.a.selected = self.now - 4320
        self.a.down, self.a.up, self.a.total_day = "1023.4 MiB/s", "987.6 KiB/s", "1023.4 GiB"
        self.a.downloads = [10, 4, 8]
        self.a.uploads = [4, 10, 9]
        self.a.passed = "99.9%"
        for w, h in ((42, 16), (54, 18), (70, 24), (83, 23), (84, 23), (90, 22), (155, 31)):
            with self.subTest(w=w, h=h):
                self.a.geometry = (w, h)
                frame = screen.render(self.a, w, h)
                lines = frame.plain()
                text = "\n".join(lines)
                self.assertEqual(any("LATENCY" in s and "TRAFFIC" in s for s in lines), w >= 84)
                self.assertNotIn("RECENT EVENTS", text)
                for label in (
                    "▌",
                    "CONNECTED",
                    "LATENCY",
                    "TRAFFIC",
                    self.a.down,
                    self.a.up,
                    self.a.total_day,
                    "3/3",
                    "Backup-0",
                    "Backup-1",
                    "Backup-2",
                    "[H] Hop",
                    "[D] Doctor",
                    "[Q] Quit",
                ):
                    self.assertIn(label, text)
                if w >= 70:
                    for label in (
                        "99.9% passed",
                        "[?] Help",
                        "Mode",
                        "Checked",
                        "3m ago",
                        "Session  1h 12m",
                    ):
                        self.assertIn(label, text)
                    if h <= 24:
                        self.assertIn("█▃▆", text)
                        self.assertIn("▃█▇", text)
                    else:
                        self.assertIn("Peak  10.0 B/s", text)
                        self.assertIn("STANDBY", text)
                self.assertNotIn("\x1b", text)
                styled = "".join(frame.lines(True))
                self.assertIn("38;2;", styled)
                self.assertNotIn("48;2;", styled)
                for line in frame.lines(False):
                    self.assertEqual(screen.length(line), w)

    def test_fullscreen_amber_uses_width_height_and_aligned_tabs(self):
        bounds = set()
        for key in "1234":
            self.press(key)
            frame = screen.render(self.a, 228, 53)
            lines = frame.plain()
            nav = next(y for y, line in enumerate(lines) if "[1] Overview" in line)
            end = next(y for y, line in enumerate(lines) if "[Q] Quit" in line)
            self.assertGreaterEqual(len(lines[nav].strip()), 200)
            self.assertGreaterEqual(len(lines[end].strip()), 200)
            self.assertGreaterEqual(end, 49)
            bounds.add((nav, end, len(lines[nav]), len(lines[end])))
            self.assertTrue(all(screen.length(line) == 228 for line in frame.lines(False)))
            if key == "4":
                self.assertIn(self.a.fields[0][3], "\n".join(lines))
        self.assertEqual(len(bounds), 1)
        self.a.start.assert_not_called()

    def test_fullscreen_charts_only_summarize_the_visible_measurements(self):
        self.a.latency = [5000] + [120, None, 200, 300] * 30
        self.a.downloads = [40000] + [0, None, 512, 2048] * 30
        self.a.uploads = [80000] + [0, None, 64, 128] * 30
        self.a.rate_times = [self.now - 5 * i for i in reversed(range(121))]
        self.a.check_times = [self.now - 30 * i for i in reversed(range(121))]
        self.a.pool = [
            {
                "label": "DE  Backup",
                "ms": 378,
                "at": self.now,
                "cc": "DE",
                "score": 83,
                "count": 7,
                "passed": 6,
            }
        ]
        frame = screen.render(self.a, 228, 53)
        text = "\n".join(frame.plain())
        for marker in (
            "Median  200 ms",
            "Peak  300 ms",
            "Peak  2.0 KiB/s",
            "Peak  128.0 B/s",
            "Backup",
            "Score",
            "83",
            "6/7",
            "378 ms",
        ):
            self.assertIn(marker, text)
        self.assertNotIn("5000 ms", text)
        self.assertNotIn("RECENT EVENTS", text.upper())
        self.assertEqual(len(re.findall(r"\d\d:\d\d – \d\d:\d\d", text)), 2)
        for tone in (screen.GOLD_FILL, screen.MINT_FILL):
            self.assertGreater(
                sum(any(style == tone for _, style in row) for row in frame.cells), 4
            )
        self.a.uploads = self.a.downloads = self.a.latency = []
        self.a.rate_times = self.a.check_times = []
        text = "\n".join(screen.render(self.a, 228, 53).plain())
        self.assertEqual(text.count("Waiting for readings"), 3)
        self.assertNotIn("Peak", text)

    def test_expanded_and_compact_amber_reserve_space_for_backups(self):
        self.a.down, self.a.up = "1000.2 KiB/s", "24.5 B/s"
        self.a.target = 6
        self.a.pool = [{"label": f"Spare {i}", "ms": 1200} for i in range(6)]
        for w in (42, 70, 83, 84, 119, 228, 320):
            for h in (24, 27, 28, 29, 30, 35, 36, 40, 53):
                with self.subTest(w=w, h=h):
                    lines = screen.render(self.a, w, h).plain()
                    text = "\n".join(lines)
                    for marker in (
                        "LATENCY",
                        "TRAFFIC",
                        self.a.up,
                        self.a.down,
                        "STANDBY",
                        "[H] Hop",
                    ):
                        self.assertIn(marker, text)
                    self.assertEqual(text.count("Spare "), 6)
                    self.assertTrue(any("[Q] Quit" in s for s in lines[-3:]))

    def test_amber_overlay_resizes_and_keeps_actions(self):
        self.a.label = "界" * 38
        self.press("h", "3")
        for w, h in ((42, 16), (53, 18), (54, 17), (54, 18), (90, 22), (124, 50), (228, 53)):
            frame = screen.render(self.a, w, h)
            text = "\n".join(frame.plain())
            framed = w >= 54 and h >= 18
            self.assertEqual("╭" in text, framed)
            self.assertEqual("╯" in text, framed)
            self.assertEqual(
                any(style == screen.SHADE for row in frame.cells for _, style in row), framed
            )
            for label in (
                "HOP",
                "Choose a route",
                "192 MiB",
                "[Enter] Connect",
                "[T] Test only",
                "[Esc] Cancel",
            ):
                self.assertIn(label, text)
            for line in frame.lines(False):
                self.assertEqual(screen.length(line), w)
        self.press("esc", "2", "/")
        self.assertIn("╭── SEARCH", "\n".join(screen.render(self.a, 90, 22).plain()))
        self.press("esc", "down", "enter")
        self.assertIn("╭── CONNECT", "\n".join(screen.render(self.a, 90, 22).plain()))
        self.press("esc", "4", "t", "right", "h")
        self.assertNotIn("╭", "\n".join(screen.render(self.a, 90, 22).plain()))
        self.a.start.assert_not_called()

    def test_traffic_sparklines_use_local_rates_and_skip_missing_intervals(self):
        self.a.geometry = (80, 24)
        self.c.executemany(
            "INSERT INTO traffic VALUES(?,?,?,?,?)",
            [
                (self.now - 600, None, 100, 100, 5),
                (self.now - 30, None, 200, 30, 5),
                (self.now - 5, None, 40, 300, 2),
                (self.now, None, 60, 90, 3),
            ],
        )
        self.a.traffic_samples(self.c, self.now, True)
        self.assertEqual(self.a.downloads, [40, None, 20, 20])
        self.assertEqual(self.a.rate_times, [self.now - 30, None, self.now - 5, self.now])
        self.assertEqual(self.a.uploads, [6, None, 150, 30])
        self.assertEqual(self.a.down, "20.0 B/s")
        for now, online in ((self.now + 19, True), (self.now, False)):
            self.a.traffic_samples(self.c, now, online)
            self.assertEqual(
                (self.a.down, self.a.up, self.a.downloads, self.a.uploads), ("—", "—", [], [])
            )

    def test_traffic_history_expands_with_the_chart(self):
        self.c.executemany(
            "INSERT INTO traffic VALUES(?,?,?,?,?)",
            [(self.now - 5 * i, None, i * 5, i * 10, 5) for i in range(150)],
        )
        for width, expected in ((228, 97), (90, 48), (228, 97)):
            self.a.geometry = (width, 53)
            self.a.traffic_samples(self.c, self.now, True)
            self.assertEqual(self.a.downloads, list(reversed(range(expected))))
            self.assertEqual(len(self.a.uploads), expected)
            self.assertEqual(self.a.rate_times[-1], self.now)

    def test_numeric_shortcut_and_memory(self):
        self.press("h", "3", "enter")
        self.a.start.assert_called_once()
        opts = self.a.start.call_args.args[1]
        self.assertEqual(opts["best"], 3)
        self.assertFalse(opts["preview"])
        self.assertEqual(tui3.preferences()["number"], 3)
        self.assertEqual(tui3.preference_file().stat().st_mode & 0o777, 0o600)
        self.press("esc", "h")
        self.assertEqual(self.a.number, "3")

    def test_large_sample_rejected_not_silently_truncated(self):
        self.press("h", "1", "2", "enter")
        self.assertEqual(self.a.number, "12")
        self.assertIn("between 1 and 4", self.a.error)
        self.a.start.assert_not_called()
        self.press("backspace", "t")
        options = self.a.start.call_args.args[1]
        self.assertTrue(options["preview"])
        self.assertEqual(options["best"], 1)

    def test_country_and_mode(self):
        self.press("H", "up", "right", "c", "i", "t", "t")
        opts = self.a.start.call_args.args[1]
        self.assertTrue(opts["stable"] and opts["preview"])
        self.assertEqual(opts["country"], "IT")
        self.press("esc", "h", "2", "*", "enter")
        opts = self.a.start.call_args.args[1]
        self.assertEqual(opts["best"], 2)
        self.assertIsNone(opts["country"])

    def test_blocked_country_and_cancel(self):
        self.a.opts["preferences"]["blocked_countries"] = ["RU"]
        self.press("h", "1", "c", "r", "u", "enter")
        self.assertIn("blocked", self.a.error)
        self.press("esc")
        self.a.start.assert_not_called()
        self.assertFalse(tui3.preference_file().exists())

    def test_arrows_multi_digit_and_preview(self):
        self.press("b", "left", "left", "enter")
        self.assertEqual(self.a.start.call_args.args[1]["best"], 3)
        self.assertTrue(self.a.start.call_args.args[1]["preview"])

    def test_filtered_server_mark_and_sort(self):
        self.press("2", "/", "p", "r", "i", "v", "a", "t", "e", "-", "2", "enter")
        self.assertEqual(len(self.a.rows), 1)
        self.press(" ", "esc", "s", "end", " ", "b", "enter")
        opts = self.a.start.call_args.args[1]
        self.assertTrue(opts["preview"])
        self.assertIn(self.paths[2], opts["picks"])
        self.assertEqual(len(opts["picks"]), 2)
        self.assertEqual(self.a.sort, "Speed")

    def test_direct_connect_confirmation(self):
        self.press("2", "enter")
        self.assertIsNone(self.a.popup)  # current
        self.press("down", "enter")
        self.assertEqual(self.a.popup, "confirm")
        self.press("esc")
        self.a.start.assert_not_called()
        self.press("enter", "enter")
        opts = self.a.start.call_args.args[1]
        self.assertEqual(list(opts["picks"]), [self.paths[1]])
        self.assertEqual(opts["best"], 0)

    def test_changed_selection_rejected(self):
        self.press("2", "down", " ", "down", " ", "enter", "enter")
        opts = self.a.start.call_args.args[1]
        path = self.paths[1]
        Path(path).write_bytes(Path(path).read_bytes() + b" ")
        with self.assertRaisesRegex(SystemExit, "selected profile changed"):
            self.cli["cmd_switch"](
                argparse.Namespace(command="hop", dry=False, verbose=False, **opts)
            )
        self.a.refresh()
        self.assertEqual(self.a.marked, {})
        self.cli["deploy"].assert_not_called()

    def test_history_search_and_graph(self):
        rec.event(self.c, "health", "Unusual event")
        self.c.execute(
            "INSERT INTO traffic VALUES(?,?,?,?,?)", (time.time() - 30, None, 200, 30, 5)
        )
        self.c.commit()
        self.press("3", "/", "U", "N", "u", "s", "u", "a", "l", "enter")
        self.assertEqual(len(self.a.log), 1)
        self.assertEqual(self.a.section, 1)
        self.press("right", "w")
        self.assertEqual(self.a.period, "7d")
        self.assertEqual(sum(v for v in self.a.series if v), 230)

    def test_settings_validate_and_persist(self):
        self.press("4", "down", "enter", "7", "enter")
        self.assertIn("0–6", self.a.error)
        self.assertFalse(policy.SETTINGS.exists())
        self.press("backspace", "2", "enter")
        self.assertEqual(policy.settings()["failover"]["standby_servers"], 2)
        self.press("down", "enter", "p", "l", ",", "d", "e", "enter")
        self.assertEqual(policy.settings()["preferences"]["preferred_countries"], ["PL", "DE"])
        self.press("home", "enter", "enter")
        self.assertEqual(policy.settings()["failover"]["strategy"], "fast")

    def test_setting_concurrent_edit(self):
        self.press("4", "down", "enter", "2")
        policy.write(policy.SETTINGS, "[failover]\nstandby_servers = 1\n")
        self.press("enter")
        self.assertIn("outside", self.a.error)
        self.assertEqual(policy.settings()["failover"]["standby_servers"], 1)

    def test_services_and_rollback_require_confirmation(self):
        self.press("v", "down", "down", "enter", "esc")
        self.assertIsNone(self.a.external)
        self.press("enter", "enter")
        self.assertEqual(self.a.external, ["stop", "--direct"])
        self.press("4")
        self.a.cursor = next(i for i, f in enumerate(self.a.fields) if f[1] == "rollback")
        self.press("enter", "esc")
        self.a.start.assert_not_called()

    def test_report_copy_only_on_request(self):
        with patch.object(jobs3, "copy_report", return_value="copied") as copy:
            self.a.show("Report", ["safe"], "safe")
            copy.assert_not_called()
            self.press("c", "esc", "?", "c")
            copy.assert_called_once_with("safe")

    def test_corrupt_ui_file_fallback(self):
        policy.write(tui3.preference_file(), "[123]")
        self.press("h")
        self.assertEqual(self.a.number, "5")

    def test_layouts_keys_and_control_characters(self):
        self.a.theme = "Classic"
        self.a.label = "First\033[31m\nsecond"
        for w, h in ((26, 8), (42, 16), (55, 18), (75, 24), (76, 20), (82, 24), (137, 48)):
            self.a.geometry = (w, h)
            for keys in [
                ("1",),
                ("h", "3"),
                ("esc", "2"),
                ("3",),
                ("right", "right"),
                ("4",),
                ("?",),
                ("esc",),
            ]:
                self.press(*keys)
                frame = screen.render(self.a, w, h)
                self.assertEqual(len(frame.cells), h)
                for line in frame.lines(False):
                    self.assertLessEqual(screen.length(line), w)
                    self.assertNotIn("\033", line)
                styled = frame.lines(True)
                self.assertEqual(screen.draw_lines(styled, styled), "")
                styles = set(re.findall(r"\x1b\[([0-9;]*)m", "".join(styled)))
                self.assertLessEqual(styles, {"0", "0;1", "0;2", "0;31", "0;32", "0;33"})
                self.assertNotRegex("".join(styled), "[╭╮╰╯│]")

    def test_original_cli_help_and_advanced_help(self):
        self.cli["print_art"] = Mock()
        self.cli["cmd_help"](None)
        self.assertIn("help --all", self.output.getvalue())
        self.assertNotIn("refresh --rollback", self.output.getvalue())
        self.cli["cmd_help"](argparse.Namespace(all=True))
        self.assertIn("refresh --rollback", self.output.getvalue())
        self.assertEqual(self.cli["print_art"].call_count, 2)

    def test_keyboard_preserves_split_input(self):
        kb = tui3.Keyboard()
        self.assertEqual(list(kb.read(b"\x1b[")), [])
        self.assertEqual(list(kb.read(b"B\x1b[A\x1b[C")), ["down", "up", "right"])
        text = "П".encode()
        self.assertEqual(list(kb.read(text[:1])), [])
        self.assertEqual(list(kb.read(text[1:])), ["П"])
        self.assertEqual(list(kb.read(b"\x1b[200~h7\r\x1b[201~")), [])
        self.assertEqual(list(kb.read(b"H7\r")), ["H", "7", "enter"])

    def run_job(self, preview, auth=True, cancel=False):
        self.cli["ready_to_commit"] = lambda: auth
        pathlog = self.base / "audit"
        pathlog.write_text("")

        def log(word):
            with pathlog.open("a") as f:
                f.write(word + "\n")

        def fake_probe(wd, path, args, source):
            log("probe")
            if cancel:
                time.sleep(4)
            rate = 20 if path == self.paths[2] else 5
            return dict(
                ok=True,
                country="PL",
                id=policy.fingerprint(path),
                ms=123,
                speed=rate,
                reason="ok",
                ip="192.0.2.3",
            )

        def fake_deploy(path, country, identity):
            log("deploy " + Path(path).name)
            self.wd.STATE_FILE.write_text(
                json.dumps(dict(config=path, country="PL", at=time.time()))
            )
            return subprocess.CompletedProcess([], 0, "", "")

        self.cli.update(isolated=fake_probe, deploy=fake_deploy)
        opts = dict(best=3, country="PL", stable=False, fast=False, picks=None, preview=preview)
        job = jobs3.Job(self.cli, "hop", opts)
        events = []
        try:
            while True:
                self.assertTrue(select.select([job.sock], [], [], 5)[0], "Worker timeout")
                event = job.recv()
                events.append(event)
                self.assertNotIn("192.0.2.3", str(event))
                if cancel and event["kind"] == "start":
                    job.cancel()
                if event["kind"] == "authorize":
                    job.sock.send(b"y")
                if event["kind"] == "done":
                    break
        finally:
            job.finish()
        return events, pathlog.read_text()

    def test_forked_worker_preview_never_authenticates(self):
        events, log = self.run_job(True)
        self.assertNotIn("authorize", [e["kind"] for e in events])
        self.assertEqual(log, "probe\n" * 3)
        self.assertEqual(events[-1]["rc"], 0)

    def test_forked_worker_applies_only_winner(self):
        events, log = self.run_job(False)
        self.assertEqual(events[-1]["rc"], 0)
        self.assertEqual(log, "probe\n" * 3 + "deploy " + Path(self.paths[2]).name + "\n")
        self.assertEqual([e["index"] for e in events if e["kind"] == "winner"], [1])

    def test_auth_declined_preserves_selection(self):
        events, log = self.run_job(False, auth=False)
        self.assertEqual(events[-1]["rc"], 1)
        self.assertNotIn("deploy", log)

    def test_progress_cancel_no_commit(self):
        with self.cli["cancel"].handle():
            events, log = self.run_job(False, cancel=True)
        self.assertNotIn("deploy", log)
        self.assertEqual(events[-1]["rc"], 130)

    def test_minimal_dashboard_at_reference_and_minimum_sizes(self):
        self.a.theme = "Classic"
        self.a.pool = [dict(label=f"Backup-{i}", ms=100 + i) for i in range(3)]
        self.a.target = 3
        self.a.down, self.a.up, self.a.total_day = "1023.4 MiB/s", "987.6 KiB/s", "1023.4 GiB"
        for w, h in [(42, 16), (46, 17), (58, 25), (80, 24), (145, 45)]:
            with self.subTest(w=w, h=h):
                lines = screen.render(self.a, w, h).plain()
                text = "\n".join(lines)
                sections = [
                    "CONNECTED",
                    "LATENCY",
                    "TRAFFIC",
                    "STANDBY",
                    "[H] Hop",
                ]
                self.assertNotIn("RECENT EVENTS", text.upper())
                positions = [text.index(name) for name in sections]
                self.assertEqual(positions, sorted(positions))
                for label in (
                    "↓ 1023.4 MiB/s",
                    "↑ 987.6 KiB/s",
                    "Total  1023.4 GiB",
                    "3/3",
                    "[B] Benchmark",
                    "[D] Doctor",
                    "[Q] Quit",
                ):
                    self.assertIn(label, text)
                for i in range(3):
                    self.assertIn(f"Backup-{i}", text)
                if h == 25:
                    self.assertRegex(
                        lines[2], r"\[1\] Overview +\[2\] Servers +\[3\] History +\[4\] Settings"
                    )
                    footer = next(i for i, line in enumerate(lines) if "[H] Hop" in line)
                    self.assertEqual(lines[3].strip(), lines[footer - 1].strip())
                    self.assertEqual(
                        footer, next(i for i, line in enumerate(lines) if "Backup-2" in line) + 3
                    )
        self.press("h", "7")
        footer = screen.render(self.a, 42, 16).plain()[-1]
        for label in ("[Enter] Connect", "[T] Test only", "[Esc] Cancel"):
            self.assertIn(label, footer)

    def test_recent_events_are_in_history_and_searchable(self):
        rec.event(self.c, "refresh", "validated", at=self.now - 10)
        rec.event(self.c, "standby", "ok", at=self.now - 2)
        self.c.commit()
        self.a.refresh()

        def render(w=58, h=25):
            return "\n".join(screen.render(self.a, w, h).plain())

        for summary in ("Subscription checked", "Backup verified"):
            self.assertNotIn(summary, render())
        self.press("3", "right")
        history = render()
        self.assertIn("› Recent Events", history)
        self.assertLess(history.index("Backup verified"), history.index("Subscription checked"))
        self.assertIn("› Recent", render(42, 16))
        self.press("1", "l", "enter")
        self.assertEqual(self.a.title, "EVENT")
        self.assertIn("STANDBY", self.a.body)
        self.press("esc", "/", *"Backup verified", "enter")
        self.assertEqual([event["kind"] for event in self.a.log], ["standby"])
        self.press("esc", "right")
        self.assertIn("TRANSFER", render())

    def test_shortcut_row_stays_put_as_backups_arrive(self):
        self.a.target = 6
        for w, h in ((42, 16), (58, 25), (110, 50)):
            positions = set()
            for n in range(7):
                self.a.pool = [dict(label=f"Spare {i}", ms=100 + i) for i in range(n)]
                lines = screen.render(self.a, w, h).plain()
                positions.add(next(i for i, line in enumerate(lines) if "[H] Hop" in line))
                self.assertEqual(
                    sum("Spare " in line for line in lines), min(n, 5 if h == 16 else 6)
                )
            self.assertEqual(len(positions), 1)

    def test_steady_latency_stays_low_and_missing_samples_stay_visible(self):
        canvas = screen.Canvas(6, 3)
        screen.plot(canvas, 0, 0, 6, 1, [None] + [250] * 5, relative=True)
        screen.plot(canvas, 0, 1, 6, 1, [250] * 5 + [650], relative=True)
        screen.plot(canvas, 0, 2, 6, 1, [0, 100, 100, 100, 100, 100])
        self.assertEqual(canvas.plain(), ["·▂▂▂▂▂", "▁▁▁▁▁█", "▁█████"])

    def test_terminal_without_colors_marks_active_page(self):
        self.press("3")
        frame = screen.render(self.a, 80, 24, plain=True)
        self.assertIn("›[3] History", frame.plain()[2])
        self.assertNotIn("\x1b", "".join(frame.lines(False)))

    def test_wrapped_diagnostics_scroll_and_resize(self):
        self.a.geometry = (42, 16)
        body = ["First line", "界" * 200 + " final line"]
        self.a.show("DIAGNOSTICS", body, "\n".join(body))
        self.press("end")
        text = "\n".join(screen.render(self.a, 42, 16).plain())
        self.assertIn("final line", text)
        self.assertIn("[C] Copy report", text)
        self.assertIn("[Esc] Close", text)
        self.assertNotIn("…", text)
        self.a.geometry = (110, 30)
        text = "\n".join(screen.render(self.a, 110, 30).plain())
        self.assertIn("First line", text)
        self.assertIn("final line", text)
        self.assertEqual(self.a.report, "\n".join(body))

    def test_rates_and_daily_total_use_different_windows(self):
        self.c.executemany(
            "INSERT INTO traffic VALUES(?,?,?,?,?)",
            [
                (self.now - 90000, None, 10240, 0, 1),
                (self.now - 100, None, 1024, 0, 5),
                (self.now, None, 2048, 1024, 2),
            ],
        )
        self.c.commit()
        self.a.refresh()
        self.assertEqual(
            (self.a.down, self.a.up, self.a.total_day), ("1.0 KiB/s", "512.0 B/s", "4.0 KiB")
        )
        self.a.geometry = (180, 40)
        self.press("3", "right", "right")
        self.assertGreater(len(self.a.series), 150)
        for theme in ("Amber", "Classic"):
            self.a.theme = theme
            self.a.refresh()
            self.assertEqual(len(self.a.series), screen.page_width(theme, 2, 180) - 4)
            self.assertEqual(sum(value or 0 for value in self.a.series), 4096)
        self.assertEqual(len(self.a.series), screen.PAGE_WIDTHS[2] - 4)

    @patch.dict(os.environ, VTE_VERSION="8400")
    def test_flag_prefix_vte_fallback(self):
        self.a.label = "🇵🇱 Польша NEW"
        for theme, prefix in (("Classic", "PL "), ("Amber", "PL  ")):
            self.a.theme = theme
            self.assertIn(prefix + "Польша NEW", "\n".join(screen.render(self.a, 80, 24).plain()))
        self.assertEqual(screen.clean("🇩🇪Германия 4"), "DE Германия 4")
        self.assertEqual(screen.clean("🇵🇱   Poland"), "PL Poland")

    @patch.dict(os.environ, VTE_VERSION="", TERM_PROGRAM="wezterm")
    def test_supported_terminals_keep_flag(self):
        self.assertEqual(screen.clean("🇵🇱 Poland"), "🇵🇱 Poland")
