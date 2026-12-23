#!/usr/bin/env python3
"""Validate private HTTPS VLESS subscriptions and stage atomic profile updates."""

import argparse
import base64
import collections
import ctypes
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse as up
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import policy2 as policy

CONFIG_DIR = str(policy.PROFILES)
SURVEY_FILE = str(policy.STORE / "survey.json")
FETCH_TIMEOUT = 30

CYRILLIC = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "e",
    "ж": "zh",
    "з": "z",
    "и": "i",
    "й": "y",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "h",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "sch",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
}


def slug(label):
    out = []
    for ch in label.lower():
        if ch in CYRILLIC:
            out.append(CYRILLIC[ch])
        elif ch.isascii() and (ch.isalnum()):
            out.append(ch)
        elif ch in " _-[]":
            out.append("_")
    s = re.sub(r"_+", "_", "".join(out)).strip("_")
    return s[:96] or "server"


class HTTPSRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if up.urlparse(newurl).scheme != "https":
            raise ValueError("Insecure redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_entries(url):
    req = urllib.request.Request(url, headers={"User-Agent": "xray-refresh/1.0"})
    # Subscription downloads must also work before the proxy starts.
    if up.urlparse(url).scheme != "https":
        raise ValueError("HTTPS subscription required")
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}), HTTPSRedirect())
    with direct.open(req, timeout=FETCH_TIMEOUT) as r:
        body = r.read(4194305)
        if len(body) > 4194304:
            raise ValueError("response too large")
    try:
        compact = b"".join(body.split())
        body = base64.b64decode(compact + b"=" * (-len(compact) % 4), altchars=b"-_", validate=True)
    except Exception:
        pass
    return [
        line.strip() for line in body.decode("utf-8-sig", "strict").splitlines() if line.strip()
    ]


# ------------------------------------------------------------ config shape


def base_config(label):
    """The surrounding scaffolding, identical for every server."""
    return {
        "dns": {
            "queryStrategy": "UseIPv4",
            "servers": [
                "1.1.1.1",
                {"address": "1.1.1.1", "domains": [], "port": 53},
                {"address": "8.8.8.8", "domains": [], "port": 53},
            ],
        },
        "inbounds": [
            {
                "listen": "127.0.0.1",
                "port": policy.SOCKS,
                "protocol": "socks",
                "settings": {"auth": "noauth", "udp": True, "userLevel": 8},
                "sniffing": {"destOverride": ["http", "tls", "quic"], "enabled": True},
                "tag": "socks",
            },
            {
                "listen": "127.0.0.1",
                "port": policy.HTTP,
                "protocol": "http",
                "settings": {"userLevel": 8},
                "sniffing": {"destOverride": ["http", "tls", "quic"], "enabled": True},
                "tag": "http",
            },
            {
                "listen": "127.0.0.1",
                "port": policy.METRICS,
                "protocol": "dokodemo-door",
                "settings": {"address": "127.0.0.1"},
                "tag": "metrics_in",
            },
        ],
        "log": {"loglevel": "warning"},
        "metrics": {"tag": "metrics_out"},
        "outbounds": [],
        "policy": {
            "levels": {
                "0": {"statsUserDownlink": True, "statsUserUplink": True},
                "8": {"connIdle": 300, "downlinkOnly": 1, "handshake": 4, "uplinkOnly": 1},
            },
            "system": {
                "statsInboundDownlink": True,
                "statsInboundUplink": True,
                "statsOutboundDownlink": True,
                "statsOutboundUplink": True,
            },
        },
        "remarks": label,
        "routing": {
            "domainStrategy": "IPIfNonMatch",
            "rules": [
                {"inboundTag": ["metrics_in"], "outboundTag": "metrics_out"},
                {"inboundTag": ["socks"], "outboundTag": "proxy", "port": "53"},
                {"ip": ["1.1.1.1"], "outboundTag": "proxy", "port": "53"},
                {"ip": ["8.8.8.8"], "outboundTag": "direct", "port": "53"},
            ],
        },
        "stats": {},
    }


TAIL_OUTBOUNDS = [
    {"protocol": "freedom", "settings": {"domainStrategy": "UseIP"}, "tag": "direct"},
    {"protocol": "blackhole", "settings": {"response": {"type": "http"}}, "tag": "block"},
]

MUX = {"concurrency": -1, "enabled": False, "xudpConcurrency": 8, "xudpProxyUDP443": ""}


def stream_settings(p):
    """Transport + encryption half of the outbound, from the URI's query string."""
    net = p.get("type", "tcp")
    st = {"network": net}

    if net == "tcp":
        st["tcpSettings"] = {"header": {"type": "none"}}
    elif net == "xhttp":
        st["xhttpSettings"] = {
            "host": p.get("host", ""),
            "mode": p.get("mode", "auto"),
            "path": p.get("path", "/"),
            "scMaxConcurrentPosts": 10,
            "scMaxEachPostBytes": 1000000,
            "scMinPostsIntervalMs": 30,
        }
    elif net == "grpc":
        st["grpcSettings"] = {
            "serviceName": p.get("serviceName", ""),
            "multiMode": p.get("mode") == "multi",
        }
    elif net == "ws":
        st["wsSettings"] = {
            "path": p.get("path", "/"),
            "headers": {"Host": p["host"]} if p.get("host") else {},
        }

    sec = p.get("security", "none")
    st["security"] = sec
    if sec == "reality":
        st["realitySettings"] = {
            "fingerprint": p.get("fp", "chrome"),
            "publicKey": p.get("pbk", ""),
            "serverName": p.get("sni", ""),
            "shortId": p.get("sid", ""),
            "show": False,
            "spiderX": p.get("spx", "/"),
        }
    elif sec == "tls":
        st["tlsSettings"] = {
            "alpn": [a for a in p.get("alpn", "").split(",") if a],
            "fingerprint": p.get("fp", "chrome"),
            "serverName": p.get("sni", ""),
            "show": False,
        }
    return st


class UnsupportedTransport(ValueError):
    pass


def build(uri):
    """Turn one subscription line into (filename-slug, config, usable)."""
    scheme, rest = uri.split("://", 1)
    scheme = scheme.lower()
    frag = ""
    if "#" in rest:
        rest, frag = rest.split("#", 1)
    label = up.unquote(frag) or "server"

    parsed = up.urlparse("//" + rest)
    params = dict(up.parse_qsl(parsed.query))
    host, port = parsed.hostname, parsed.port or 443
    label = policy.safe_label(label)
    cfg = base_config(label)
    if scheme == "vless" and (
        not parsed.username or not host or parsed.password is not None or parsed.port == 0
    ):
        raise ValueError("incomplete endpoint")

    if scheme == "vless":
        if params.get("type", "tcp") not in {"tcp", "raw", "ws", "xhttp", "grpc"} or params.get(
            "security", "none"
        ) not in {"none", "tls", "reality"}:
            raise UnsupportedTransport
        if params.get("type") == "raw":
            params["type"] = "tcp"
        user = {
            "encryption": params.get("encryption", "none"),
            "id": up.unquote(parsed.username or ""),
            "level": 8,
        }
        if params.get("flow"):
            user["flow"] = params["flow"]
        cfg["outbounds"] = [
            {
                "mux": MUX,
                "protocol": "vless",
                "settings": {"address": host, "port": port, **user},
                "streamSettings": stream_settings(params),
                "tag": "proxy",
            }
        ] + TAIL_OUTBOUNDS
        return label, cfg, True

    return label, None, False


# ------------------------------------------------------------ writing out


def forget(changed_paths):
    """Drop cached survey results for configs whose server details moved."""
    if not changed_paths:
        return
    try:
        with open(SURVEY_FILE) as f:
            data = json.load(f)
    except Exception:
        return
    before = len(data.get("results", []))
    data["results"] = [r for r in data.get("results", []) if r.get("config") not in changed_paths]
    if len(data["results"]) == before:
        return
    write_atomic(SURVEY_FILE, json.dumps(data, indent=1), 0o600)


def write_atomic(path, body, mode):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w") as f:
            f.write(body)
            os.fchmod(fd, mode)
            f.flush()
            os.fsync(fd)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


STATE = policy.STORE / "state.json"
SURVEY_LOCK = policy.STORE / "survey.lock"
SNAPSHOTS = policy.STORE / "snapshots"


def usable(cfg):
    return cfg["outbounds"][0]["protocol"] == "vless"


def identity(cfg):
    first = cfg["outbounds"][0]
    endpoint = first["settings"]
    return (
        first["protocol"],
        endpoint["address"],
        endpoint["port"],
        first["streamSettings"]["network"],
        cfg.get("remarks"),
    )


def load(folder):
    result = {}
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Expected an existing configuration directory")
    for f in folder.iterdir():
        if not f.is_file() or f.is_symlink() or f.suffix != ".json":
            raise ValueError("Unexpected file in profile directory")
        result[f.name] = json.loads(policy.limited(f, 1024 * 1024))
    return result


def plan(entries, old, percent, provider=""):
    table = collections.defaultdict(list)
    for name in sorted(old):
        table[identity(old[name])].append(name)
    result = {}
    skipped = collections.Counter()
    invalid = 0
    if len(entries) > 512:
        raise ValueError("Oversized subscription")
    for i, uri in enumerate(entries, 1):
        scheme = uri.partition("://")[0].lower()
        if scheme != "vless":
            skipped[
                scheme
                if scheme in ("trojan", "ss", "vmess", "tuic", "wireguard", "hy2", "hysteria2")
                else "other"
            ] += 1
            continue
        try:
            label, cfg, _ = build(uri)
            if provider:
                cfg["remarks"] = label[: 60 - len(provider)] + " · " + provider
            ident = identity(cfg)
        except UnsupportedTransport:
            skipped["VLESS settings"] += 1
            continue
        except (ValueError, TypeError, KeyError, IndexError):
            invalid += 1
            continue
        matches = table[ident]
        if matches:
            name = next((n for n in matches if old[n] == cfg), matches[-1])
            matches.remove(name)
        else:
            name = f"{i:02d}_{slug(label)}.json"
            suffix = 1
            while name in old or name in result:
                suffix += 1
                name = f"{i:02d}_{slug(label)}_{suffix}.json"
        result[name] = cfg
    for kind, n in skipped.items():
        print(f"Skipped {n} unsupported entries ({kind})")
    before = sum(map(usable, old.values()))
    after = sum(map(usable, result.values()))
    if invalid:
        raise ValueError(f"{invalid} malformed supported entries")
    if not after or after * 100 < percent * before or len(result) * 100 < percent * len(old):
        raise ValueError(f"Incomplete subscription ({after} usable, previously {before})")
    return result


def validate_profiles(profiles):
    for cfg in profiles.values():
        if not usable(cfg):
            continue
        outcome = subprocess.run(
            [policy.XRAY, "run", "-test", "-format", "json", "-config", "stdin:"],
            input=json.dumps(cfg).encode(),
            capture_output=True,
            timeout=10,
        )
        if outcome.returncode:
            raise ValueError("Xray rejected a profile")


def exchange(a, b):
    # Both directories must be on the same filesystem. Never fall back to a
    # pair of renames that would expose a partially written subscription.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.renameat2(-100, os.fsencode(a), -100, os.fsencode(b), 2) != 0:
        raise OSError(ctypes.get_errno(), "atomic directory exchange failed")


def sync_dir(folder):
    fd = os.open(folder, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def active():
    try:
        selected = json.loads(STATE.read_bytes()).get("config")
        return Path(selected).name if selected else None
    except FileNotFoundError:
        return None


def valid_source(name, url):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_]{0,23}", name):
        raise ValueError("Use 1–24 lowercase letters, digits or underscores for the provider name.")
    try:
        parts = up.urlsplit(url)
        if parts.port == 0:
            raise ValueError
    except ValueError:
        raise ValueError(
            "Use a private HTTPS subscription URL with a valid host and port."
        ) from None
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username is not None
        or len(url) > 4096
        or parts.fragment
        or any(c.isspace() or not c.isprintable() for c in url)
    ):
        raise ValueError("Use a private HTTPS subscription URL without spaces or a fragment.")


def sources(folder):
    data = json.loads(policy.limited(folder / "providers.json", 262144))
    if type(data) is not dict or len(data) > 32:
        raise ValueError("Invalid provider list")
    for name, url in data.items():
        valid_source(name, url)
    return data


def prepare(name, entries, old, percent):
    """Match filenames only within this provider. Labels remain human-readable."""
    prefix = name + "--"
    previous = {k.removeprefix(prefix): cfg for k, cfg in old.items() if k.startswith(prefix)}
    return {prefix + k: cfg for k, cfg in plan(entries, previous, percent, name).items()}


def refresh(args, changes=None):
    """Publish provider URLs, profiles and pin metadata in one directory exchange."""
    opts = policy.settings(strict=True)["refresh"]
    base = Path(CONFIG_DIR)
    library = base.parent
    old = load(base)
    before = sources(library)
    providers = before.copy() if changes is None else changes
    if not providers:
        raise ValueError("At least one provider is required")
    current = active()
    if current and current.partition("--")[0] not in providers:
        raise ValueError("Switch away from the active provider before removing it")
    try:
        pinned = policy.limited(library / "pinned", 1024).decode()
    except FileNotFoundError:
        pinned = ""
    if args.rollback:
        choices = sorted(SNAPSHOTS.glob("saved-*"))
        if not choices:
            raise ValueError("No snapshots available")
        snapshot = choices[-1]
        if sources(snapshot) != providers:
            raise ValueError("No snapshots for these providers")
        new = load(snapshot / "profiles")
        prior_pin = policy.limited(snapshot / "pinned", 1024).decode()
        new.pop(prior_pin, None)
        if not any(map(usable, new.values())):
            raise ValueError("Snapshot contains no usable profiles")
    else:
        new = {}
        # A manually added feed shouldn't depend on connectivity to unrelated providers.
        previous = {k: v for k, v in old.items() if k != pinned}
        for name, url in providers.items():
            valid_source(name, url)
            if changes is not None and before.get(name) == url:
                new.update({k: v for k, v in previous.items() if k.startswith(name + "--")})
                continue
            print(f"Checking {name}…", flush=True)
            entries = fetch_entries(url)
            new.update(prepare(name, entries, previous, opts["minimum_percent"]))
    if len(new) > 2048:
        raise ValueError("Too many profiles")
    pin = ""
    if current in old and new.get(current) != old[current]:
        if current in new:
            name, _, rest = current.partition("--")
            alt = name + "--next_" + rest.removeprefix("next_")
            index = 0
            while alt in old or alt in new:
                index += 1
                alt = f"{name}--next_{index}.json"
            new[alt] = new.pop(current)
        new[current] = old[current]
        pin = current
        print("Keeping the active profile until the next switch")
    changed = [name for name in new.keys() & old.keys() if new[name] != old[name]]
    added = new.keys() - old.keys()
    removed = old.keys() - new.keys()
    print(
        f"{len(providers)} providers · {sum(map(usable, new.values()))} usable · "
        f"{len(added)} new · {len(changed)} changed · {len(removed)} removed"
    )
    validate_profiles(new)
    if args.dry:
        print("Dry run · no subscription changes")
        return
    if not (added or changed or removed or providers != before or pin != pinned):
        print("Validated · already current")
        return
    SNAPSHOTS.mkdir(parents=True, mode=0o700, exist_ok=True)
    stage = Path(tempfile.mkdtemp(dir=SNAPSHOTS, prefix="stage-"))
    try:
        (stage / "profiles").mkdir(mode=0o700)
        for name, cfg in new.items():
            policy.write(stage / "profiles" / name, json.dumps(cfg, ensure_ascii=False, indent=4))
        policy.write(stage / "providers.json", json.dumps(providers))
        policy.write(stage / "pinned", pin)
        sync_dir(stage / "profiles")
        sync_dir(stage)
        with (policy.STORE / "refresh.lock").open("a") as gate, SURVEY_LOCK.open("a") as lock:
            fcntl.flock(gate, fcntl.LOCK_EX)
            fcntl.flock(lock, fcntl.LOCK_EX)
            if active() != current or load(base) != old or sources(library) != before:
                raise ValueError("Selection or profiles changed during refresh")
            exchange(library, stage)
            try:
                forget([str(base / n) for n in list(removed) + changed + list(added)])
                if before == providers and old:
                    stage.rename(SNAPSHOTS / f"saved-{time.time_ns()}")
            except Exception:
                exchange(library, stage)
                raise
            sync_dir(library.parent)
            sync_dir(SNAPSHOTS)
        # Changing accounts invalidates old snapshots, including their credentials.
        saved = sorted(SNAPSHOTS.glob("saved-*"))
        for folder in saved if before != providers else saved[: -opts["snapshots"]]:
            if folder.name.removeprefix("saved-").isdigit() and not folder.is_symlink():
                shutil.rmtree(folder)
        print("Profiles updated")
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def apply(args, action=None, name=None, url=None):
    with (policy.STORE / "download.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        changes = None
        if action:
            changes = sources(Path(CONFIG_DIR).parent)
            if action == "add":
                if name in changes or len(changes) >= 32:
                    raise ValueError("Name already in use or 32 providers configured")
            elif name not in changes:
                raise ValueError("Unknown provider")
            if action == "remove":
                changes.pop(name)
            else:
                valid_source(name, url)
                if url in changes.values():
                    raise ValueError("That subscription is already configured")
                changes[name] = url
        outcome = "failed"
        try:
            refresh(args, changes)
            outcome = "rollback" if args.rollback else "validated"
        finally:
            if not args.dry:
                policy.write(
                    policy.STORE / "refresh-status.json",
                    json.dumps(dict(at=time.time(), result=outcome)),
                )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry", action="store_true")
    parser.add_argument("--rollback", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        apply(args)
    except ValueError as exc:
        # Never pass provider data from parsing exceptions to the journal.
        if type(exc) is ValueError and str(exc).startswith(
            (
                "Incomplete subscription",
                "Xray rejected",
                "No snapshots",
                "Selection or profiles",
                "Unexpected file",
                "Keeping the active",
            )
        ):
            sys.exit("Refresh refused · " + str(exc))
        if type(exc) is ValueError and re.fullmatch(r"\d+ malformed supported entries", str(exc)):
            sys.exit("Refresh refused · " + str(exc))
        sys.exit("Refresh refused · invalid input")
    except Exception as exc:
        sys.exit("Refresh failed · " + type(exc).__name__)


if __name__ == "__main__":
    main()
