# SPDX-License-Identifier: MPL-2.0
"""Build the signed installer script, Debian launcher and two offline bundles."""

import argparse
import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release
from release import SOURCE, dist

DEB = "watchdog-desktop_all.deb"
FRONTEND = """#!/bin/sh
# SPDX-License-Identifier: MPL-2.0
set -eu
[ "$(id -u)" != 0 ] || { echo "Open Watchdog as your regular user." >&2; exit 1; }
action=${1:-open}
case "$action" in open|start|stop|doctor) ;; *) echo "Use watchdog-desktop [open|start|stop|doctor]" >&2; exit 2 ;; esac
boot="$HOME/.local/bin/watchdog"
root="$HOME/.local/share/watchdog-desktop"
finish() {
    if [ -t 0 ]; then
        printf '\\n  Press Enter to close. '
        read -r answer || :
    fi
    exit "$1"
}
if [ ! -e "$root" ] && [ ! -L "$root" ]; then
    if [ "$action" != open ]; then
        echo "Open Watchdog first to set up your connection."
        finish 1
    fi
    bindir=$(dirname "$(readlink -f "$0")")
    sh "$bindir/../share/watchdog-desktop/install.sh" --no-setup || finish 1
fi
if [ ! -f "$root/installed.json" ] || [ ! -L "$boot" ] || [ "$(readlink "$boot")" != "$root/current/launch" ]; then
    echo "Another launcher or installation exists. Left it untouched." >&2
    finish 1
fi
if [ -f "$root/current/gui.py" ]; then
    exec "$boot" desktop "$action"
elif [ "$action" = open ]; then
    "$boot" || finish "$?"
else
    "$boot" "$action" || finish "$?"
    finish 0
fi
"""


def deb(bundle, destination):
    # The system package contains no maintainer scripts. Install into HOME only
    # when launched by a regular user. Never run the updater as root.
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp) / "tree"
        data = tree / "usr/share"
        payload = data / "watchdog-desktop"
        payload.mkdir(parents=True)
        with zipfile.ZipFile(bundle) as z:
            z.extractall(payload)
        copyright_text = (
            "Watchdog · spacekestrel\n"
            "Source: https://github.com/spacekestrel/watchdog\n\n"
            + (payload / "NOTICE.md").read_text(encoding="utf-8")
            + "\n"
            + (payload / "LICENSE").read_text(encoding="utf-8")
        )
        files = {
            tree / "DEBIAN/control": f"""Package: watchdog-desktop
Version: {dist.VERSION}
Architecture: all
Section: net
Priority: optional
Maintainer: spacekestrel <spacekestrel@users.noreply.github.com>
Homepage: https://github.com/spacekestrel/watchdog
Depends: python3 (>= 3.11), openssl (>= 3), util-linux, ca-certificates, python3-gi, python3-gi-cairo, gir1.2-gtk-4.0, gir1.2-rsvg-2.0, librsvg2-common
Recommends: gsettings-desktop-schemas, libnotify-bin, x-terminal-emulator, fonts-noto-color-emoji, gir1.2-ayatanaappindicator3-0.1 | gir1.2-appindicator3-0.1
Description: Watchdog proxy manager with automatic failover
 Manage HTTP, HTTPS and SOCKS5 proxies from a GTK window or terminal.
 Watchdog tests backups and switches when the active proxy fails.
 Optional Xray support adds VLESS subscriptions.
 Use watchdog uninstall to remove the current user's data and services.
""",
            tree / "usr/bin/watchdog-desktop": FRONTEND,
            **dist.menu_files(data, system=True),
            data / "doc/watchdog-desktop/copyright": copyright_text,
        }
        for path, body in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
        for path in [tree, *tree.rglob("*")]:
            path.chmod(0o755 if path.is_dir() or path.parent == tree / "usr/bin" else 0o644)
            os.utime(path, (946684800, 946684800))
        subprocess.run(
            ["dpkg-deb", "--root-owner-group", "-Znone", "--build", tree, destination],
            check=True,
            env=dict(os.environ, SOURCE_DATE_EPOCH="946684800", LC_ALL="C", TZ="UTC"),
        )


def offline(bundle, xray, cpu, destination):
    version, *pins = dist.program_file("xray.lock").read_text().splitlines()
    label = {"amd64": "64", "arm64": "arm64-v8a"}[cpu]
    data = xray.read_bytes()
    if hashlib.sha256(data).hexdigest() != dict(row.split() for row in pins)[label]:
        raise ValueError(f"{cpu} Xray checksum mismatch")
    with zipfile.ZipFile(xray) as z:
        license_text = z.read("LICENSE")
    notice = (
        f"Unmodified Xray-core {version} for {cpu} from XTLS.\n"
        f"Source code and build instructions: https://github.com/XTLS/Xray-core/tree/{version}\n"
        f"Original release (including its data files): https://github.com/XTLS/Xray-core/releases/tag/{version}\n"
        "See XRAY-LICENSE for the upstream license. Watchdog installs only Xray and its license.\n"
    )
    shutil.copyfile(bundle, destination)
    with zipfile.ZipFile(destination, "a") as z:
        for name, body in [
            ("xray-offline.zip", data),
            ("XRAY-LICENSE", license_text),
            ("XRAY-SOURCE.txt", notice.encode()),
        ]:
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            z.writestr(info, body)


def packages(out, amd64, arm64, key=None, signatures=None):
    if key is not None:
        key = key.resolve(strict=True)
        if key.is_relative_to(SOURCE) or not key.is_file() or key.stat().st_mode & 0o077:
            raise ValueError("Use a private signing key outside the checkout")
    public = SOURCE / "release.pub"
    if public.read_text() not in (SOURCE / "install.sh").read_text():
        raise ValueError("Check the installer's pinned public key")
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        stage = Path(tmp)
        bundle = stage / dist.ASSET
        release.archive(bundle)
        shutil.copyfile(SOURCE / "install.sh", stage / "install.sh")
        shutil.copyfile(public, stage / "release.pub")
        deb(bundle, stage / DEB)
        for cpu, path in (("amd64", amd64), ("arm64", arm64)):
            offline(bundle, path, cpu, stage / f"watchdog-offline-{cpu}.zip")
        for path in sorted(stage.iterdir()):
            if path.name == "release.pub":
                continue
            sig = path.with_name(path.name + ".sig")
            if key:
                subprocess.run(
                    [
                        "openssl",
                        "pkeyutl",
                        "-sign",
                        "-rawin",
                        "-inkey",
                        key,
                        "-in",
                        path,
                        "-out",
                        sig,
                    ],
                    check=True,
                )
            else:
                shutil.copyfile(signatures / sig.name, sig)
            subprocess.run(
                [
                    "openssl",
                    "pkeyutl",
                    "-verify",
                    "-rawin",
                    "-pubin",
                    "-inkey",
                    public,
                    "-in",
                    path,
                    "-sigfile",
                    sig,
                ],
                check=True,
            )
        sums = "".join(
            f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n"
            for f in sorted(stage.iterdir())
        )
        (stage / "SHA256SUMS").write_text(sums)
        for f in stage.iterdir():
            os.replace(f, out / f.name)
        print(f"Watchdog {dist.VERSION} · {out.resolve()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--key", type=Path)
    mode.add_argument("--signatures", type=Path)
    parser.add_argument("--amd64", type=Path, required=True)
    parser.add_argument("--arm64", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=SOURCE / "dist")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    packages(args.out, args.amd64, args.arm64, args.key, args.signatures)
