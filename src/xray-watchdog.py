#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Monitor the local proxy and rotate through verified alternatives."""

import collections
import concurrent.futures
import contextlib
import copy
import fcntl
import glob
import http.client
import ipaddress
import json
import os
import pathlib
import random
import re
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

LIB = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
import policy2 as policy
import runtime

VERSION = 2
CONFIG_DIR = str(policy.PROFILES)
ACTIVE_CONFIG = str(policy.STORE / "active.json")
STATE_FILE = str(policy.STORE / "state.json")
SURVEY_FILE = str(policy.STORE / "survey.json")
SHARE_SOCKS_PORT = 10818
SHARE_HTTP_PORT = 10819
SHARE_TAGS = ("share-socks", "share-http")

BLOCKED_COUNTRIES = set()
HTTP_PROXY = f"http://127.0.0.1:{policy.HTTP}"
SOCKS_PORT = policy.SOCKS
PROBE_URL = "https://www.gstatic.com/generate_204"  # liveness, never rate-limited
IP_URL = "https://api.ipify.org"  # which address we come out of
GEO_URL = "https://ipinfo.io/{ip}/json"  # looked up WITHOUT the proxy:
# exit addresses are shared by every
# customer, so lookups through the
# tunnel get throttled at random

NET_HOST = "1.1.1.1"  # reachable without DNS
NET_PORT = 443
DNS_HOST = "cloudflare.com"

PROBE_TIMEOUT = 8
GEO_TIMEOUT = 12
NET_TIMEOUT = 3
CHECK_INTERVAL = 30  # seconds between traffic probes
COUNTRY_RECHECK = 600  # seconds between exit-country checks
CONFIRM_DELAY = 5
SETTLE_DELAY = 4
NET_RETRY = 5
COOLDOWN = 60
FAILURE_COOLDOWN = 1800  # a config that just failed waits 30 min for another turn
BLOCKED_MEMORY = 7 * 86400


OPTIONS = policy.settings()
events = collections.deque(maxlen=32)
network_issue = "offline"


def configure():
    global \
        OPTIONS, \
        CHECK_INTERVAL, \
        COUNTRY_RECHECK, \
        CONFIRM_DELAY, \
        FAILURE_COOLDOWN, \
        BLOCKED_COUNTRIES
    OPTIONS = policy.settings()
    m = OPTIONS["monitoring"]
    CHECK_INTERVAL = m["check_interval"]
    COUNTRY_RECHECK = m["country_recheck"]
    CONFIRM_DELAY = m["confirm_delay"]
    FAILURE_COOLDOWN = OPTIONS["failover"]["failure_cooldown"]
    BLOCKED_COUNTRIES = set(OPTIONS["preferences"]["blocked_countries"])


configure()


def event(kind, detail):
    events.append([time.time(), kind, detail])
    log(detail)


def log(msg):
    print(f"{time.strftime('%H:%M:%S')} {msg}", flush=True)


# ---------------------------------------------------------------- configs


def configs():
    return sorted(
        p
        for p in glob.glob(glob.escape(CONFIG_DIR) + "/*.json")
        if not os.path.islink(p) and os.path.isfile(p)
    )


def read_config(path):
    try:
        cfg = json.loads(policy.limited(path, 1024 * 1024))
        if (
            not isinstance(cfg, dict)
            or not cfg.get("outbounds")
            or not isinstance(cfg["outbounds"], list)
        ):
            raise ValueError("missing outbounds")
        if not all(isinstance(item, dict) for item in cfg["outbounds"]):
            raise ValueError("invalid outbound")
        return cfg
    except (OSError, ValueError, RecursionError) as e:
        log(f"skipping {os.path.basename(path)} ({type(e).__name__})")
        return {}


def remarks(path):
    return policy.safe_label(read_config(path).get("remarks", os.path.basename(path)))


def unsupported(path):
    """Only supported upstream proxy profiles are eligible."""
    out = read_config(path).get("outbounds") or [{}]
    return not policy.outbound_mode(out[0])


# ---------------------------------------------------------------- probing

CHECKS = {
    PROBE_URL: 204,
    "https://cp.cloudflare.com/generate_204": 204,
    "https://captive.apple.com/hotspot-detect.html": 200,
}
latency = None
_country_cache = {}


def fetch(url, timeout=PROBE_TIMEOUT, direct=False):
    proxy = {} if direct else {"http": HTTP_PROXY, "https": HTTP_PROXY}
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler(proxy))
        with opener.open(url, timeout=timeout) as resp:
            body = resp.read(4096).decode("utf-8", "replace").strip()
            if url in CHECKS and (
                resp.status != CHECKS[url]
                or resp.url != url
                or (resp.status == 200 and "<body>success</body>" not in body.lower())
            ):
                log(f"unexpected connectivity response from {urllib.parse.urlsplit(url).hostname}")
                return None
            return body
    except (OSError, ValueError, http.client.HTTPException) as e:
        cause = getattr(e, "reason", e)
        log(
            f"{urllib.parse.urlsplit(url).hostname} failed ({type(cause).__name__}, "
            f"code {getattr(e, 'code', getattr(cause, 'errno', None))})"
        )
        return None


def probe():
    global latency

    def timed(url):
        start = time.monotonic()
        if fetch(url) is not None:
            return round(1000 * (time.monotonic() - start))

    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        timings = sorted(t for t in pool.map(timed, CHECKS) if t is not None)
    latency = timings[1] if len(timings) >= 2 else None
    return latency is not None


def country_of(ip):
    if not ip:
        return None
    try:
        ip = str(ipaddress.ip_address(ip))
    except ValueError:
        return None
    cc, expiry = _country_cache.get(ip, (None, 0))
    if expiry > time.monotonic():
        return cc
    for direct in (True, False):
        body = fetch(GEO_URL.format(ip=ip), GEO_TIMEOUT, direct=direct)
        try:
            cc = json.loads(body or "{}").get("country")
            if isinstance(cc, str) and re.fullmatch("[A-Z]{2}", cc):
                _country_cache[ip] = cc, time.monotonic() + 600
                return cc
        except (ValueError, AttributeError):
            continue
    log("country lookup inconclusive")
    return None


def exit_info():
    try:
        ip = str(ipaddress.ip_address(fetch(IP_URL) or ""))
    except ValueError:
        log("exit IP unavailable")
        return None, None
    return ip, country_of(ip)


def network_ready():
    global network_issue
    for host in (NET_HOST, "8.8.8.8"):
        try:
            socket.create_connection((host, NET_PORT), NET_TIMEOUT).close()
            break
        except OSError:
            continue
    else:
        network_issue = "offline"
        return False
    for name in (DNS_HOST, "www.gstatic.com"):
        try:
            socket.getaddrinfo(name, 443)
            return True
        except OSError:
            continue
    network_issue = "DNS unavailable"
    return False


def xray_main_pid():
    return runtime.status().get("pid")


def foreign_port_owner():
    if not xray_main_pid() and not runtime.ports_free():
        return "Another application"
    return None


# ---------------------------------------------------------------- memory


def load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as e:
        log(f"cannot load {os.path.basename(path)} ({type(e).__name__})")
        return default


def survey_map():
    """What we know about each config, from the survey plus live experience."""
    data = load_json(SURVEY_FILE, {})
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        return {}
    result = {}
    for r in data["results"]:
        if not isinstance(r, dict) or not isinstance(r.get("config"), str):
            continue
        if not isinstance(r.get("country"), (str, type(None))):
            continue
        for key in (
            "wins",
            "losses",
            "latency",
            "lifetime",
            "streak",
            "at",
            "country_at",
            "last_ok",
            "last_fail",
        ):
            if not isinstance(r.get(key), (int, float)) or not 0 <= r[key] <= 1e12:
                r.pop(key, None)
        result[r["config"]] = r
    return result


BASE = str(policy.STORE)
STATUS = BASE + "/status.json"
LOCK = BASE + "/switch.lock"
BACKUP = BASE + "/previous.json"


@contextlib.contextmanager
def locked(path):
    with open(path, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


@contextlib.contextmanager
def subscription_read():
    try:
        fd = os.open(policy.STORE / "refresh.lock", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        yield
        return
    with os.fdopen(fd, "rb") as f:
        fcntl.flock(f, fcntl.LOCK_SH)
        yield


def atomic(path, content, mode=0o600):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(content)
            os.fchmod(fd, 0o600)
            f.flush()
            os.fsync(fd)
        os.replace(tmp, path)
        directory = os.open(os.path.dirname(path), os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        pathlib.Path(tmp).unlink(missing_ok=True)


def remember(path, ok, country, duration=None, delay=None):
    if not path:
        return
    with locked(BASE + "/survey.lock"):
        known = survey_map()
        r = known.setdefault(path, {"config": path})
        now = time.time()
        r.update(
            label=remarks(path),
            ok=ok,
            at=now,
            country=country or r.get("country"),
            streak=0 if ok else r.get("streak", 0) + 1,
        )
        if country:
            r["country_at"] = now
        key = "wins" if ok else "losses"
        r[key] = r.get(key, 0) + 1
        r["last_ok" if ok else "last_fail"] = now
        for key, value in (("lifetime", duration), ("latency", delay)):
            if value is not None:
                r[key] = round(0.7 * r.get(key, value) + 0.3 * value, 2)
        atomic(SURVEY_FILE, json.dumps({"results": list(known.values())}).encode(), 0o600)


def save_state(path, country, group=None):
    # One commit for the route and its recovery policy. PENDING rolls both back.
    state = dict(config=path, country=country, at=time.time())
    if group is not None:
        state["group"] = group
    atomic(STATE_FILE, json.dumps(state).encode())


def last_config():
    return load_json(STATE_FILE, {}).get("config")


# ---------------------------------------------------------------- switching


def candidates(current, randomized=False):
    """Configs worth trying, best first, starting after the current one.

    Nothing is excluded for failing once: this provider throttles repeated
    connections, so a failure often means "not right now" rather than "broken".
    Recent failures simply go to the back of the queue and come round again.
    With randomized=True each group is shuffled (stale still last) — used by
    the manual `watchdog hop` command.
    """
    known = survey_map()
    now = time.time()
    pool = [p for p in configs() if not unsupported(p)]
    if not pool:
        return []
    if current in pool:
        start = pool.index(current)
        pool = pool[start + 1 :] + pool[: start + 1]

    fresh, stale = [], []
    for p in pool:
        k = known.get(p, {})
        if (
            k.get("country") in BLOCKED_COUNTRIES
            and now - (k.get("country_at", k.get("at")) or 0) < BLOCKED_MEMORY
        ):
            continue
        failed_at = k.get("last_fail") or 0
        (stale if now - failed_at < FAILURE_COOLDOWN else fresh).append(p)
    if randomized:
        random.shuffle(fresh)
        random.shuffle(stale)
    else:

        def score(path):
            r = known.get(path, {})
            wins = r.get("wins", int(bool(r.get("ok"))))
            rate = (wins + 1) / (wins + r.get("losses", 0) + 2)
            recent = max(0, 1 - (now - (r.get("last_ok") or 0)) / 86400)
            return (
                3 * rate
                + recent
                + min(1, r.get("lifetime", 0) / 3600)
                - min(2, r.get("latency", 500) / 1500)
                - r.get("streak", 0)
            )

        for group in (fresh, stale):
            group.sort(key=score, reverse=True)
    return fresh + stale


def share_credentials():
    """Only an already deployed LAN listener enables sharing across switches."""
    cfg = load_json(ACTIVE_CONFIG, {})
    by_tag = {i.get("tag"): i for i in cfg.get("inbounds", [])}
    if not all(tag in by_tag for tag in SHARE_TAGS):
        return None
    socks, http = (by_tag[tag] for tag in SHARE_TAGS)
    account = socks["settings"]["accounts"][0]
    return dict(account, socks_port=socks["port"], http_port=http["port"])


def with_share(cfg, creds):
    """Attach authenticated LAN SOCKS/HTTP inbounds that use the same proxy outbound."""
    cfg = copy.deepcopy(cfg)
    socks_port = int(creds.get("socks_port", SHARE_SOCKS_PORT))
    http_port = int(creds.get("http_port", SHARE_HTTP_PORT))
    account = {"user": creds["user"], "pass": creds["pass"]}
    sniff = {"destOverride": ["http", "tls", "quic"], "enabled": True}

    inbounds = [i for i in (cfg.get("inbounds") or []) if i.get("tag") not in SHARE_TAGS]
    inbounds += [
        {
            "listen": "0.0.0.0",
            "port": socks_port,
            "protocol": "socks",
            "settings": {
                "auth": "password",
                "accounts": [account],
                "udp": True,
                "userLevel": 8,
            },
            "sniffing": sniff,
            "tag": "share-socks",
        },
        {
            "listen": "0.0.0.0",
            "port": http_port,
            "protocol": "http",
            "settings": {
                "accounts": [account],
                "allowTransparent": False,
                "userLevel": 8,
            },
            "sniffing": sniff,
            "tag": "share-http",
        },
    ]
    cfg["inbounds"] = inbounds

    routing = cfg.setdefault("routing", {})
    rules = list(routing.get("rules") or [])
    # DNS for share clients via the tunnel, same as local socks
    want = {"inboundTag": ["share-socks", "share-http"], "outboundTag": "proxy", "port": "53"}
    if not any(r.get("inboundTag") == want["inboundTag"] and r.get("port") == "53" for r in rules):
        # insert after metrics rule if present, else at front
        insert_at = 1 if rules and "metrics_in" in (rules[0].get("inboundTag") or []) else 0
        rules.insert(insert_at, want)
        routing["rules"] = rules
    return cfg


def stage_config(path, creds=None):
    """Write path (+ share inbounds) to a temp file; caller copies it into place."""
    cfg = read_config(path)
    if not cfg:
        raise ValueError("invalid configuration")
    creds = creds or share_credentials()
    if creds:
        cfg = with_share(cfg, creds)
    if not cfg:
        raise RuntimeError(f"could not read config: {path}")
    fd, tmp = tempfile.mkstemp(
        dir=os.path.dirname(ACTIVE_CONFIG), prefix="xray-deploy-", suffix=".json"
    )
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=4)
        f.write("\n")
    return tmp


def share_listening(creds):
    for port in (
        int(creds.get("socks_port", SHARE_SOCKS_PORT)),
        int(creds.get("http_port", SHARE_HTTP_PORT)),
    ):
        try:
            with socket.create_connection(("127.0.0.1", port), 0.4):
                pass
        except OSError:
            return False
    return True


PENDING = BASE + "/pending.json"
GOOD = BASE + "/good.json"


def restart():
    if not runtime.request("restart").get("ok"):
        raise subprocess.SubprocessError("Managed proxy restart failed")


def restore():
    if not os.path.exists(PENDING):
        return
    event("rollback", "restoring pre-switch configuration")
    atomic(ACTIVE_CONFIG, pathlib.Path(BACKUP).read_bytes(), 0o600)
    atomic(STATE_FILE, pathlib.Path(PENDING).read_bytes())
    restart()
    os.unlink(PENDING)


def change_share(disable=False, rotate=False, force=False):
    """Commit sharing and its password with the same rollback record as a switch."""
    with locked(LOCK), subscription_read():
        restore()
        creds = share_credentials()
        if disable and not creds:
            return None
        if not disable and creds and not rotate and not force and share_listening(creds):
            return creds
        cfg = read_config(last_config())
        if not cfg:
            raise OSError("Current profile unavailable.")
        if disable:
            creds = None
        else:
            if rotate or not creds:
                creds = {
                    "user": "share",
                    "pass": secrets.token_urlsafe(18),
                    "socks_port": SHARE_SOCKS_PORT,
                    "http_port": SHARE_HTTP_PORT,
                }
            cfg = with_share(cfg, creds)
        payload = json.dumps(cfg).encode()
        runtime.validate_profile(cfg)
        atomic(BACKUP, pathlib.Path(ACTIVE_CONFIG).read_bytes())
        atomic(PENDING, pathlib.Path(STATE_FILE).read_bytes())
        try:
            atomic(ACTIVE_CONFIG, payload)
            restart()
            if creds and not share_listening(creds):
                raise OSError("LAN ports unavailable.")
            os.unlink(PENDING)
        finally:
            restore()
        return creds


def verify():
    if not probe():
        return False, None
    ip, country = exit_info()
    log(f"exit {ip or 'unknown'} ({country or 'unverified'})")
    return country not in BLOCKED_COUNTRIES, country


def preflight(path):
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(LIB / "probe2.py"), path],
            capture_output=True,
            timeout=32,
            check=True,
            cwd="/",
        )
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return dict(ok=False, reason="probe unavailable")


def group_order(group, pool, current, activating):
    """Re-resolve the inventory. Never reuse the path of a replaced profile."""
    from types import SimpleNamespace

    import records2 as records

    # The CLI loads this file as an unregistered module.
    wd = SimpleNamespace(
        configs=configs,
        read_config=read_config,
        last_config=last_config,
        survey_map=survey_map,
        BLOCKED_MEMORY=BLOCKED_MEMORY,
    )
    with records.db() as conn:
        rows = records.ranking(conn, wd, OPTIONS)
    allowed = set(pool)
    by_id = {
        r["id"]: r for r in rows if r["path"] in allowed and not r["metered"] and not r["blocked"]
    }
    if activating and any(i not in by_id for i in group["members"]):
        return {}
    selected = [
        by_id[i]
        for i in group["members"]
        if i in by_id and (activating or by_id[i]["path"] != current)
    ]
    if group["auto"]:
        selected.sort(key=lambda r: r["ms"] if r["ms"] is not None else float("inf"))
    if not activating:
        # Give later members a turn when the per-cycle attempt cap is reached.
        known = survey_map()
        now = time.time()

        def deferred(row):
            last = known.get(row["path"], {}).get("last_fail") or 0
            return last if now - last < FAILURE_COOLDOWN else 0

        selected.sort(key=deferred)
    return {r["path"]: r["id"] for r in selected}


def change_group(group, expected):
    """Serialize group activation with other switches, refresh and recovery."""
    with runtime.lock("command.lock", True), runtime.lock("switch.lock", True), subscription_read():
        restore()
        old = load_json(STATE_FILE, {})
        if (old.get("group") or {}).get("id", "") != expected:
            return dict(error="group_changed")
        if group is None:
            old.pop("group", None)
            atomic(STATE_FILE, json.dumps(old).encode())
            return dict(ok=True)
        if policy.MANUAL_ONLY.exists():
            return dict(error="auto_paused")
        if not policy.valid_server_group(group):
            return dict(error="bad_group")
        status = runtime.status()
        if not status.get("server_groups") or status.get("xray-watchdog") != "active":
            return dict(error="group_upgrade")
        if status.get("xray") != "active":
            return dict(error="stopped")
        events.extend(load_json(STATUS, {}).get("events", []))
        ok, cc = rotate(old.get("config"), group=group, activating=True)
        if not ok:
            return dict(error="group_failed")
        report("verified" if cc else "unverified", cc, True)
        return dict(ok=True)


def rotate(
    current,
    only=None,
    expected_country=None,
    expected_id=None,
    force_country=False,
    *,
    group=None,
    activating=False,
):
    offset = awake_clock()
    order = [only] if only else candidates(current)
    if not only and not activating:
        state = load_json(STATE_FILE, None)
        if not isinstance(state, dict):
            event("failure", "Missing route state · automatic switch deferred")
            return False, None
        if "group" in state:
            group = state["group"]
            if not policy.valid_server_group(group):
                event("failure", "Invalid backup group · automatic switch deferred")
                return False, None
    pinned = {}
    if group is not None:
        try:
            pinned = group_order(group, order, current, activating)
        except (OSError, ValueError, sqlite3.Error):
            event("failure", "Backup group unavailable · automatic switch deferred")
            return False, None
        order = list(pinned)[: OPTIONS["failover"]["max_consecutive_failures"]]
    elif not only:
        order = [p for p in order if p != current]
        ranked, ready = policy.plan(order, OPTIONS)
        ranked.extend(p for p in order if p not in ranked)
        fresh = set()
        known = survey_map()
        for p in ranked:
            if time.time() - (known.get(p, {}).get("last_fail") or 0) >= FAILURE_COOLDOWN:
                fresh.add(p)
        order = sorted(ranked, key=lambda p: (p not in fresh, p not in ready))
        order = order[: OPTIONS["failover"]["max_consecutive_failures"]]
    if not order:
        log("no eligible configurations")
        return False, None
    try:
        for path in order:
            if interrupted(offset) or foreign_port_owner() or not network_ready():
                log("switch interrupted by port ownership or network change")
                break
            log(f"trying {remarks(path)}")
            if not only:
                if (
                    activating
                    and path == current
                    and not os.path.exists(PENDING)
                    and policy.fingerprint(path) == pinned[path]
                    and read_config(path).get("outbounds")
                    == read_config(ACTIVE_CONFIG).get("outbounds")
                ):
                    ok, country = verify()
                    if ok and not interrupted(offset):
                        state = load_json(STATE_FILE, {})
                        state["group"] = group
                        atomic(STATE_FILE, json.dumps(state).encode())
                        return True, country
                    continue
                trial = preflight(path)
                if interrupted(offset):
                    break
                if trial.get("reason") in ("busy", "probe unavailable", "profile changed"):
                    event("probe", "Isolated check unavailable · deferring rotation")
                    break
                if not trial.get("ok"):
                    if not network_ready():
                        event("probe", "Network unavailable during checks")
                        break
                    event("probe", "Isolated candidate rejected")
                    remember(path, False, trial.get("country"))
                    continue
                expected_id = trial.get("id")
                if group is not None and pinned[path] != expected_id:
                    continue
                if not network_ready() or foreign_port_owner():
                    event("probe", "Network or port ownership changed during isolated checks")
                    break
                # Do not disturb a tunnel that recovered during screening.
                if (
                    not activating
                    and not os.path.exists(PENDING)
                    and current
                    and not force_country
                    and probe()
                ):
                    event("recovery", "Current route recovered before switching")
                    return False, None
            try:
                if expected_id and policy.fingerprint(path) != expected_id:
                    log("candidate changed since test")
                    continue
                tmp = stage_config(path)
                try:
                    payload = pathlib.Path(tmp).read_bytes()
                    runtime.validate_profile(json.loads(payload))
                    if expected_id and policy.fingerprint(path) != expected_id:
                        log("candidate changed during validation")
                        continue
                finally:
                    os.unlink(tmp)
            except (
                OSError,
                RuntimeError,
                ValueError,
                TypeError,
                KeyError,
                OverflowError,
                AttributeError,
                subprocess.SubprocessError,
            ) as e:
                log(f"config validation failed ({type(e).__name__})")
                remember(path, False, None)
                continue
            if interrupted(offset):
                event("wake", "Suspended during screening · switch deferred")
                break
            if not os.path.exists(PENDING):
                atomic(BACKUP, pathlib.Path(ACTIVE_CONFIG).read_bytes(), 0o600)
                atomic(PENDING, json.dumps(load_json(STATE_FILE, {})).encode(), 0o600)
            atomic(ACTIVE_CONFIG, payload, 0o600)
            try:
                restart()
                time.sleep(SETTLE_DELAY)
                ok, country = verify()
                if expected_country and country != expected_country:
                    log("exit did not match requested country")
                    ok = False
            except subprocess.SubprocessError as e:
                log(f"restart failed ({type(e).__name__})")
                ok, country = False, None
            if interrupted(offset):
                event("wake", "Suspended during switch · restoring previous route")
                break
            if not ok:
                log(f"rejected ({country or 'traffic check failed'})")
                remember(path, False, country)
                continue
            remember(path, True, country, delay=latency)
            if country:
                atomic(GOOD, payload, 0o600)
            save_state(path, country, group)
            os.unlink(PENDING)
            return True, country
        log("no acceptable replacement")
        return False, None
    finally:
        restore()


def report(status, country, checked=False, recovery=None):
    now = time.time()
    data = load_json(STATUS, {})
    history = [row for row in data.get("history", []) if now - row[0] < 86400][-15:]
    obs = data.get("observations", {})
    obs = {str(r[0]): obs[str(r[0])] for r in history if str(r[0]) in obs}
    if checked or recovery is not None:
        history.append([now, status in ("verified", "unverified"), recovery])
        obs[str(now)] = dict(
            config=last_config(),
            status=status,
            ms=latency if status in ("verified", "unverified", "blocked") else None,
        )
    data.update(
        version=VERSION,
        observations=obs,
        events=list(events),
        status=status,
        country=country,
        updated=now,
        history=history,
        config=last_config(),
    )
    if checked and status not in ("standby", "waking"):
        data.update(probed=now, latency=latency)
    atomic(STATUS, json.dumps(data).encode())


def show_status():
    data = load_json(STATUS, {})
    print("Watchdog ·", data.get("status", "pending"))
    print("Use watchdog status for 24-hour history")


def awake_clock():
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()


def interrupted(offset):
    return awake_clock() - offset > 4


def main():
    log("Watchdog started · two of three endpoints required")
    next_geo = retry = failures = 0
    selected = country = None
    sleep_offset = awake_clock()
    while True:
        configure()
        if interrupted(sleep_offset):
            event("wake", "Resuming after suspend · waiting for networking")
            report("waking", None, True)
            time.sleep(OPTIONS["monitoring"]["wake_grace"])
            sleep_offset = awake_clock()
            next_geo = retry = 0
        with locked(LOCK), subscription_read():
            restore()
            state = load_json(STATE_FILE, {})
            current = state.get("config")
            if selected != state.get("at"):
                selected = state.get("at")
                country = None
                next_geo = failures = retry = 0
            if foreign_port_owner():
                report("standby", None, True)
                next_geo = 0
            else:
                healthy = probe()
                if not healthy:
                    time.sleep(CONFIRM_DELAY)
                    healthy = probe()
                if interrupted(sleep_offset):
                    continue
                now = time.monotonic()
                if not healthy and not network_ready():
                    report(network_issue, None, True)
                    next_geo = 0
                else:
                    if not healthy and now >= retry and xray_main_pid() is None:
                        event("restart", "Proxy stopped · restarting current profile")
                        try:
                            restart()
                            time.sleep(SETTLE_DELAY)
                            healthy = probe()
                            next_geo = 0
                        except subprocess.SubprocessError:
                            event("restart", "Current proxy profile could not restart")
                    if healthy and time.monotonic() >= next_geo:
                        _, country = exit_info()
                        next_geo = time.monotonic() + (
                            COUNTRY_RECHECK if country else CHECK_INTERVAL
                        )
                        if country and country not in BLOCKED_COUNTRIES and current:
                            atomic(GOOD, pathlib.Path(ACTIVE_CONFIG).read_bytes(), 0o600)
                            remember(current, True, country, delay=latency)
                        if not country:
                            log("country unverified · retrying next check")
                    if healthy and country not in BLOCKED_COUNTRIES:
                        report("verified" if country else "unverified", country, True)
                        failures = retry = 0
                    elif not healthy and policy.MANUAL_ONLY.exists():
                        # Keep monitoring. Never suppress the blocked-country path above/below.
                        if not failures:
                            event("failure", "Proxy down · auto-switch paused")
                        report("down", None, True)
                        failures, retry, next_geo = 1, 0, 0
                    elif time.monotonic() < retry:
                        report("blocked" if healthy else "down", country if healthy else None, True)
                    elif not network_ready():
                        report(network_issue, None, True)
                    else:
                        reason = "blocked" if healthy else "down"
                        event("failure", "Proxy " + reason + " · checking replacements")
                        report(reason, country if healthy else None, True)
                        remember(
                            current,
                            False,
                            country if healthy else None,
                            max(0, time.time() - selected) if selected else None,
                        )
                        start = time.monotonic()
                        ok, cc = rotate(current, force_country=healthy)
                        next_geo = 0
                        if ok:
                            selected = load_json(STATE_FILE, {}).get("at")
                            country = cc
                            failures = retry = 0
                            next_geo = time.monotonic() + (
                                COUNTRY_RECHECK if cc else CHECK_INTERVAL
                            )
                            report(
                                "verified" if cc else "unverified",
                                cc,
                                True,
                                round(time.monotonic() - start, 2),
                            )
                        elif probe() and reason != "blocked":
                            report("unverified", None, True)
                            failures = retry = 0
                        else:
                            failures += 1
                            delay = min(
                                900, OPTIONS["failover"]["retry_after"] * 2 ** min(4, failures - 1)
                            )
                            retry = time.monotonic() + delay
                            event("backoff", f"No replacement · retry in {delay}s")
                            report("rollback · retry pending", None)
        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    if sys.argv[1:] == ["status"]:
        show_status()
    elif len(sys.argv) in (3, 5) and sys.argv[1] == "--try":
        with locked(LOCK), subscription_read():
            restore()
            target = sys.argv[2]
            if target not in configs() or os.path.islink(target):
                sys.exit("invalid target")
            country, identity = sys.argv[3:] if len(sys.argv) == 5 else ("", "")
            events.extend(load_json(STATUS, {}).get("events", []))
            ok, country = rotate(last_config(), target, country, identity)
            if ok:
                report("verified" if country else "unverified", country, True)
            sys.exit(0 if ok else 1)
    elif len(sys.argv) == 1:
        with runtime.lock("server-groups.lock"):
            main()
    else:
        sys.exit("invalid command")
