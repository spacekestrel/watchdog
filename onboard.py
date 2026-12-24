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


def read_url(pipe=False, *, proxy=False):
    if pipe:
        if sys.stdin.isatty():
            raise ValueError("Pipe a private URL or omit --stdin for hidden input")
        value = sys.stdin.read(8194) if proxy else sys.stdin.readline(8194)
        if proxy and len(value.strip().splitlines()) > 1:
            raise ValueError("Use --file - for more than one proxy")
    else:
        if not sys.stdin.isatty():
            raise ValueError("Run in a terminal or supply the URL with --stdin")
        # Never let getpass fall back to echoing input.
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            try:
                prompt = "Proxy address" if proxy else "HTTPS subscription URL"
                value = getpass.getpass(f"  {prompt} (hidden)  ")
            except getpass.GetPassWarning:
                raise ValueError("A terminal with hidden input is required") from None
    if len(value) > 8193 or not value.strip():
        raise ValueError("Enter one nonempty address")
    return value.strip()


def catalog():
    return runpy.run_path(str(LIB / "xray-refresh.py"))


def read_list(file):
    """Import once. Never keep a pointer to a user file for background reads."""
    limit = 4 << 20
    try:
        if file == "-":
            if sys.stdin.isatty():
                raise ValueError
            data = sys.stdin.buffer.read(limit + 1)
            if len(data) > limit:
                raise ValueError
        else:
            data = policy.limited(Path(file).expanduser(), limit)
        return data.decode("utf-8-sig")
    except (OSError, ValueError, RuntimeError):
        raise ValueError(
            "Cannot read list. Use a regular UTF-8 TXT file up to 4 MiB or pipe it with --file -."
        ) from None


def choose_source():
    print("\n  [S] Subscription    [P] Single proxy    [F] TXT file")
    kind = input("  Source [S]  ").strip().lower() or "s"
    if kind == "s":
        return False, None, None
    if kind not in ("p", "f"):
        raise ValueError("Choose S, P or F")
    print("  Use http://, https:// or socks5:// with a port. Optional user:password@ and #label.")
    print("  For host:port or host:port:user:password, choose a default protocol.")
    default_type = (
        input("  Bare addresses [1] HTTP  [2] HTTPS  [3] SOCKS5  [Enter] URLs only  ")
        .strip()
        .lower()
    )
    default_type = {"1": "http", "2": "https", "3": "socks5"}.get(
        default_type, default_type
    ) or None
    if default_type not in (None, "http", "https", "socks5"):
        raise ValueError("Unknown default protocol")
    file = None
    if kind == "f":
        file = input("  TXT file path  ").strip()
        if not file:
            raise ValueError("Enter a TXT file path")
    return kind == "p", file, default_type


def providers(action, name=None, pipe=False, *, proxy=False, file=None, default_type=None):
    db = catalog()
    entries = db["sources"](policy.LIBRARY)
    if action not in ("add", "replace") and (pipe or proxy or file is not None or default_type):
        raise ValueError("Source options are only available for add and replace")
    if action == "list":
        title("PROVIDERS")
        if not entries:
            print("  No providers yet. Run watchdog setup.")
            return
        files = list(policy.PROFILES.glob("*.json"))
        for key, source in entries.items():
            kind = (
                "Subscription"
                if isinstance(source, str)
                else {"txt": "TXT snapshot", "proxy": "Single proxy"}[source["kind"]]
            )
            count = sum(p.name.startswith(key + "--") for p in files)
            print(f"  {key:<24}  {kind:<14} {count} profile{'s' if count != 1 else ''}")
        return
    if not name:
        raise ValueError("Specify a short provider name")
    db["valid_source"](name, "https://example.invalid/")
    url = local = None
    if action != "remove":
        if not (pipe or proxy or file is not None or default_type) and sys.stdin.isatty():
            proxy, file, default_type = choose_source()
        if file is not None or proxy or default_type:
            running = runtime.status().get("version")
            if running and distribution.version_number(running) < (0, 2, 0):
                raise ValueError(
                    "Restart the upgraded services before importing proxies. Run watchdog stop && watchdog start."
                )
            if file is not None:
                text = read_list(file)
            else:
                if not pipe:
                    print("  Paste one URL, e.g. socks5://user:password@host:1080#Office")
                text = read_url(pipe, proxy=True)
            profiles = db["local_profiles"](text, default_type)
            if file is None and len(profiles) != 1:
                raise ValueError("Use --file for more than one proxy")
            if any(
                policy.outbound_mode(cfg["outbounds"][0]) in ("http", "socks5")
                for _, cfg in profiles
            ):
                print(
                    "  HTTP and SOCKS5 do not encrypt the link to the proxy. Use only on trusted networks.",
                    flush=True,
                )
            local = ("txt" if file is not None else "proxy", profiles)
        else:
            url = read_url(pipe)
    try:
        db["apply"](argparse.Namespace(dry=False, rollback=False), action, name, url, local=local)
    except Exception as exc:
        # Keep raw input and detailed transport exceptions out of the terminal.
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
            "Provider import failed. Check the source, HTTPS access and profile format."
        ) from None


def menu():
    while True:
        providers("list")
        if not sys.stdin.isatty():
            return
        choice = input("\n  [A] Add    [R] Replace    [D] Remove    [Enter] Back  ").strip().lower()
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
                "No route passed the traffic check. Saved profiles retained. Retry watchdog setup."
            )
    runtime.start()


def setup(name=None, pipe=False, *, proxy=False, file=None, default_type=None):
    title("FIRST CONNECTION")
    print("  1   Add a private provider")
    print("      Use an HTTPS VLESS subscription, a single proxy or a TXT list.")
    print("      Watchdog saves credentials in your private folder in plaintext.\n")
    if name:
        providers("add", name, pipe, proxy=proxy, file=file, default_type=default_type)
    elif not catalog()["sources"](policy.LIBRARY):
        if not sys.stdin.isatty():
            raise ValueError(
                "Open watchdog in a terminal or run watchdog setup --name main --stdin"
            )
        name = input("  Short provider name [main]  ").strip() or "main"
        providers("add", name)
    else:
        print("  Using your saved providers.")
    if sys.stdin.isatty() and not pipe and file != "-":
        while input("  Add another provider? [y/N] ").lower() == "y":
            providers("add", input("  Short provider name  ").strip())
    print("\n  2   Check connectivity and start the local proxy")
    print("      Watchdog checks three HTTPS sites and looks up the exit country.")
    print("      Backup checks can use an extra provider session.\n")
    interactive = sys.stdin.isatty() and not pipe and file != "-"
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
