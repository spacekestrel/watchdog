# SPDX-License-Identifier: MPL-2.0
"""Small, validated data shared by the monitor and the user interface."""

import hashlib
import ipaddress
import json
import os
import re
import stat
import tempfile
import tomllib
from pathlib import Path

LIB = Path(__file__).resolve().parent
# Another snap may have launched the standalone program. Check the code path too.
SNAPPED = os.environ.get("SNAP_NAME") == "watchdog" and LIB.parent.parent == Path(
    os.environ.get("SNAP", "")
)
HOME = Path(os.environ["SNAP_REAL_HOME"]) if SNAPPED else Path.home()
ROOT = (
    Path(os.environ["SNAP_USER_COMMON"]) / "watchdog"
    if SNAPPED
    else HOME / ".local/share/watchdog-desktop"
)
STORE = ROOT / "state"
SETTINGS = STORE / "settings.toml"
LIBRARY = STORE / "library"
PROFILES = LIBRARY / "profiles"
PROVIDERS = LIBRARY / "providers.json"
XRAY = str(
    LIB.parents[2] / "components" / os.environ["SNAP_REVISION"] / "xray/xray"
    if SNAPPED
    else LIB / "xray"
)
XRAY_HELP = (
    "VLESS needs Xray. Run sudo snap install watchdog+xray and reopen Watchdog."
    if SNAPPED
    else "VLESS needs Xray. Run watchdog xray install or watchdog xray use PATH."
)
PLAN = STORE / "plan.json"
# Keep the preference separate so an older version can still parse country rules.
MANUAL_ONLY = STORE / "manual-only"
DEFAULTS = {
    "monitoring": dict(check_interval=30, country_recheck=600, confirm_delay=5, wake_grace=12),
    "failover": dict(
        strategy="stable",
        standby_servers=3,
        standby_interval=180,
        standby_ttl=1200,
        max_consecutive_failures=5,
        failure_cooldown=1800,
        retry_after=90,
    ),
    "preferences": dict(blocked_countries=[], preferred_countries=[]),
    "notifications": dict(enabled=True, notify_on_switch=True, notify_on_failure=True),
    "history": dict(retention_days=30),
    "refresh": dict(minimum_percent=80, snapshots=5),
}
LIMITS = dict(
    check_interval=(10, 300),
    country_recheck=(60, 86400),
    confirm_delay=(1, 60),
    wake_grace=(0, 120),
    standby_servers=(0, 6),
    standby_interval=(60, 3600),
    standby_ttl=(300, 7200),
    max_consecutive_failures=(1, 15),
    failure_cooldown=(30, 86400),
    retry_after=(30, 1800),
    retention_days=(1, 365),
    minimum_percent=(50, 100),
    snapshots=(1, 20),
)


def limited(path, limit=65536):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("Expected regular file")
        data = f.read(limit + 1)
        if len(data) > limit:
            raise ValueError("File too large")
        return data


def write(path, data):
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def validate(options):
    result = {k: v.copy() for k, v in DEFAULTS.items()}
    for group, values in options.items():
        if group not in result or type(values) is not dict:
            raise ValueError(f"Unknown section {group}")
        for name, value in values.items():
            dest = result[group]
            if name not in dest or type(value) is not type(dest[name]):
                raise ValueError(f"Invalid option or type for {group}.{name}")
            if name in LIMITS:
                lo, hi = LIMITS[name]
                if not lo <= value <= hi:
                    raise ValueError(f"{name} must be {lo}–{hi}")
            if name == "strategy" and value not in ("stable", "fast"):
                raise ValueError("Strategy must be stable or fast")
            if type(value) is list:
                if not all(type(cc) is str and re.fullmatch("[A-Z]{2}", cc) for cc in value):
                    raise ValueError("Use uppercase two-letter country codes")
            dest[name] = value
    pref = result["preferences"]
    if set(pref["preferred_countries"]) & set(pref["blocked_countries"]):
        raise ValueError("A blocked country cannot also be preferred")
    return result


def settings(strict=False):
    try:
        return validate(tomllib.loads(limited(SETTINGS, 16384).decode()))
    except FileNotFoundError:
        pass
    except (OSError, ValueError, RecursionError):
        if strict:
            raise
    return validate({})


def as_toml(opts):
    return "\n".join(
        "["
        + key
        + "]\n"
        + "".join(f"{name} = {json.dumps(value)}\n" for name, value in fields.items())
        for key, fields in opts.items()
    )


def proxy_host(host):
    if not host or "%" in host:
        raise ValueError("Invalid proxy host")
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass
    host = host.encode("idna").decode("ascii").lower().rstrip(".")
    if (
        len(host) > 253
        or re.fullmatch(r"[0-9.]+", host)
        or any(
            not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
            for label in host.split(".")
        )
    ):
        raise ValueError("Invalid proxy host")
    return host


def proxy_address(protocol, host, port, user="", password=""):
    """Build the same address for the dashboard and first-run manual entry."""
    from urllib.parse import quote

    host, port = host.strip(), port.strip()
    if protocol not in ("http", "https", "socks5"):
        raise ValueError("Choose HTTP, HTTPS or SOCKS5")
    if not host or any(c in host for c in "/?#@") or not host.isprintable():
        raise ValueError("Enter only a host or IP address")
    if not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
        raise ValueError("Enter a port between 1 and 65535")
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    if bool(user) != bool(password):
        raise ValueError("Enter both login fields or leave both blank")
    auth = ""
    if user:
        auth = quote(user, safe="") + ":" + quote(password, safe="") + "@"
    return f"{protocol}://{auth}{host}:{port}"


def outbound_mode(out):
    """The same allowlist drives the catalog, monitor, trial process and dashboard."""
    protocol = out.get("protocol")
    stream = out.get("streamSettings", {})
    if protocol == "vless":
        return stream.get("network", "tcp")
    security = stream.get("security", "none")
    if protocol == "http" and security in ("none", "tls"):
        return "https" if security == "tls" else "http"
    if protocol == "socks" and security == "none":
        return "socks5"
    return None


def fingerprint(path):
    return hashlib.sha256(limited(path, 1024 * 1024)).hexdigest()[:24]


def valid_server_group(group):
    """Only opaque profile fingerprints cross the browser boundary."""
    if type(group) is not dict or set(group) != {"id", "members", "auto"}:
        return False
    members = group["members"]
    return (
        type(group["id"]) is str
        and bool(re.fullmatch(r"d[a-f0-9]{32}", group["id"]))
        and type(group["auto"]) is bool
        and type(members) is list
        and 2 <= len(members) <= 1000
        and all(type(s) is str and re.fullmatch(r"[a-f0-9]{24}", s) for s in members)
        and len(set(members)) == len(members)
    )


def safe_label(value):
    return "".join(c for c in str(value) if c.isprintable())[:64]


def plan(pool, opts):
    """Treat user recommendations only as ordering hints for the existing pool."""
    import time

    try:
        obj = json.loads(limited(PLAN))
        if (
            not 0 <= time.time() - obj["at"] < 180
            or obj["strategy"] != opts["failover"]["strategy"]
        ):
            return [], set()
        seen = set()
        order = []
        ready = set()
        for row in obj["order"]:
            path = row["path"]
            if path in pool and path not in seen and fingerprint(path) == row["id"]:
                seen.add(path)
                order.append(path)
                if (
                    opts["failover"]["standby_servers"]
                    and 0 < row["expires"] - time.time() <= opts["failover"]["standby_ttl"]
                ):
                    ready.add(path)
        return order, ready
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return [], set()


def ports():
    try:
        values = json.loads(limited(STORE / "ports.json", 512))
    except FileNotFoundError:
        return (10808, 10809, 11111)
    if (
        not isinstance(values, list)
        or len(values) != 3
        or not all(type(p) is int and 1024 <= p <= 65535 for p in values)
        or len(set(values)) != 3
    ):
        raise ValueError("Invalid local port settings")
    return tuple(values)


SOCKS, HTTP, METRICS = ports()
