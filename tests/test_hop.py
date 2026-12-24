# SPDX-License-Identifier: MPL-2.0
"""Offline hop regression checks. A fake deploy records every live change."""

import argparse
import contextlib
import io
import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

cli = runpy.run_path(str(Path(__file__).resolve().parents[1] / "src/watchdog"))["main"].__globals__


def passed(rate=10, cc="PL"):
    return dict(ok=True, country=cc, speed=rate, id="test", ms=50, reason="ok")


failed = dict(ok=False, reason="TLS error", elapsed=8)


class HopTest(unittest.TestCase):
    def setUp(self):
        self.wd = Mock()
        self.wd.network_ready.return_value = True
        self.wd.remarks.side_effect = lambda p: p
        self.apply = Mock(return_value=(True, "PL", None))
        self.gate = Mock(return_value=True)
        self.options = dict(best=3, country=None, preview=False, verbose=False)
        self.output = io.StringIO()

    def race(self, results, **changes):
        args = argparse.Namespace(**(self.options | changes))
        with (
            patch.dict(
                cli,
                isolated=Mock(side_effect=results),
                ready_to_commit=self.gate,
                check_switch_allowed=Mock(),
                USE_COLOR=False,
            ),
            contextlib.redirect_stdout(self.output),
            contextlib.redirect_stderr(self.output),
        ):
            return cli["cmd_race"](
                self.wd, args, ["Germany 5", "Poland 9", "Italy"], "current", self.apply
            )

    def test_isolated_winner(self):
        self.assertEqual(self.race([failed, passed(20), passed(5)]), 0)
        self.assertIn("Connection failed · TLS error · 8s", self.output.getvalue())
        self.apply.assert_called_once_with("Poland 9", verbose=False, identity="test")

    def test_preview_has_no_auth_or_deploy(self):
        self.assertEqual(self.race([passed(), passed(), passed()], preview=True), 0)
        self.gate.assert_not_called()
        self.apply.assert_not_called()

    def test_country_requires_live_match(self):
        self.assertEqual(
            self.race([passed(100, None), passed(20), passed(60, "DE")], country="PL"), 0
        )
        self.assertEqual(self.apply.call_args.args[0], "Poland 9")

    def test_interrupt(self):
        with self.assertRaises(KeyboardInterrupt):
            self.race([passed(), KeyboardInterrupt()])
        self.apply.assert_not_called()

    def test_no_winner(self):
        self.assertEqual(self.race([failed, failed, failed]), 1)
        self.apply.assert_not_called()

    def test_first_passing(self):
        self.assertEqual(self.race([failed, passed()], best=0), 0)
        self.assertEqual(self.apply.call_args.args[0], "Poland 9")

    def test_failure_after_benchmark(self):
        self.apply.return_value = (False, None, "failed")
        self.assertEqual(self.race([passed(), passed(), passed()]), 1)
        self.apply.assert_called_once()

    def test_other_errors(self):
        for log, expected in [
            ("rejected (RU)", "Blocked exit · RU"),
            ("config validation failed", "Invalid configuration"),
            ("TimeoutError", "timeout"),
            ("gaierror", "DNS error"),
            ("restart failed", "restart failed"),
        ]:
            self.assertIn(expected, cli["hop_failure"](log, 2))

    def test_explicit_jump_preflights_before_commit(self):
        args = argparse.Namespace(list=False, query="Germany", verbose=False)
        self.wd.unsupported.return_value = False
        self.wd.foreign_port_owner.return_value = None
        with (
            patch.dict(
                cli,
                usable_configs=Mock(return_value=["Germany"]),
                resolve_jump=Mock(return_value=("Germany", [])),
                isolated=Mock(return_value=failed),
                check_switch_allowed=Mock(),
                ready_to_commit=self.gate,
            ),
            contextlib.redirect_stdout(self.output),
            contextlib.redirect_stderr(self.output),
        ):
            self.assertEqual(cli["cmd_jump"](args, self.wd, "old", self.apply), 1)
        self.gate.assert_not_called()
        self.apply.assert_not_called()

    def test_server_counts_use_latest_attempt(self):
        self.wd.survey_map.return_value = {
            "a": {"at": 10, "ok": False},
            "b": {"at": 12, "ok": True},
        }
        outcome = cli["latest_outcomes"](
            self.wd, [dict(path="a", at=11, ok=1), dict(path="b", at=11, ok=0)]
        )
        self.assertIs(outcome["a"]["ok"], True)
        self.assertIs(outcome["b"]["ok"], True)
