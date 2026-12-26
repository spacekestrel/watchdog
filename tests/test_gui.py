# SPDX-License-Identifier: MPL-2.0
"""Headless coverage. No graphical packages or real home required."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import gui_model as model
import policy2 as policy


class GuiTests(unittest.TestCase):
    def test_portals_ignore_stale_or_unrelated_traffic(self):
        data = model.Demo().read()
        data.update(traffic=[(100, 987, 321)], selected=98)
        self.assertEqual(model.current_rates(data, 101), (987, 321))
        for now in (99, 115):
            self.assertIsNone(model.current_rates(data, now))
        for changes in (
            dict(same_route=False),
            dict(selected=101),
            dict(status="offline"),
            dict(traffic=[]),
        ):
            self.assertIsNone(model.current_rates(dict(data, **changes), 102))

    def test_portals_follow_each_direction_independently(self):
        data = model.Demo().read()
        self.assertEqual(model.portal_state(data, None)["levels"], (0, 0))
        self.assertEqual(model.portal_state(data, (0, 0))["levels"], (0, 0))
        slow = model.portal_state(data, (7000, 0))["levels"]
        fast = model.portal_state(data, (900000, 0))["levels"]
        self.assertGreater(fast[0], slow[0])
        self.assertEqual(fast[1], 0)
        self.assertEqual(model.portal_state(data, (0, 900000))["levels"], fast[::-1])
        for mode in ("Unhinged", "Professional", "Cheems"):
            online = dict(data, status="unverified", mode=mode)
            self.assertEqual(model.portal_state(online, (1e10, 4))["levels"], (7, 1))
        for status in ("blocked", "down", "offline", "stopped"):
            state = model.portal_state(dict(data, status=status), (900000, 12345))
            self.assertFalse(state["online"])
            self.assertEqual(state["lost"], status != "stopped")
            self.assertEqual(state["levels"], (0, 0))

    def test_portal_pixels_travel_in_opposite_directions_and_stop(self):
        try:
            import cairo
        except ImportError:
            self.skipTest("Cairo is an optional dependency")
        import gui_office as portals

        def lanes(frame, levels, online=True):
            image = cairo.ImageSurface(cairo.FORMAT_ARGB32, 109, 31)
            portals.render(
                cairo.Context(image),
                109,
                31,
                online=online,
                lost=False,
                levels=levels,
                frame=frame,
                change=100,
            )
            pixels = memoryview(image.get_data()).cast("I")
            # Ignore the two rims. Track visible blocks in each half.
            return tuple(
                [x for x in range(24, 85) if any(pixels[y * 109 + x] for y in rows)]
                for rows in (range(15), range(16, 31))
            )

        self.assertEqual(lanes(0, (0, 0)), ([], []))
        self.assertEqual(lanes(0, (7, 7), False), ([], []))
        down, up = lanes(0, (1, 1))
        later_down, later_up = lanes(1, (1, 1))
        self.assertGreater(max(later_down), max(down))
        self.assertLess(min(later_up), min(up))
        self.assertEqual(lanes(0, (1, 0)), (down, []))
        self.assertEqual(lanes(0, (0, 1)), ([], up))

    def test_mascot_uses_fresh_readings_and_respects_mode(self):
        data = dict(model.Demo().read(), delay=120, mode="Unhinged")
        self.assertEqual(model.portal_state(data, None)["state"], "work")
        self.assertEqual(model.portal_state(data, (0, 0))["state"], "idle")
        self.assertEqual(model.portal_state(data, (0, 6000))["mode"], "Unhinged")
        self.assertEqual(model.portal_state(dict(data, delay=800), (0, 6000))["state"], "slow")
        self.assertEqual(model.portal_state(data, (0, 6000), True)["state"], "checking")
        self.assertEqual(model.portal_state(dict(data, status="down"), None, True)["state"], "lost")

    def test_mascot_reactions_expire_and_do_not_override_disconnection(self):
        try:
            import gui_office as art
        except ImportError:
            self.skipTest("Cairo is an optional dependency")
        self.assertEqual(art.reaction("work", 0, art.SHADE_TIME - 1), "success")
        self.assertEqual(art.reaction("work", 0, art.SHADE_TIME), "work")
        self.assertEqual(art.reaction("slow", 0, 100), "slow")
        self.assertEqual(art.reaction("slow", 3 * art.FPS, 100), "work")
        self.assertEqual(art.reaction("idle", 10 * art.FPS - 1, 300), "work")
        self.assertEqual(art.reaction("idle", 10 * art.FPS, 300), "nap")
        for state in ("checking", "stopped", "lost"):
            self.assertEqual(art.reaction(state, 0, 1), state)

        def taps(level):
            return sum(any(art.paws(n, level, "work", False)) for n in range(125))

        self.assertEqual(taps(0), 0)

        def changes(level):
            seq = [art.paws(n, level, "work", False) for n in range(250)]
            return sum(a != b for a, b in zip(seq, seq[1:], strict=False))

        self.assertLess(changes(1), changes(4))
        self.assertLess(changes(4), changes(7))

    def test_night_shift_respects_motion_and_portal_only_fallback(self):
        try:
            import cairo
        except ImportError:
            self.skipTest("Cairo is an optional dependency")
        import gui_office as art

        def draw(t, mode="Cheems", moving=True):
            image = cairo.ImageSurface(cairo.FORMAT_ARGB32, 129, 31)
            art.render(
                cairo.Context(image),
                129,
                31,
                online=True,
                lost=False,
                levels=(5, 3),
                mode=mode,
                frame=t,
                change=100,
                age=t,
                moving=moving,
            )
            return bytes(image.get_data())

        baseline = draw(0, "Professional")
        with patch.object(art, "_rsvg", return_value=None):
            self.assertEqual(draw(0), baseline)
        if art._rsvg() is not None:
            self.assertNotEqual(draw(0), baseline)
            self.assertEqual(draw(0, moving=False), draw(75, moving=False))
            self.assertEqual(draw(0), draw(0, "Unhinged"))
            self.assertNotEqual(
                bytes(art._icon(0, 0, True, False).get_data()),
                bytes(art._icon(0, 1, True, False).get_data()),
            )

    def test_demo_cannot_run_live_jobs(self):
        with (
            patch.object(model.subprocess, "run", side_effect=AssertionError),
            patch.object(policy, "write", side_effect=AssertionError),
        ):
            d = model.Demo()
            d.fail()
            self.assertEqual(model.mood(d.read()), "panic")
            d.failed -= 5
            d.auto = False
            self.assertEqual(d.read()["status"], "down")
            d.auto = True
            state = d.read()
            self.assertEqual(state["cc"], "DE")
            self.assertEqual(model.mood(state, True), "cool")
            self.assertNotIn("PL", [r["cc"] for r in state["pool"]])
            self.assertEqual(model.mood(dict(state, delay=900)), "worried")
            d.select(None)
            self.assertEqual(model.mood(d.read()), "sleep")
            d.mode = "Professional"
            self.assertEqual(model.mood(d.read()), "hidden")

    def test_private_provider_data_only_passed_by_pipe(self):
        secret = "https://example.invalid/never-log"
        with patch.object(model.subprocess, "run") as proc:
            proc.return_value.returncode = 1
            for action in ("list", "subscription"):
                rc, message = model.work(
                    {}, None, action, dict(url=secret, name="a", protocol="http")
                )
                self.assertEqual(rc, 1)
                self.assertNotIn(secret, str(proc.call_args.args))
                self.assertNotIn(secret, message)
                self.assertEqual(proc.call_args.kwargs["input"], secret)

    def test_no_lost_updates(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(policy, "STORE", Path(tmp)),
            patch.object(policy, "SETTINGS", Path(tmp) / "settings.toml"),
        ):
            old = policy.validate({})
            new = policy.validate({"failover": {"standby_servers": 4}})
            model.save_options(old, new, "Professional")
            with self.assertRaisesRegex(ValueError, "changed elsewhere"):
                model.save_options(old, old, "Cheems")
            self.assertEqual(policy.settings(), new)
            self.assertEqual(model.personality3.preference(), "Professional")

    def test_old_supervisor_cannot_claim_switching_is_paused(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(policy, "STORE", Path(tmp)),
            patch.object(policy, "MANUAL_ONLY", Path(tmp) / "manual-only"),
            patch.object(model.runtime, "status") as status,
        ):
            status.return_value = {"xray-watchdog": "active"}
            with self.assertRaises(ValueError):
                model.auto_switch(False)
            self.assertFalse(policy.MANUAL_ONLY.exists())
            status.return_value["manual_switching"] = True
            model.auto_switch(False)
            self.assertTrue(policy.MANUAL_ONLY.exists())
            model.auto_switch(True)
            self.assertFalse(policy.MANUAL_ONLY.exists())
