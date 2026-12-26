# SPDX-License-Identifier: MPL-2.0
"""Install, configure and maintain the standalone Linux distribution."""

import argparse
import contextlib
import fcntl
import json
import os
import re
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

    dist.complete_legacy_stage()

    for module in ("agent2", "console2", "jobs3", "records2", "tui3", "screen3", "personality3"):
        importlib.import_module(module)
    r = onboard.catalog()
    samples = r["local_profiles"](
        "\n".join(f"{kind}://example.invalid:8443" for kind in r["PROXY_SCHEMES"])
    )
    r["validate_profiles"](dict(samples))
    if Path(policy.XRAY).is_file():
        runtime.validate_profile(dist.vless_sample())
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
            with runtime.lock("command.lock", True):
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


class PrivateParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse reprints unexpected values, which may contain a pasted password.
        self.print_usage(sys.stderr)
        self.exit(
            2,
            "Invalid options. Use --help for syntax and enter credentials only at the hidden prompt or via a pipe.\n",
        )


def source_options(parser):
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--manual",
        action="store_true",
        help="Enter protocol, host, port and optional login in a terminal",
    )
    parser.add_argument(
        "--metered", action="store_true", help="Use residential mode for a proxy or a proxy list"
    )
    source.add_argument("--proxy", action="store_true", help="Prompt for a single proxy address")
    source.add_argument(
        "--file", metavar="PATH", help="Import a TXT snapshot or use - to read a list from a pipe"
    )
    parser.add_argument(
        "--stdin",
        action="store_true",
        help="Read one subscription URL or --proxy address from a pipe",
    )
    parser.add_argument(
        "--type",
        choices=("http", "https", "socks5"),
        dest="default_type",
        help="Protocol for bare host:port entries, optionally with :user:password",
    )


def parser():
    p = PrivateParser(prog="watchdog", allow_abbrev=False)
    sub = p.add_subparsers(dest="command", required=True)
    install = sub.add_parser("install")
    install.add_argument(
        "--xray-zip", type=Path, help="Local official Xray archive matching xray.lock"
    )
    install.add_argument("--no-setup", action="store_true")
    setup = sub.add_parser("setup")
    setup.add_argument("--name", help="Name for a new provider")
    source_options(setup)
    feeds = sub.add_parser("providers")
    feeds.add_argument("action", nargs="?", choices=("add", "list", "replace", "remove"))
    feeds.add_argument("name", nargs="?")
    source_options(feeds)
    sub.add_parser("autostart").add_argument("state", choices=("on", "off"))
    group = sub.add_parser("update").add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true")
    group.add_argument("--auto", choices=("on", "off"))
    group.add_argument("--rollback", action="store_true")
    group.add_argument("--scheduled", action="store_true", help=argparse.SUPPRESS)
    group.add_argument("--menu", action="store_true", help=argparse.SUPPRESS)
    sub.add_parser("uninstall").add_argument("--yes", action="store_true")
    xray = sub.add_parser("xray", help="Optional VLESS support")
    actions = xray.add_subparsers(dest="action")
    actions.add_parser("status")
    actions.add_parser("install").add_argument("--zip", type=Path, help="Pinned offline Xray ZIP")
    actions.add_parser("use").add_argument("path", type=Path, help="Trusted Xray executable")
    sub.add_parser("ports")
    sub.add_parser("desktop").add_argument(
        "action", choices=("install", "remove", "open", "start", "stop", "doctor")
    )
    sub.add_parser("proxy").add_argument(
        "action", choices=("status", "enable", "restore", "forget"), nargs="?", default="status"
    )
    sub.add_parser("version")
    return p


def dispatch(argv):
    if argv == ["--smoke"]:
        return smoke()
    args = parser().parse_args(["version"] if argv == ["--version"] else argv)
    if os.geteuid() == 0:
        raise ValueError("Run Watchdog as a regular user without sudo")
    if policy.SNAPPED:
        if args.command == "update":
            print("Snap manages automatic updates. To update now, run sudo snap refresh watchdog.")
            print("If Snap reports Watchdog is running, quit the dashboard and run watchdog stop.")
            print("Retry the update, then run watchdog start to reconnect.")
            return
        if args.command in ("install", "uninstall"):
            raise ValueError(
                "Snap manages this installation. To remove it, run sudo snap remove watchdog."
            )
        if args.command == "desktop":
            raise ValueError("Snap manages menu shortcuts. Run watchdog directly.")
        if args.command == "proxy":
            raise ValueError("Set the proxy in your apps. Run watchdog ports for local addresses.")
    if args.command == "install":
        dist.install(args.xray_zip)
        print(
            "  Daily signed software updates are on while running. Change with watchdog update --auto off."
        )
        if not args.no_setup and sys.stdin.isatty() and sys.stdout.isatty():
            if (
                input("\n  [Enter] Set up your first connection    [Q] Finish later  ")
                .strip()
                .lower()
                == "q"
            ):
                print("  Open Watchdog when you’re ready.")
                return
            return subprocess.call([str(dist.BOOT)])
        print("Run watchdog to add your first provider.")
        return
    dist.require_install()
    if args.command in ("setup", "providers"):
        if args.stdin and args.file is not None:
            raise ValueError("Use --file - to read a TXT list from a pipe")
        if args.manual and args.stdin:
            raise ValueError(
                "Manual entry requires a terminal. Use --proxy --stdin for piped addresses."
            )
        if args.metered and not (
            args.manual or args.proxy or args.file is not None or args.default_type
        ):
            raise ValueError("Use --metered with --manual, --proxy or --file")
        options = dict(
            proxy=args.proxy,
            file=args.file,
            default_type=args.default_type,
            manual=args.manual,
            metered=args.metered,
        )
        explicit = bool(
            args.stdin or args.proxy or args.manual or args.file is not None or args.default_type
        )
        if args.command == "setup":
            if explicit and not args.name and not args.manual:
                raise ValueError("Choose a provider name with --name")
            return onboard.setup(args.name, args.stdin, **options)
        if args.action is None:
            if explicit:
                raise ValueError("Use providers add NAME or providers replace NAME")
            return onboard.menu()
        return onboard.providers(args.action, args.name, args.stdin, **options)
    if args.command == "desktop":
        return dist.desktop(args.action)
    if args.command == "proxy":
        with runtime.lock("command.lock", True):
            return onboard.desktop_proxy(args.action)
    if args.command == "xray":
        if args.action == "install":
            return dist.configure_xray(archive=args.zip)
        if args.action == "use":
            return dist.configure_xray(external=args.path)
        print("HTTP, HTTPS and SOCKS5 · built in")
        print("VLESS · Xray", dist.xray_status())
        return
    if args.command == "ports":
        return onboard.ports()
    if args.command == "version":
        version = os.getenv("SNAP_VERSION", dist.VERSION) if policy.SNAPPED else dist.VERSION
        print("Watchdog", version)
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


# One allowlist and one validator for CLI, stdio MCP and local intent parsing.
PERIOD = dict(
    type="string",
    enum=["24h", "yesterday"],
    description="Rolling day or previous local calendar day",
)
COUNTRY = dict(type="string", pattern="^[A-Z]{2}$", description="Required two-letter exit country")
RACE = dict(
    country=COUNTRY,
    server_id=dict(
        type="string", pattern="^[a-f0-9]{24}$", description="One alternative from watchdog_servers"
    ),
    count=dict(type="integer", minimum=1, maximum=8, description="Maximum candidates, default 3"),
    fastest=dict(
        type="boolean",
        description="Speed race, up to 64 MiB per candidate. Default false. Requires test permission.",
    ),
)
TOOLS = {
    "status": ("read", "Current route, service health and last 24 hours. No network test.", {}),
    "servers": (
        "read",
        "Ranked server IDs and recorded performance. No logins or names.",
        dict(
            country=COUNTRY,
            limit=dict(type="integer", minimum=1, maximum=100),
            offset=dict(type="integer", minimum=0, maximum=100000),
        ),
    ),
    "history": (
        "read",
        "Summarize measured traffic, latency and failed checks.",
        dict(period=PERIOD),
    ),
    "diagnose": (
        "diagnose",
        "Local service issues now and measured history for the requested period.",
        dict(period=PERIOD),
    ),
    "test": (
        "test",
        "Check unmetered alternatives without switching. Ask before using data.",
        RACE,
    ),
    "switch": (
        "switch",
        "Validate and connect to a matching unmetered alternative. Ask first. May interrupt traffic.",
        RACE,
    ),
    "import": (
        "import",
        "With consent, test a private list in ~/Downloads/Watchdog and save working proxies. No switch. Never read or send file contents.",
        dict(
            filename=dict(
                type="string",
                pattern="^" + onboard.AI_FILENAME + "$",
                description="Basename only, default proxies.txt",
            ),
            protocol=dict(
                type="string",
                enum=["http", "https", "socks5"],
                description="Protocol for entries without a scheme",
            ),
            metered=dict(
                type="boolean", description="Keep true (default) for residential and unknown plans"
            ),
        ),
    ),
}
READ_VIEWS = dict(status="status", rank="servers", history="history", doctor="diagnose")
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


def properties(name, permissions):
    props = TOOLS[name][2]
    if name == "diagnose" and "read" not in permissions:
        return {}
    if name == "switch" and "test" not in permissions:
        return {k: v for k, v in props.items() if k != "fastest"}
    return props


def tool_list(cfg):
    allowed = cfg.get("permissions", [])
    return [
        dict(
            name="watchdog_" + name,
            description=desc,
            inputSchema=dict(
                type="object", properties=properties(name, allowed), additionalProperties=False
            ),
            annotations=dict(
                readOnlyHint=group in ("read", "diagnose"),
                openWorldHint=group not in ("read", "diagnose"),
            ),
        )
        for name, (group, desc, _) in TOOLS.items()
        if group in allowed
    ]


def validate_call(tool, options, cfg):
    if not isinstance(tool, str) or not tool.startswith("watchdog_") or type(options) is not dict:
        return "invalid_arguments"
    name = tool[9:]
    allowed = cfg.get("permissions", [])
    if name not in TOOLS or TOOLS[name][0] not in allowed:
        return "permission_denied"
    fields = properties(name, allowed)
    for k, value in options.items():
        spec = fields.get(k)
        if (
            not spec
            or type(value) is not {"string": str, "integer": int, "boolean": bool}[spec["type"]]
        ):
            return "invalid_arguments"
        if (
            "minimum" in spec
            and not spec["minimum"] <= value <= spec["maximum"]
            or "enum" in spec
            and value not in spec["enum"]
            or "pattern" in spec
            and not re.fullmatch(spec["pattern"], value)
        ):
            return "invalid_arguments"
    return None


def invoke(cli, tool, options, cfg):
    error = validate_call(tool, options, cfg)
    if error:
        return dict(error=error)
    name = tool[9:]
    old = {k: cli[k] for k in ("notice", "USE_COLOR", "INTERACTIVE")}
    try:
        # CLI progress, names and raw errors must not reach the caller.
        cli.update(notice=lambda *_: None, INTERACTIVE=False, USE_COLOR=False)
        with (
            open(os.devnull, "w") as sink,
            contextlib.redirect_stdout(sink),
            contextlib.redirect_stderr(sink),
        ):
            if name in READ_VIEWS.values():
                import records2

                view = records2.machine_view(cli, name, options)
                if "read" not in cfg["permissions"]:
                    return {k: view[k] for k in ("state", "issues")}
                return view
            import jobs3

            return jobs3.machine_action(cli, name, options)
    except BlockingIOError:
        return dict(error="busy")
    except (Exception, SystemExit):
        return dict(error="operation_failed")
    finally:
        cli.update(old)


def decode_json(data):
    def invalid(_):
        raise ValueError("Invalid JSON")

    return json.loads(data, object_pairs_hook=onboard.unique_object, parse_constant=invalid)


def reply(data):
    print(json.dumps(data, allow_nan=False), flush=True)
    return int("error" in data)


class StdioServer:
    def __init__(self, cli):
        self.cli = cli
        self.session = onboard.ai_policy().get("session")
        self.phase = "start"

    def request(self, msg):
        def error(code, message):
            return dict(jsonrpc="2.0", id=rid, error=dict(code=code, message=message))

        rid = None
        if (
            type(msg) is not dict
            or msg.get("jsonrpc") != "2.0"
            or not isinstance(msg.get("method"), str)
        ):
            return error(-32600, "Invalid request")
        method = msg["method"]
        if "id" not in msg:
            if method == "notifications/initialized" and self.phase == "initializing":
                self.phase = "ready"
            return None
        if type(msg["id"]) not in (str, int):
            return error(-32600, "Invalid request ID")
        rid = msg["id"]
        params = msg.get("params", {})
        if type(params) is not dict:
            return error(-32602, "Invalid parameters")
        if method == "ping":
            result = {}
        elif method == "initialize" and self.phase == "start":
            version = params.get("protocolVersion")
            if type(version) is not str:
                return error(-32602, "Protocol version required")
            self.phase = "initializing"
            result = dict(
                protocolVersion=version if version in PROTOCOLS else PROTOCOLS[0],
                capabilities=dict(tools={}),
                serverInfo=dict(name="watchdog", version=dist.VERSION),
            )
        elif self.phase != "ready":
            return error(-32600, "Initialize first")
        elif method in ("tools/list", "tools/call"):
            try:
                # An idle client never blocks uninstall. Recheck the grant and
                # active release on every request, including after a rollback.
                with dist.MARKER.open("rb") as handle:
                    fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
                    dist.require_install()
                    cfg = onboard.ai_policy()
                    if (
                        not self.session
                        or cfg.get("session") != self.session
                        or dist.CURRENT.resolve() != LIB
                    ):
                        cfg = {}
                    if method == "tools/list":
                        result = dict(tools=tool_list(cfg))
                    else:
                        data = invoke(
                            self.cli, params.get("name"), params.get("arguments", {}), cfg
                        )
                        result = dict(
                            content=[dict(type="text", text=json.dumps(data, allow_nan=False))],
                            isError="error" in data,
                        )
                        if self.version in PROTOCOLS[:2]:
                            result["structuredContent"] = data
            except Exception:
                return error(-32603, "Watchdog unavailable")
        else:
            return error(-32601, "Method not found")
        if method == "initialize":
            self.version = result["protocolVersion"]
        return dict(jsonrpc="2.0", id=rid, result=result)

    def serve(self, stream):
        while line := stream.readline(65537):
            if len(line) > 65536:
                reply(
                    dict(
                        jsonrpc="2.0", id=None, error=dict(code=-32600, message="Request too large")
                    )
                )
                return 1
            try:
                msg = decode_json(line.decode("utf-8"))
            except (ValueError, RecursionError):
                reply(dict(jsonrpc="2.0", id=None, error=dict(code=-32700, message="Parse error")))
                continue
            response = self.request(msg)
            if response is not None:
                reply(response)
        return 0


def local_plan(cfg, prompt):
    """The model proposes a single validated tool call. It never sees results."""
    model = cfg.get("model")
    if not model or model not in onboard.local_models():
        raise ValueError("Select an available local model")
    tools = tool_list(cfg)
    # A flat plan works with local models that struggle with nested unions.
    fields = {
        key: spec for tool in tools for key, spec in tool["inputSchema"]["properties"].items()
    }
    fields["tool"] = dict(type="string", enum=["unsupported", *[t["name"] for t in tools]])
    schema = dict(type="object", properties=fields, required=["tool"], additionalProperties=False)
    request = dict(
        model=model,
        format=schema,
        stream=False,
        options=dict(temperature=0, num_predict=256),
        system="Select one Watchdog tool. Return a flat JSON object with tool and only requested arguments. All tests and switches skip metered routes. Fastest requires fastest=true. To explain yesterday use watchdog_diagnose and period=yesterday. Use unsupported if unclear, out of scope or unavailable. Never invent file names or IDs. Tools: "
        + json.dumps(tools),
        prompt=prompt,
    )
    plan = decode_json(onboard.ollama("/api/generate", request)["response"])
    if type(plan) is not dict:
        raise ValueError("Invalid plan")
    tool = plan.pop("tool", None)
    if validate_call(tool, plan, cfg):
        raise ValueError("Invalid plan")
    return tool, plan


def describe(data):
    if "state" in data and "standby" not in data:
        print("  Now  " + data["state"] + " · " + ", ".join(data["issues"]))
        return
    if "state" in data:
        print(
            "  Now  "
            + data["state"]
            + " · exit "
            + (data["country"] or "unknown")
            + " · "
            + str(data["standby"])
            + " standby"
        )
    if data.get("issues"):
        print("  Current issues  " + ", ".join(x.replace("_", " ") for x in data["issues"]))
    if "history" in data or "period" in data:
        h = data.get("history", data)
        print(
            f"  {h['period']}  {h['passed']}/{h['checks']} checks passed · {h['failed']} failed · {h['blocked']} blocked"
        )
        print(
            f"  Local network  {h['offline_samples']} offline samples · {h['dns_samples']} DNS problems"
        )
        if h["median_ms"] is not None:
            print(f"  Latency  median {h['median_ms']} ms · peak {h['peak_ms']} ms")
        elif not h["checks"]:
            print("  No recorded proxy checks in this period.")
        print(
            f"  Traffic  ↓ {h['download_bytes'] / 1048576:.1f} MiB   ↑ {h['upload_bytes'] / 1048576:.1f} MiB"
        )
    elif "saved" in data:
        print(
            f"  Saved {data['saved']} · {data['failed']} failed · {data['duplicates']} duplicates"
        )
    else:
        for item in data.get("servers", data.get("tests", [])):
            marker = (
                "*" if item["server_id"] == data.get("winner_id") or item.get("selected") else " "
            )
            print(
                f" {marker} {item['server_id']}  {item['country'] or '??'}  {item['latency_ms'] if item['latency_ms'] is not None else '—'} ms  "
                + (str(item["mbps"]) + " Mbps" if item["mbps"] is not None else "")
                + (" · metered" if item.get("metered") else "")
                + (" · failed" if item.get("passed") is False else "")
            )
        if data.get("switched"):
            print("  Connected · exit " + (data.get("country") or "unknown"))
        elif not data.get("servers") and not data.get("tests"):
            print("  No matching profiles.")


def ask(cli, cfg, words, preview):
    if not cfg.get("model"):
        print("Select Ollama in watchdog ai setup first.")
        return 1
    prompt = " ".join(words) if words else input("  Ask Watchdog (no credentials)  ")
    if not prompt.strip() or len(prompt) > 1000 or re.search(r"://|@|[^\s:]+:\d+:\S+:", prompt):
        print("Use a short request without credentials or addresses.")
        return 1
    try:
        tool, options = local_plan(cfg, prompt)
    except Exception:
        print("No action. Check the local model, permissions and request.")
        return 1
    print("  Plan  " + tool + "  " + json.dumps(options))
    if preview:
        return 0
    if tool[9:] not in READ_VIEWS.values():
        print("  " + TOOLS[tool[9:]][1])
        if options.get("fastest"):
            print(f"  Speed tests can download up to {64 * options.get('count', 3)} MiB.")
        if (
            not sys.stdin.isatty()
            or not sys.stdout.isatty()
            or input("  Proceed? [y/N]  ").strip().lower() not in ("yes", "y")
        ):
            print("No changes.")
            return 1
    if cfg != onboard.ai_policy():
        print("Permissions changed. Try again.")
        return 1
    result = invoke(cli, tool, options, cfg)
    if "error" in result:
        print("  " + result["error"].replace("_", " "))
        return 1
    describe(result)


def assistant_command(cli, argv):
    direct = argv[0] != "ai"
    action = argv[1] if len(argv) > 1 else ""
    machine = direct or action in ("call", "tools", "mcp") or "--json" in argv
    try:
        dist.require_install()
        if direct:
            name = READ_VIEWS[argv[0]]
            options = {}
            rest = argv[1:]
            if rest.count("--json") != 1:
                return reply(dict(error="invalid_arguments"))
            rest.remove("--json")
            if rest:
                if rest[:1] != ["--period"] or len(rest) != 2:
                    return reply(dict(error="invalid_arguments"))
                options["period"] = rest[1]
            return reply(
                invoke(cli, "watchdog_" + name, options, dict(permissions=["read", "diagnose"]))
            )
        if argv == ["ai", "mcp"]:
            return StdioServer(cli).serve(sys.stdin.buffer)
        if argv in (["ai", "setup"], ["ai", "disable"]):
            with runtime.lock("update.lock", True):
                if dist.CURRENT.resolve() != LIB:
                    raise ValueError("Reopen Watchdog before changing assistant access")
                if action == "setup":
                    return onboard.ai_setup()
                return onboard.disable_ai()
        cfg = onboard.ai_policy()
        if argv in (["ai", "status"], ["ai", "status", "--json"]):
            state = dict(
                enabled=bool(cfg),
                permissions=cfg.get("permissions", []),
                clients=sorted(cfg.get("installed", {})),
                local_model=bool(cfg.get("model")),
            )
            if machine:
                return reply(state)
            print("Assistant access " + ("enabled" if cfg else "disabled"))
            if cfg:
                print("  Clients  " + (", ".join(state["clients"]) or "manual MCP"))
                print("  Permissions  " + ", ".join(state["permissions"]))
                print("  Local model  " + ("enabled" if state["local_model"] else "disabled"))
            return
        if argv == ["ai", "tools"]:
            return reply(dict(tools=tool_list(cfg)))
        if action == "call" and len(argv) == 3:
            raw = sys.stdin.buffer.read(65537) if not sys.stdin.isatty() else b""
            if len(raw) > 65536:
                return reply(dict(error="request_too_large"))
            options = decode_json(raw.decode() or "{}")
            if cfg != onboard.ai_policy():
                return reply(dict(error="permission_denied"))
            return reply(invoke(cli, argv[2], options, cfg))
        if action == "ask":
            words = argv[2:]
            preview = words[:1] == ["--preview"]
            return ask(cli, cfg, words[1:] if preview else words, preview)
        if machine:
            return reply(dict(error="invalid_arguments"))
        print(
            "watchdog ai setup | status [--json] | disable | tools | mcp | call TOOL | ask [--preview] [request]"
        )
        print("Read-only JSON available via watchdog status, rank, history or doctor with --json.")
        return 0 if argv[1:] in ([], ["help"], ["--help"], ["-h"]) else 1
    except (KeyboardInterrupt, EOFError):
        return 130
    except BrokenPipeError:
        return 1
    except Exception as exc:
        if machine:
            return reply(
                dict(error="invalid_request" if isinstance(exc, ValueError) else "unavailable")
            )
        if action == "setup" and type(exc) is ValueError:
            print("Watchdog · " + str(exc), file=sys.stderr)
        else:
            print(
                "Watchdog · unable to complete assistant command. Check your installation and retry.",
                file=sys.stderr,
            )
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
