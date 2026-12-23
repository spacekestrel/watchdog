"""Install, configure and maintain the standalone Linux distribution."""

import argparse
import json
import os
import runpy
import subprocess
import sys
import time
import urllib.error
import zipfile
from pathlib import Path

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
import distribution as dist
import onboard
import policy2 as policy
import runtime


def smoke():
    import importlib

    for module in ("agent2", "console2", "jobs3", "records2", "tui3", "screen3", "personality3"):
        importlib.import_module(module)
    r = onboard.catalog()
    cfg = r["build"](
        "vless://c81e728d-9d4c-4f63-af06-7f89cc14862c@example.invalid:443?security=tls&type=tcp"
    )[1]
    r["validate_profiles"]({"example": cfg})
    runpy.run_path(str(LIB / "xray-watchdog.py"))


def update(args):
    with runtime.lock("update.lock", True):
        off = policy.STORE / "auto-off"
        if args.menu:
            onboard.title("SOFTWARE")
            print("  Installed  " + (dist.CURRENT / "VERSION").read_text().strip())
            print("  Automatic updates  " + ("off" if off.exists() else "on"))
            running = runtime.status().get("version")
            if running and running != (dist.CURRENT / "VERSION").read_text().strip():
                print(
                    "  Services running "
                    + running
                    + " · stop and start to apply the installed version."
                )
            record = policy.STORE / "update-status.json"
            if record.exists():
                latest = json.loads(policy.limited(record))
                status = (
                    "checked" if latest["result"] == "checked" else "could not check or install"
                )
                print(
                    "  Last attempt  "
                    + time.strftime("%Y-%m-%d %H:%M", time.localtime(latest["at"]))
                    + " · "
                    + status
                )
            choice = input(
                "\n  [C] Check   [U] Update   [A] Toggle automatic updates   [Enter] Back  "
            ).lower()
            if choice == "c":
                args.check = True
            elif choice == "a":
                args.auto = "on" if off.exists() else "off"
            elif choice != "u":
                return
        if args.auto:
            if args.auto == "off":
                off.touch(mode=0o600)
            else:
                off.unlink(missing_ok=True)
            print("Automatic software updates " + args.auto)
            return
        if args.rollback:
            print(dist.rollback() + " · restart services to use the restored version")
            return
        if args.scheduled and off.exists():
            return
        result = "failed"
        try:
            print(dist.update(args.check))
            result = "checked"
        finally:
            if not args.check:
                policy.write(
                    policy.STORE / "update-status.json",
                    json.dumps({"at": time.time(), "result": result}),
                )


def parser():
    p = argparse.ArgumentParser(prog="watchdog", allow_abbrev=False)
    sub = p.add_subparsers(dest="command", required=True)
    install = sub.add_parser("install")
    install.add_argument(
        "--xray-zip", type=Path, help="Local official Xray archive matching xray.lock"
    )
    install.add_argument("--no-setup", action="store_true")
    setup = sub.add_parser("setup")
    setup.add_argument("--name", help="Name for a new subscription")
    setup.add_argument("--stdin", action="store_true", help="Read its secret URL from a pipe")
    feeds = sub.add_parser("providers")
    feeds.add_argument("action", nargs="?", choices=("add", "list", "replace", "remove"))
    feeds.add_argument("name", nargs="?")
    feeds.add_argument("--stdin", action="store_true", help="Read its secret URL from a pipe")
    sub.add_parser("autostart").add_argument("state", choices=("on", "off"))
    group = sub.add_parser("update").add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true")
    group.add_argument("--auto", choices=("on", "off"))
    group.add_argument("--rollback", action="store_true")
    group.add_argument("--scheduled", action="store_true", help=argparse.SUPPRESS)
    group.add_argument("--menu", action="store_true", help=argparse.SUPPRESS)
    sub.add_parser("uninstall").add_argument("--yes", action="store_true")
    sub.add_parser("ports")
    sub.add_parser("version")
    return p


def dispatch(argv):
    if argv == ["--smoke"]:
        return smoke()
    args = parser().parse_args(["version"] if argv == ["--version"] else argv)
    if os.geteuid() == 0:
        raise ValueError("Run Watchdog as a regular user without sudo")
    if args.command == "install":
        onboard.title("LINUX DESKTOP   /   " + dist.VERSION)
        dist.install(args.xray_zip)
        print(
            "  Daily signed software updates are on while running. Change with watchdog update --auto off."
        )
        if not args.no_setup and sys.stdin.isatty() and sys.stdout.isatty():
            return subprocess.call([str(dist.BOOT)])
        print("Run watchdog to add your first subscription.")
        return
    dist.require_install()
    if args.command == "setup":
        if args.stdin and not args.name:
            raise ValueError("Choose a provider name with --name")
        return onboard.setup(args.name, args.stdin)
    if args.command == "providers":
        if args.action is None:
            return onboard.menu()
        return onboard.providers(args.action, args.name, args.stdin)
    if args.command == "ports":
        return onboard.ports()
    if args.command == "version":
        print("Watchdog Desktop", dist.VERSION)
        return
    if args.command == "update":
        return update(args)
    if args.command == "autostart":
        dist.autostart(args.state == "on")
        print("Desktop autostart " + args.state)
        return
    if args.command == "uninstall":
        if not args.yes:
            if (
                not sys.stdin.isatty()
                or input(
                    "Stop Watchdog and delete its local data, subscriptions and history? [y/N] "
                ).lower()
                != "y"
            ):
                print("No changes.")
                return 1
        dist.uninstall()


def main(argv):
    os.umask(0o077)
    try:
        return dispatch(argv)
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled.", file=sys.stderr)
        return 130
    except BlockingIOError:
        print("Another Watchdog task is running. Please retry.", file=sys.stderr)
    except urllib.error.HTTPError as exc:
        print(
            f"Download unavailable (HTTP {exc.code}). Current installation retained.",
            file=sys.stderr,
        )
    except (OSError, ValueError) as exc:
        print("Watchdog · " + str(exc), file=sys.stderr)
    except (subprocess.SubprocessError, KeyError, zipfile.BadZipFile) as exc:
        print("Watchdog · validation failed (" + type(exc).__name__ + ").", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
