# SPDX-License-Identifier: MPL-2.0
"""First launch, menu ownership and desktop changes without accessing real settings."""

import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest.mock import patch

import distribution as dist
import onboard
import policy2 as policy

ROOT = Path(__file__).resolve().parents[1]


class Install(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())) / "user space"
        self.home.mkdir()
        self.enterContext(patch.dict(os.environ, {"XDG_DATA_HOME": str(self.home / "data")}))
        self.enterContext(patch.object(dist, "BOOT", self.home / "bin/watchdog"))
        self.enterContext(patch.object(dist, "MENU_STATE", self.home / "menu.json"))
        self.enterContext(patch.object(dist, "PROXY_BACKUP", self.home / "proxy.json"))
        self.enterContext(patch.object(policy, "STORE", self.home))
        self.enterContext(patch("sys.stdin.isatty", return_value=True))
        self.log = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(patch("sys.stdout.isatty", return_value=True))

    def test_quick_command_matches_publisher(self):
        installer = ROOT / "install.sh"
        readme = (ROOT / "README.md").read_text()
        digest = hashlib.sha256(installer.read_bytes()).hexdigest()
        self.assertIn(f'echo "{digest}  $f" | sha256sum -c -', readme)
        self.assertIn((ROOT / "release.pub").read_text(), installer.read_text())
        self.assertIn(f"/download/v{dist.VERSION}/install.sh", readme)

    def test_readme_uses_current_launcher_icon(self):
        svg = ROOT / "docs/night-shift.svg"
        self.assertEqual(svg.read_text(), dist.ICONS[dist.DEFAULT_ICON])

    def test_updater_can_read_archives_from_before_mpl(self):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as package:
            for name in dist.PROGRAM:
                package.writestr(name, b"legacy")
        dist.unpack(archive.getvalue(), self.home)
        self.assertEqual({p.name for p in self.home.iterdir()}, set(dist.PROGRAM))

    def test_updater_can_check_terminal_only_release(self):
        archive = io.BytesIO()
        old_program = set(dist.PROGRAM) - set(dist.GUI_FILES)
        with zipfile.ZipFile(archive, "w") as package:
            for name in old_program:
                package.writestr(name, b"legacy")
        dist.unpack(archive.getvalue(), self.home)
        self.assertEqual({p.name for p in self.home.iterdir()}, old_program)

    def test_updater_can_check_gui_before_tray(self):
        names = set(dist.PROGRAM) - {"tray.py"}
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as package:
            for name in names:
                package.writestr(name, b"legacy")
        dist.unpack(archive.getvalue(), self.home)
        self.assertEqual({p.name for p in self.home.iterdir()}, names)

    def test_old_skyline_release_keeps_its_own_asset(self):
        names = (set(dist.PROGRAM) - {"gui_office.py"}) | {"cities.png"}
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as package:
            for name in names:
                package.writestr(name, b"legacy")
        dist.unpack(archive.getvalue(), self.home)
        self.assertEqual({p.name for p in self.home.iterdir()}, names)

    def test_tray_preference_is_independent_of_monitor(self):
        entry = self.home / "autostart/watchdog-tray.desktop"
        monitor = self.home / "monitor.desktop"
        with (
            patch.object(dist, "TRAY_ENTRY", entry),
            patch.object(dist, "CURRENT", self.home / "current"),
            patch.object(dist, "AUTOSTART", monitor),
        ):
            dist.autostart(True)
            before = monitor.read_bytes()
            self.assertFalse(dist.tray_enabled())
            dist.tray_autostart(True)
            dist.tray_autostart(True)
            self.assertTrue(dist.tray_enabled())
            self.assertIn(
                f'Exec=/usr/bin/python3 -IB "{self.home}/current/tray.py"', entry.read_text()
            )
            dist.tray_autostart(False)
            self.assertFalse(entry.exists())
            self.assertEqual(monitor.read_bytes(), before)

    def test_tray_preserves_foreign_files_and_symlinks(self):
        entry = self.home / "watchdog-tray.desktop"
        with patch.object(dist, "TRAY_ENTRY", entry):
            entry.write_text("custom")
            for enabled in (True, False):
                with self.assertRaises(ValueError):
                    dist.tray_autostart(enabled)
            self.assertEqual(entry.read_text(), "custom")
            entry.unlink()
            entry.symlink_to(self.home / "missing")
            self.assertFalse(dist.tray_enabled())
            with self.assertRaises(ValueError):
                dist.tray_autostart(True)
            self.assertTrue(entry.is_symlink())

    def test_previous_menu_label_preserves_icon_and_ownership(self):
        data = self.home / "data"
        entry = dist.menu_path(data)
        dist.menu_install("Fast Hop")
        self.assertIn("\nName=Watchdog\n", entry.read_text())
        self.assertIn("\nName=Watchdog\n", dist.menu_file(system=True))

        def previous(icon):
            return dist.menu_file(icon=icon, terminal=True).replace(
                "Name=Watchdog\n", "Name=Watchdog Desktop\n"
            )

        old = json.loads(dist.MENU_STATE.read_text())
        old["hashes"][entry.name] = [
            hashlib.sha256(previous(icon).encode()).hexdigest() for icon in dist.ICONS
        ]
        dist.MENU_STATE.write_text(json.dumps(old))
        entry.write_text(previous("Fast Hop") + "Hidden=true\n")
        with self.assertRaises(ValueError):
            dist.menu_install()
        self.assertIn("Hidden=true", entry.read_text())
        entry.write_text(previous("Fast Hop"))
        self.assertEqual(dist.selected_icon(), "Fast Hop")
        dist.menu_install()
        self.assertEqual(entry.read_text(), dist.menu_file(icon="Fast Hop"))
        dist.menu_install(rollback=True)
        self.assertEqual(entry.read_text(), previous("Fast Hop"))
        self.assertEqual(json.loads(dist.MENU_STATE.read_text()), old)
        dist.menu_install()
        self.assertEqual(dist.selected_icon(), "Fast Hop")
        dist.menu_remove()
        self.assertFalse(entry.exists())

    def test_previous_login_label_only_matches_unmodified_entries(self):
        path = self.home / "login.desktop"
        old = dist.desktop_file().replace("Name=Watchdog\n", "Name=Watchdog Desktop\n")
        with patch.object(dist, "AUTOSTART", path):
            path.write_text(old)
            dist.autostart(True)
            self.assertIn("\nName=Watchdog\n", path.read_text())
            path.write_text(old + "Hidden=true\n")
            with self.assertRaises(ValueError):
                dist.autostart(False)
            self.assertIn("Hidden=true", path.read_text())
            path.write_text(old)
            dist.autostart(False)
            self.assertFalse(path.exists())

    def test_existing_menu_and_symlink(self):
        *icons, entry = dist.menu_files(self.home / "data")
        entry.parent.mkdir(parents=True)
        other = self.home / "existing"
        other.write_text("foreign")
        entry.symlink_to(other)
        with self.assertRaises(FileExistsError):
            dist.menu_install()
        self.assertTrue(entry.is_symlink())
        self.assertFalse(any(path.exists() for path in icons))
        self.assertFalse(dist.MENU_STATE.exists())
        self.assertEqual(other.read_text(), "foreign")

    def test_menu_idempotence_and_cleanup(self):
        *icons, entry = dist.menu_files(self.home / "data")
        dist.menu_install()
        dist.menu_install()
        self.assertTrue(all(path.is_file() for path in icons))
        self.assertIn("desktop open", entry.read_text())
        self.assertIn("Terminal=false", entry.read_text())
        entry.write_text("changed")
        with self.assertRaises(ValueError):
            dist.menu_install()
        dist.menu_remove()
        self.assertEqual(entry.read_text(), "changed")
        self.assertFalse(any(path.exists() for path in icons))

    def test_menu_icons_and_switching(self):
        data = self.home / "data"
        *icons, entry = dist.menu_files(data)
        self.assertEqual(list(dist.ICONS), ["Night Shift", "Fast Hop", "One Eye Open", "Unhinged"])
        self.assertEqual(dist.DEFAULT_ICON, "Night Shift")
        dist.menu_install()
        self.assertIn(f"Icon={dist.APP_ID}\n", entry.read_text())
        self.assertEqual(len(set(icons)), 4)
        original = {path: path.stat().st_ino for path in icons}
        for path, name in zip(icons, dist.ICONS, strict=True):
            self.assertEqual(path.read_text(), dist.ICONS[name])
            svg = ET.parse(path).getroot()
            self.assertEqual(svg.tag, "{http://www.w3.org/2000/svg}svg")
            self.assertIn(name, svg[0].text)
            dist.menu_install(name)
            dist.menu_install()
            self.assertIn(f"Icon={path.stem}\n", entry.read_text())
            self.assertEqual(dist.selected_icon(), name)
        self.assertEqual(original, {path: path.stat().st_ino for path in icons})
        dist.menu_remove()
        self.assertFalse(any(p.exists() for p in (*icons, entry, dist.MENU_STATE)))

    def test_menu_switch_failure_preserves_previous_choice(self):
        entry = dist.menu_path(self.home / "data")
        dist.menu_install("Fast Hop")
        before = entry.read_bytes()
        with (
            patch.object(policy, "write", side_effect=OSError("read only")),
            self.assertRaises(OSError),
        ):
            dist.menu_install("Unhinged")
        with self.assertRaises(ValueError):
            dist.menu_install("my-file")
        self.assertEqual(entry.read_bytes(), before)
        self.assertEqual(dist.selected_icon(), "Fast Hop")

    def test_menu_protects_edited_files_and_symlinks(self):
        first, second, *others, entry = dist.menu_files(self.home / "data")
        dist.menu_install()
        first.write_text("custom artwork")
        with self.assertRaises(ValueError):
            dist.menu_install("Fast Hop")
        second.unlink()
        second.symlink_to(first)
        backup = self.home / "backup"
        entry.rename(backup)
        entry.symlink_to(backup)
        with self.assertRaises(ValueError):
            dist.menu_install("One Eye Open")
        dist.menu_remove()
        self.assertEqual(first.read_text(), "custom artwork")
        self.assertTrue(second.is_symlink() and entry.is_symlink())
        self.assertEqual(backup.read_text(), dist.menu_file())
        self.assertFalse(any(p.exists() for p in others))

    def test_single_icon_preview_cleanup(self):
        data = self.home / "data"
        first, *extra, entry = dist.menu_files(data)
        dist.menu_install()
        first.write_text("old icon")
        hashes = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (first, entry)]
        policy.write(dist.MENU_STATE, json.dumps({"directory": str(data), "hashes": hashes}))
        dist.menu_remove()
        self.assertFalse(first.exists() or entry.exists())
        self.assertTrue(all(p.exists() for p in extra))

    def test_numbered_choices(self):
        for key, kind in [("1", "p"), ("", "m"), ("2", "m"), ("3", "f"), ("4", "s")]:
            with (
                patch("builtins.input", return_value=key),
                patch.object(onboard, "providers") as add,
            ):
                self.assertTrue(onboard.welcome())
                add.assert_called_once_with("add", "main", first_kind=kind)
        with patch("builtins.input", side_effect=["6", "q"]):
            self.assertFalse(onboard.welcome())
            self.assertIsNone(onboard.welcome())

    def test_assistant_setup_cancel(self):
        with patch("builtins.input", side_effect=["5", "", "", "", "", "", "", "", "q"]):
            self.assertIsNone(onboard.welcome())
        self.assertFalse((self.home / "ai.json").exists())
        self.assertIn("Keep logins", self.log.getvalue())

    def test_reject_proxy_enable_without_active_services(self):
        with (
            patch.object(
                onboard, "gnome_call", return_value=dict(auth=False, mode="none", values={})
            ) as access,
            patch("builtins.input", return_value="y"),
            patch("runtime.status", return_value={}),
            self.assertRaisesRegex(ValueError, "Start Watchdog"),
        ):
            onboard.desktop_proxy("enable")
        access.assert_called_once_with()
        self.assertFalse(dist.PROXY_BACKUP.exists())

    def test_gnome_outside_session(self):
        with (
            patch.dict(
                os.environ, {"XDG_CURRENT_DESKTOP": "KDE", "DBUS_SESSION_BUS_ADDRESS": "fake"}
            ),
            self.assertRaisesRegex(ValueError, "GNOME session"),
        ):
            onboard.gnome_call()

    def test_proxy_forget_only_after_explicit_confirmation(self):
        policy.write(dist.PROXY_BACKUP, json.dumps({"mode": "none"}))
        with (
            patch("builtins.input", side_effect=["", "FORGET"]),
            patch.object(onboard, "gnome_call") as access,
        ):
            with self.assertRaisesRegex(ValueError, "No changes"):
                onboard.desktop_proxy("forget")
            self.assertTrue(dist.PROXY_BACKUP.exists())
            onboard.desktop_proxy("forget")
            self.assertFalse(dist.PROXY_BACKUP.exists())
            access.assert_not_called()

    def test_edited_proxy_does_not_get_overwritten(self):
        policy.write(dist.PROXY_BACKUP, json.dumps({"mode": "none"}))
        with (
            patch.object(
                onboard,
                "gnome_call",
                return_value=dict(auth=False, mode="auto", values={"mode": "auto"}),
            ) as access,
            self.assertRaisesRegex(ValueError, "changed"),
        ):
            onboard.desktop_proxy("restore")
        access.assert_called_once_with()
        self.assertTrue(dist.PROXY_BACKUP.exists())
