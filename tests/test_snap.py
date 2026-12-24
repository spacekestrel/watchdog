# SPDX-License-Identifier: MPL-2.0
"""Exercise the packed launcher layout without installing anything on the host."""

import concurrent.futures
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import distribution as dist


class SnapLayout(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.snap = self.home / "mount/watchdog/x1"
        self.common = self.home / "snap/watchdog/common"
        self.common.mkdir(parents=True)
        self.root = self.common / "watchdog"
        self.data = self.common.parent / "x1"
        self.data.mkdir()
        self.app = self.snap / "app" / dist.VERSION
        self.app.mkdir(parents=True)
        for name in dist.PROGRAM:
            if name != "launch":
                shutil.copyfile(dist.program_file(name), self.app / name)

    def cli(self, *args, expected=0):
        env = dict(
            HOME=str(self.data),
            SNAP_REAL_HOME=str(self.home),
            SNAP_NAME="watchdog",
            SNAP_VERSION="0.4.1-beta.1",
            SNAP=str(self.snap),
            SNAP_REVISION="x1",
            SNAP_USER_DATA=str(self.data),
            SNAP_USER_COMMON=str(self.common),
            PATH=os.defpath,
            LANG="C.UTF-8",
        )
        result = subprocess.run(
            [sys.executable, "-IB", self.app / "watchdog", *args],
            env=env,
            input="",
            capture_output=True,
            text=True,
            timeout=25,
        )
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def test_isolated_first_launch_and_persistence(self):
        with socket.socket() as busy:
            try:
                busy.bind(("127.0.0.1", 10808))
            except OSError:
                pass  # An existing listener already occupies the preferred port.
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                results = list(pool.map(self.cli, ("ports", "ports")))
        self.assertEqual(results[0], results[1])
        ports = json.loads((self.root / "state/ports.json").read_text())
        self.assertNotEqual(ports[0], 10808)
        self.assertIn(str(ports[0]), results[0])
        self.assertEqual(self.root.stat().st_mode & 0o777, 0o700)
        self.assertFalse((self.home / ".local").exists())
        self.assertFalse((self.home / ".config").exists())
        self.assertIn("sudo snap refresh watchdog", self.cli("update", "--rollback"))
        self.assertIn("sudo snap remove watchdog", self.cli("uninstall", "--yes", expected=1))
        self.assertEqual(results[0], self.cli("ports"))

    def test_component_and_managed_settings(self):
        self.assertIn("Watchdog 0.4.1-beta.1", self.cli("version"))
        self.assertIn("unavailable", self.cli("xray"))
        self.assertIn("watchdog+xray", self.cli("xray", "install", expected=1))
        component = self.snap.parent / "components/x1/xray/xray"
        component.parent.mkdir(parents=True)
        component.write_text("#!/bin/sh\nexit 1\n")
        component.chmod(0o755)
        self.assertIn("Snap component", self.cli("xray"))
        entry = self.data / ".config/autostart/watchdog.desktop"
        self.cli("autostart", "on")
        self.assertIn("Exec=watchdog start", entry.read_text())
        self.cli("autostart", "off")
        self.assertFalse(entry.exists())
        self.assertIn("Snap manages", self.cli("desktop", "install", expected=1))
        self.assertNotIn("proxy enable", self.cli("help", "--all"))
        self.assertFalse((self.home / ".config").exists())

    def test_invalid_installation_is_not_reinitialized(self):
        self.cli("ports")
        providers = self.root / "state/library/providers.json"
        providers.write_text('{"saved":{}}')
        (self.root / "installed.json").write_text("{}")
        self.assertIn("Cannot verify installation ownership", self.cli("ports", expected=1))
        self.assertEqual(providers.read_text(), '{"saved":{}}')

    def test_assistant_access_starts_disabled(self):
        self.assertIn("disabled", self.cli("ai", "status").lower())
        self.assertFalse((self.home / ".codex").exists())
        self.assertFalse((self.home / ".claude.json").exists())
        self.assertFalse((self.home / ".gemini").exists())
