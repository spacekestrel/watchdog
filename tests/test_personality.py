# SPDX-License-Identifier: MPL-2.0
"""Simulated observations, reports and worker events. No network or real preferences."""

import json
import time
import unittest
from unittest.mock import patch

import jobs3
import personality3 as dog
import policy2 as policy
import records2 as rec
import screen3
import tui3
from tests import test_tui
from tests.test_v2 import Fixture


class Reactions(Fixture):
    def setUp(self):
        super().setUp()
        self.clock = self.enterContext(patch.object(dog.time, "monotonic", return_value=200))
        self.enterContext(patch.object(dog.random, "random", return_value=1))
        self.voice = dog.Personality()
        self.noon = time.mktime((2026, 12, 23, 12, 0, 0, 0, 0, -1))

    def observe(self, state="verified", ms=100, checks=(), events=(), at=None):
        self.voice.observe(state, ms, checks, events, at or self.noon, 30, self.noon - 2 * rec.DAY)
        return self.voice.caption()

    def race(self, result=None, *, n=1, preview=True, rc=0):
        return self.voice.finish(
            "hop",
            dict(best=n, preview=preview),
            {i: dict(ok=True, speed=41, ms=200) | (result or {}) for i in range(n)},
            0,
            rc,
            "",
        )

    def test_outage_and_recovery_only_once(self):
        self.assertEqual(self.observe(), "")
        self.assertIn("•ᴥ•", self.voice.dog())
        self.observe("offline")
        self.assertIn(";ᴥ;", self.voice.dog())
        self.observe("pending")
        self.assertIn("Reports of my death", self.observe())
        self.assertIn("ᵔᴥᵔ", self.voice.dog())
        self.clock.return_value += 70
        self.assertEqual(self.observe(), "")
        self.assertIn("•ᴥ•", self.voice.dog())

    def test_sleep_requires_continuous_coverage(self):
        rows = [
            dict(state="verified", at=self.noon - i, recovery=None) for i in range(rec.DAY, -1, -30)
        ]
        self.observe(checks=rows[1:])
        self.assertIn("-ᴥ-", self.voice.dog())
        self.assertFalse(self.voice.day)
        self.assertEqual(self.observe(checks=rows), "Suffering from success.")
        self.assertTrue(self.voice.day)
        rows[-50]["recovery"] = 2.0
        self.observe(checks=rows)
        self.assertFalse(self.voice.day)
        self.assertIn("•ᴥ•", self.voice.dog())
        self.assertFalse(dog.stable_seconds(rows[:-100], self.noon, 30))

    def test_late_night_only_on_open(self):
        self.assertIn("sleeping", self.observe(at=self.noon - 9 * 3600))
        self.clock.return_value += 130
        self.assertEqual(self.observe(at=self.noon - 9 * 3600 + 130), "")

    def test_cooldown_rotation_and_professional(self):
        first = self.voice.line("winner")
        self.assertEqual(self.voice.line("winner"), "")
        self.assertEqual(self.voice.line("hello", ambient=True), "")
        self.clock.return_value += 61
        self.assertNotEqual(first, self.voice.line("winner"))
        self.voice.cycle(1)
        self.assertIn("fuck", self.voice.line("winner"))
        self.clock.return_value += 9
        self.assertTrue(self.voice.line("winner"))
        self.voice.cycle(1)
        self.assertEqual(self.voice.mode, "Professional")
        for topic in dog.CHEEMS:
            self.assertEqual(self.voice.line(topic), "")
        for face in dog.FACES:
            self.assertIn("•ᴥ•", self.voice.dog(face))
        self.assertEqual(self.observe("down"), "")
        self.assertIn("•ᴥ•", self.voice.dog())

    def test_replay_does_not_repeat_refresh(self):
        events = [dict(at=self.noon - 1, kind="refresh", detail="validated")]
        self.assertEqual(self.observe(events=events), "")
        events.insert(0, dict(at=self.noon + 1, kind="refresh", detail="validated"))
        self.assertIn("Fresh meat", self.observe(events=events, at=self.noon + 2))
        self.clock.return_value += 80
        self.assertFalse(self.observe(events=events, at=self.noon + 82))

    def test_easter_eggs_require_real_measurements_and_seven_passes(self):
        self.assertEqual(self.race(dict(speed=69)), "Nice.")
        self.assertEqual(self.race(dict(ms=404)), "Latency not found.")
        self.assertEqual(self.observe(ms=420), "")  # Ambient cooldown.
        self.clock.return_value += 60
        self.observe(ms=81)
        self.assertEqual(self.observe(ms=420), "Blaze it.")
        self.assertIn("Perfectly balanced", self.race(n=7))
        self.clock.return_value += 65
        self.assertNotIn("Perfectly balanced", self.race(dict(speed=None), n=7))
        self.assertEqual(self.race(dict(speed=188)), "I am speed.")
        self.assertNotIn("Perfectly balanced", self.race(n=8))

    def test_five_committed_hops_only(self):
        for _ in range(6):
            self.race()
            self.race(preview=False, rc=1)
            self.race(preview=False, rc=130)
        self.assertFalse(self.voice.hops)
        self.race(preview=False)
        self.clock.return_value += 121
        for _ in range(4):
            self.assertNotIn("running", self.race(preview=False))
        self.assertEqual(self.race(preview=False), "Are we running from someone?")

    def test_comeback_bound_to_profile_and_preceding_trials(self):
        for i in (4, 3, 2):
            self.record(1, False, age=i)
        self.record(1, True, age=0)
        self.record(2, True, age=1)
        item = self.items[self.paths[1]]
        rec.record(self.c, item, dict(ok=True), "survey", self.now - 1)
        self.c.commit()
        self.assertEqual(jobs3.prior_failures(item, self.now + 1), 0)
        self.assertEqual(jobs3.prior_failures(self.items[self.paths[2]], self.now - 0.1), 0)
        prior = jobs3.prior_failures(item, self.now - 0.1)
        self.assertEqual(prior, 3)
        self.assertEqual(
            self.race(dict(prior_failures=prior), preview=False), "The redemption arc."
        )
        self.assertIn(
            "here we go again",
            self.voice.finish(
                "hop", {}, {0: dict(ok=False, prior_failures=2)}, None, 1, "TLS error"
            ),
        )


class DashboardPersonality(unittest.TestCase):
    def setUp(self):
        self.case = test_tui.Dashboard()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.a = self.case.a
        self.press = self.case.press
        self.a.start = tui3.App.start.__get__(self.a)
        self.job = self.enterContext(patch.object(jobs3, "Job")).return_value
        self.job.cancelled = self.job.authorized = False

    def draw(self, w=58, h=25):
        self.a.geometry = (w, h)
        return "\n".join(screen3.render(self.a, w, h).plain())

    def packet(self, kind, **event):
        self.a.packet(dict(kind=kind, **event))

    def test_saved_personality_does_not_change_hop_or_service_settings(self):
        self.assertEqual(self.a.voice.mode, "Cheems")
        old = json.dumps(dict(number=3, country="PL", mode=2))
        policy.write(tui3.preference_file(), old)
        self.press("4", "m")
        self.assertIn("‹ Cheems ›", self.draw())
        self.press("right")
        self.assertIn("‹ Unhinged ›", self.draw(42, 16))
        self.assertEqual(dog.Personality().mode, "Unhinged")
        self.assertIn("Wake the fuck up", self.draw())
        self.press("right")
        self.assertIn("‹ Professional ›", self.draw())
        self.assertNotIn("Wake the fuck up", self.draw())
        self.press("left", "h")
        self.assertEqual((self.a.number, self.a.country, self.a.mode), ("3", "PL", 2))
        self.assertEqual(tui3.preference_file().read_text(), old)
        self.assertFalse(policy.SETTINGS.exists())
        self.assertEqual((policy.STORE / "personality").stat().st_mode & 0o777, 0o600)
        policy.write(policy.STORE / "personality", "broken")
        self.assertEqual(dog.preference(), "Cheems")
        self.job.finish.assert_not_called()

    def test_server_messages_do_not_hide_reason_or_controls(self):
        policy.write(policy.SETTINGS, '[preferences]\nblocked_countries = ["RU"]\n')
        self.press("2", "enter")
        text = self.draw()
        self.assertIn("Already selected", text)
        self.assertIn("Bro, we live here.", text)
        self.assertIn("[Enter] Connect", text)
        self.press("h", "c", "r", "u", "enter")
        text = self.draw(42, 16)
        self.assertIn("BONK.", text)
        self.assertIn("blocked in Settings", text)
        self.assertIn("[Esc] Cancel", text)

    def test_diagnostics_comment_separate_from_report(self):
        for report, comment in [
            ("  ✓ Xray  active\n", "No bonks required."),
            ("  ! Xray  failed\n", "Bonk required."),
        ]:
            self.press("d")
            self.packet("report", text=report)
            self.packet("done", rc=0, message="")
            self.assertIn(comment, self.draw(42, 16))
            self.assertIn(report.strip(), self.draw())
            with patch.object(jobs3, "copy_report", return_value="Report copied") as copy:
                self.press("c", "esc")
                copy.assert_called_once_with(report)

    def test_failed_or_cancelled_switch_cannot_claim_victory(self):
        for code in (1, 130):
            self.a.start("hop", dict(best=2, preview=False))
            self.packet("queue", labels=["PL Poland", "DE Germany"])
            self.assertIn("◕ ᴥ ◕", self.draw())
            self.packet("result", index=0, result=dict(ok=False, reason="TLS error"))
            self.assertIn("ಠ ᴥ ಠ", self.draw())
            self.packet("result", index=1, result=dict(ok=True, speed=69))
            self.packet("winner", index=1)
            self.packet(
                "done",
                rc=code,
                message="Authentication needed to apply winner · selection unchanged",
            )
            text = self.draw(42, 16)
            for label in ("selection unchanged", "TLS error", "[Enter] Continue"):
                self.assertIn(label, text)
            for label in ("WINNER", "★", "Nice.", "Connected"):
                self.assertNotIn(label, text)
            self.press("enter")

    def test_benchmark_result_resize_and_scroll(self):
        self.a.start("hop", dict(best=7, preview=True))
        self.packet("queue", labels=[f"Server-{i}" for i in range(7)])
        for i in range(7):
            self.packet("result", index=i, result=dict(ok=True, speed=26 + i))
        self.packet("winner", index=6)
        self.packet("done", rc=0, message="")
        for w, h in ((42, 16), (50, 20), (75, 24), (130, 36)):
            text = self.draw(w, h)
            for label in (
                "WINNER",
                "Server-6",
                "Preview complete",
                "Perfectly balanced",
                "[Enter] Continue",
            ):
                self.assertIn(label, text)
            self.assertNotIn("Connected", text)
        self.press(*(["up"] * 6))
        self.assertIn("Server-0", self.draw(42, 16))
        self.assertIn("Server-6", self.draw(42, 16))
        self.press("enter")
        self.assertIsNone(self.a.popup)
