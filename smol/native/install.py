#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Install or remove Smol in a user's browser host registries, on explicit request."""

import argparse
import base64
import hashlib
import json
import os
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Keep the native messaging channel and Firefox profile identity stable on upgrades.
NAME = "io.github.spacekestrel.watchdog_connect"
CHECK_NAME = "io.github.spacekestrel.watchdog_smol_checks"
GECKO = "watchdog-connect@spacekestrel.github.io"
KEY = (HERE / "chrome.pub").read_text().strip()
CHROME = (
    hashlib.sha256(base64.b64decode(KEY, validate=True))
    .hexdigest()[:32]
    .translate(str.maketrans("0123456789abcdef", "abcdefghijklmnop"))
)
ORIGIN = f"chrome-extension://{CHROME}/"


def bridge_dir(home):
    base = home / ".local/lib/watchdog-smol"
    previous = home / ".local/lib/watchdog-connect"
    if not (base / "installed.json").exists() and (previous / "installed.json").is_file():
        return previous
    return base


def files(home, controls, browsers, checks=False):
    base = home / ".local/lib/watchdog-smol-checks" if checks else bridge_dir(home)
    binary = base / ("check.py" if checks else "bridge.py")
    name = CHECK_NAME if checks else NAME
    yield binary, (HERE / binary.name).read_bytes(), 0o700
    yield (
        base / "access.json",
        json.dumps(dict(origin=ORIGIN, gecko=GECKO, controls=controls)).encode(),
        0o600,
    )
    for target in browsers:
        gecko = target == "firefox"
        path = (
            home / ".mozilla/native-messaging-hosts"
            if gecko
            else home / ".config" / target / "NativeMessagingHosts"
        )
        manifest = dict(
            name=name,
            description="Watchdog Smol checks" if checks else "Watchdog Smol",
            type="stdio",
            path=str(binary),
        )
        manifest.update({"allowed_extensions": [GECKO]} if gecko else {"allowed_origins": [ORIGIN]})
        yield path / (name + ".json"), (json.dumps(manifest, indent=2) + "\n").encode(), 0o600


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--browser",
        choices=["google-chrome", "google-chrome-for-testing", "chromium", "firefox"],
        action="append",
    )
    parser.add_argument(
        "--allow-control",
        action="store_true",
        help="Allow confirmed desktop hops, server groups and auto-switch changes",
    )
    parser.add_argument(
        "--remove",
        action="store_true",
        help="Remove all Smol host registrations installed by this script",
    )
    parser.add_argument(
        "--checks-only",
        action="store_true",
        help="Install or remove only the optional Standalone test helper. Works without Watchdog Desktop.",
    )
    args = parser.parse_args()
    if args.checks_only and args.allow_control:
        parser.error("Proxy checks cannot control Watchdog Desktop.")
    if os.getuid() == 0 or os.getuid() != os.geteuid():
        parser.error("Run as your regular desktop user, without sudo.")
    os.umask(0o077)
    home = Path.home().resolve()
    base = home / ".local/lib/watchdog-smol-checks" if args.checks_only else bridge_dir(home)
    index = base / "installed.json"
    if index.is_symlink() or index.resolve() != index:
        parser.error("Unexpected installation path.")
    previous = json.loads(index.read_text()) if index.exists() else {}
    all_targets = ["google-chrome", "chromium", "firefox", "google-chrome-for-testing"]
    allowed = {p for p, *_ in files(home, False, all_targets, args.checks_only)}
    old = {home / k: v for k, v in previous.items()}
    for p, digest in old.items():
        if (
            p not in allowed
            or p.resolve() != p
            or (
                p.exists()
                and (not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != digest)
            )
        ):
            parser.error("An installed file was changed. No changes made: " + str(p))
    if args.remove:
        for p in old:
            p.unlink(missing_ok=True)
        index.unlink(missing_ok=True)
        print(
            "Removed Smol test helper."
            if args.checks_only
            else "Removed Watchdog Smol bridge files. Browser settings and Watchdog Desktop are unchanged."
        )
        return
    root = home / ".local/share/watchdog-desktop"
    release = (root / "current").resolve()
    required = ("watchdog", "gui_model.py", "manage.py", "records2.py", "distribution.py")
    if args.checks_only and not os.access("/usr/bin/curl", os.X_OK):
        parser.error("The optional test helper needs /usr/bin/curl.")
    if not args.checks_only and (
        release.parent != root / "versions" or not all((release / n).is_file() for n in required)
    ):
        parser.error("Install Watchdog Desktop with the graphical dashboard in your home directory first.")
    items = list(
        files(
            home,
            args.allow_control,
            sorted(set(args.browser or ["google-chrome", "firefox"])),
            args.checks_only,
        )
    )
    for p, _, _ in items:
        if p.resolve() != p or (p.exists() and p not in old):
            parser.error("Refusing to overwrite an unrelated file: " + str(p))

    def write(path, data, mode):
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as t:
            t.write(data)
            os.fchmod(t.fileno(), mode)
        os.replace(t.name, path)

    for p, data, mode in items:
        write(p, data, mode)
        previous[str(p.relative_to(home))] = hashlib.sha256(data).hexdigest()
    write(index, json.dumps(previous).encode(), 0o600)
    if args.checks_only:
        print("Smol test helper ready. Return to Smol and choose Test.")
        return
    print(
        "Watchdog Smol bridge ready. Watchdog Desktop controls",
        "allowed" if args.allow_control else "disabled",
    )
    print("Open Watchdog Smol, then Settings → Watchdog Desktop.")


if __name__ == "__main__":
    main()
