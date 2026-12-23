"""Private first-run and provider management in an ordinary (echo-safe) terminal."""

import argparse
import getpass
import json
import os
import runpy
import subprocess
import sys
import warnings
from pathlib import Path

import distribution
import policy2 as policy
import probe2
import runtime

LIB = Path(__file__).resolve().parent


def title(section):
    art = "/ᐠ •ᴥ• ᐟ" + chr(92)
    if sys.stdout.isatty() and "NO_COLOR" not in os.environ:
        art = "\033[1;38;2;255;187;108m" + art + "\033[0m"
    print(f"\n  {art}   WATCHDOG   /   {section}\n")


def ports():
    print(f"  SOCKS5   127.0.0.1:{policy.SOCKS}")
    print(f"  HTTP     127.0.0.1:{policy.HTTP}")
    print("\n  Set one of these proxies in your browser or desktop network settings.")
    print("  Only apps configured to use the proxy send traffic through Watchdog.")


def read_url(pipe=False):
    if pipe:
        if sys.stdin.isatty():
            raise ValueError("Pipe a private URL or omit --stdin for hidden input")
        value = sys.stdin.readline(4098)
    else:
        if not sys.stdin.isatty():
            raise ValueError("Run in a terminal or supply the URL with --stdin")
        # Never let getpass fall back to echoing input.
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            try:
                value = getpass.getpass("  HTTPS subscription URL (hidden)  ")
            except getpass.GetPassWarning:
                raise ValueError("A terminal with hidden input is required") from None
    if len(value) > 4097 or not value.strip():
        raise ValueError("A subscription URL is required")
    return value.strip()


def catalog():
    return runpy.run_path(str(LIB / "xray-refresh.py"))


def providers(action, name=None, pipe=False):
    db = catalog()
    entries = db["sources"](policy.LIBRARY)
    if action == "list":
        title("PROVIDERS")
        if not entries:
            print("  No subscriptions yet. Run watchdog setup.")
            return
        files = list(policy.PROFILES.glob("*.json"))
        for key in entries:
            count = sum(p.name.startswith(key + "--") for p in files)
            print(f"  {key:<24}  {count} profiles")
        return
    if not name:
        raise ValueError("Specify a short provider name")
    db["valid_source"](name, "https://example.invalid/")
    if action == "remove":
        url = None
    else:
        url = read_url(pipe)
    try:
        db["apply"](argparse.Namespace(dry=False, rollback=False), action, name, url)
    except Exception as exc:
        # Never include an HTTPError, raw provider, response, or config in a message.
        allowed = (
            "Switch away",
            "Use a private HTTPS",
            "At least one provider",
            "Unknown provider",
            "Name already",
            "That subscription",
            "Incomplete subscription",
            "Xray rejected",
            "Selection or profiles",
            "Too many profiles",
            "Oversized subscription",
        )
        if type(exc) is ValueError and str(exc).startswith(allowed):
            raise
        raise ValueError(
            "Provider import failed. Check the URL, HTTPS access and VLESS format."
        ) from None


def menu():
    while True:
        providers("list")
        if not sys.stdin.isatty():
            return
        choice = (
            input("\n  [A] Add    [R] Replace URL    [D] Remove    [Enter] Back  ").strip().lower()
        )
        if not choice or choice == "q":
            return
        action = {"a": "add", "r": "replace", "d": "remove"}.get(choice)
        if not action:
            continue
        name = input("  Provider name  ").strip()
        if (
            action == "remove"
            and input("  Remove this provider and its snapshots? [y/N] ").lower() != "y"
        ):
            continue
        providers(action, name)


def connect():
    import importlib.util

    spec = importlib.util.spec_from_file_location("monitor", LIB / "xray-watchdog.py")
    wd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wd)
    if runtime.ACTIVE.exists():
        runtime.start()
        return
    if not runtime.ports_free():
        raise ValueError("Selected ports are busy. Nothing was stopped.")
    with wd.locked(wd.LOCK), wd.subscription_read():
        available = wd.candidates(None)
        for i, path in enumerate(available, 1):
            print(f"  Checking route {i} of {len(available)}…", flush=True)
            test = probe2.measure(path)
            if not test["ok"] or test.get("id") != policy.fingerprint(path):
                continue
            # The first deployment has no previous profile to roll back to.
            cfg = wd.read_config(path)
            if not cfg or wd.unsupported(path):
                continue
            subprocess.run(
                [policy.XRAY, "run", "-test", "-config", path],
                check=True,
                timeout=12,
                capture_output=True,
            )
            wd.save_state(path, test.get("country"))
            policy.write(runtime.ACTIVE, json.dumps(cfg))
            break
        else:
            raise ValueError(
                "No route passed the traffic check. Saved subscriptions retained. Retry watchdog setup."
            )
    runtime.start()


def setup(name=None, pipe=False):
    title("FIRST CONNECTION")
    print("  1   Add a private subscription")
    print("      Use an HTTPS link returning VLESS links, plain text or Base64.")
    print("      The URL and profiles stay in your private Watchdog folder.\n")
    if name:
        providers("add", name, pipe)
    elif not catalog()["sources"](policy.LIBRARY):
        if not sys.stdin.isatty():
            raise ValueError(
                "Open watchdog in a terminal or run watchdog setup --name main --stdin"
            )
        name = input("  Short provider name [main]  ").strip() or "main"
        providers("add", name)
    else:
        print("  Using your saved providers.")
    if sys.stdin.isatty() and not pipe:
        while input("  Add another subscription? [y/N] ").lower() == "y":
            providers("add", input("  Short provider name  ").strip())
    print("\n  2   Check connectivity and start the local proxy")
    print("      Watchdog checks three HTTPS sites and looks up the exit country.")
    print("      Backup checks can use an extra provider session.\n")
    interactive = sys.stdin.isatty() and not pipe
    if interactive:
        if input("  Disable standby checks for a single-session plan? [y/N] ").lower() == "y":
            opts = policy.settings(strict=True)
            opts["failover"]["standby_servers"] = 0
            policy.write(policy.SETTINGS, policy.as_toml(opts))
        if input("  Start Watchdog now? [Y/n] ").lower() in ("n", "no"):
            print("  Saved. Run watchdog setup to finish later.")
            return 1
    with runtime.lock("command.lock", True):
        connect()
    print("\n  3   Point your apps at Watchdog\n")
    ports()
    if interactive:
        if input("\n  Start on desktop login? [y/N] ").lower() == "y":
            distribution.autostart(True)
        input("  Ready. Press Enter to continue. ")
    return 0
