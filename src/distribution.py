"""Install immutable per-user releases. Verify every download before running code."""

import fcntl
import hashlib
import io
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import policy2 as policy

LIB = Path(__file__).resolve().parent
# The repository keeps public metadata next to install.sh. The signed ZIP and
# installed releases retain their flat runtime manifest for legacy updaters.
PROJECT = LIB.parent if LIB.name == "src" and not (LIB / "VERSION").is_file() else LIB


def program_file(name):
    return (PROJECT if name in ("VERSION", "release.pub") else LIB) / name


VERSION = program_file("VERSION").read_text().strip()
FEED = "https://github.com/spacekestrel/watchdog/releases/latest/download"
ASSET = "watchdog-desktop.zip"
CURRENT = policy.ROOT / "current"
PREVIOUS = policy.ROOT / "previous"
VERSIONS = policy.ROOT / "versions"
BOOT = policy.HOME / ".local/bin/watchdog"
MARKER = policy.ROOT / "installed.json"
AUTOSTART = (
    Path(os.environ.get("XDG_CONFIG_HOME") or policy.HOME / ".config")
    / "autostart/watchdog-desktop.desktop"
)
PROGRAM = (
    "VERSION",
    "launch",
    "watchdog",
    "runtime.py",
    "manage.py",
    "distribution.py",
    "onboard.py",
    "agent2.py",
    "art.txt",
    "console2.py",
    "jobs3.py",
    "personality3.py",
    "policy2.py",
    "probe2.py",
    "records2.py",
    "screen3.py",
    "tui3.py",
    "xray-refresh.py",
    "xray-watchdog.py",
    "settings.example.toml",
    "release.pub",
    "xray.lock",
)
MACHINES = {
    "x86_64": "64",
    "amd64": "64",
    "i386": "32",
    "i686": "32",
    "aarch64": "arm64-v8a",
    "arm64": "arm64-v8a",
    "armv7l": "arm32-v7a",
    "armv6l": "arm32-v6",
    "armv5tel": "arm32-v5",
    "loongarch64": "loong64",
    "riscv64": "riscv64",
    "ppc64": "ppc64",
    "ppc64le": "ppc64le",
    "s390x": "s390x",
    "mips": "mips32",
    "mipsel": "mips32le",
    "mips64": "mips64",
    "mips64el": "mips64le",
}


def version_number(value):
    if not re.fullmatch(r"[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}", value):
        raise ValueError("Invalid Watchdog release number")
    return tuple(map(int, value.split(".")))


def requirements():
    if sys.platform != "linux" or sys.version_info < (3, 11):
        raise ValueError("Use Linux with Python 3.11 or newer")
    if os.geteuid() == 0 or os.getuid() != os.geteuid():
        raise ValueError("Install and run as a regular desktop user, without sudo")
    if not policy.HOME.is_absolute() or not AUTOSTART.is_absolute():
        raise ValueError("Use absolute paths for HOME and XDG_CONFIG_HOME")
    if not shutil.which("setpriv"):
        raise ValueError("Install util-linux for the setpriv command")
    if not shutil.which("openssl") or subprocess.check_output(["openssl", "version"]).split()[
        1
    ].split(b".")[0] not in (b"3", b"4"):
        raise ValueError("Install OpenSSL 3 or newer to verify signed releases")
    import ctypes

    if not hasattr(ctypes.CDLL(None), "renameat2"):
        raise ValueError("This Linux installation needs renameat2 for safe profile updates")
    if not hasattr(os, "memfd_create") or not Path("/proc/self/fd").is_dir():
        raise ValueError("This Linux installation needs /proc and memfd_create")


class HTTPSOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != "https":
            raise ValueError("Insecure download redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url, limit):
    if urllib.parse.urlsplit(url).scheme != "https":
        raise ValueError("Downloads require HTTPS")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), HTTPSOnly())
    req = urllib.request.Request(url, headers={"User-Agent": "WatchdogDesktop/" + VERSION})
    with opener.open(req, timeout=45) as response:
        payload = response.read(limit + 1)
    if not payload or len(payload) > limit:
        raise ValueError("Invalid download size")
    return payload


def xray_release(folder):
    version, *lines = (folder / "xray.lock").read_text().splitlines()
    if not re.fullmatch(r"v\d+\.\d+\.\d+", version):
        raise ValueError("Invalid pinned Xray release")
    machine = platform.machine().lower()
    target = MACHINES.get(machine)
    pins = dict(line.split() for line in lines)
    if not target or target not in pins:
        raise ValueError("No pinned Xray build for this architecture")
    filename = f"Xray-linux-{target}.zip"
    return f"https://github.com/XTLS/Xray-core/releases/download/{version}/{filename}", pins[target]


def install_xray(stage, archive=None):
    url, digest = xray_release(stage)
    if (
        CURRENT.is_dir()
        and (CURRENT / "xray.lock").read_bytes() == (stage / "xray.lock").read_bytes()
    ):
        for name in ("xray", "XRAY-LICENSE"):
            shutil.copyfile(CURRENT / name, stage / name)
    else:
        print("Checking " + url.rsplit("/", 1)[1] + " against the pinned SHA-256…", flush=True)
        data = policy.limited(archive, 64 << 20) if archive else download(url, 64 << 20)
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Xray checksum mismatch. Installation stopped")
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            for src, dst in (("xray", "xray"), ("LICENSE", "XRAY-LICENSE")):
                if package.getinfo(src).file_size > 128 << 20:
                    raise ValueError("Invalid Xray archive")
                (stage / dst).write_bytes(package.read(src))
    (stage / "xray").chmod(0o700)


def verify(stage):
    """Smoke-test a candidate version with no active listeners or settings changes."""
    subprocess.run(
        [sys.executable, "-IB", str(stage / "watchdog"), "help"],
        check=True,
        timeout=15,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    subprocess.run(
        [sys.executable, "-IB", str(stage / "manage.py"), "--smoke"],
        check=True,
        timeout=30,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    active = policy.STORE / "active.json"
    if active.is_file():
        subprocess.run(
            [str(stage / "xray"), "run", "-test", "-config", str(active)],
            check=True,
            timeout=15,
            capture_output=True,
        )


def link_release(link, version):
    version_number(version)
    temp = policy.ROOT / (".link-" + str(os.getpid()))
    temp.symlink_to("versions/" + version)
    try:
        os.replace(temp, link)
    finally:
        temp.unlink(missing_ok=True)


def activate(stage, archive=None):
    version = (stage / "VERSION").read_text().strip()
    version_number(version)
    dest = VERSIONS / version
    if dest.exists():
        if any((dest / f).read_bytes() != (stage / f).read_bytes() for f in PROGRAM):
            raise ValueError("This version already exists with different contents")
        verify(dest)
    else:
        install_xray(stage, archive)
        verify(stage)
        stage.rename(dest)
    if CURRENT.is_dir():
        link_release(PREVIOUS, CURRENT.resolve().name)
    link_release(CURRENT, version)


def check_signature(data, signature):
    # Ed25519 verification via the installed, pinned publisher public key.
    with tempfile.TemporaryDirectory(dir=policy.ROOT) as folder:
        payload = Path(folder) / "archive"
        sig = Path(folder) / "signature"
        payload.write_bytes(data)
        sig.write_bytes(signature)
        result = subprocess.run(
            [
                "openssl",
                "pkeyutl",
                "-verify",
                "-rawin",
                "-pubin",
                "-inkey",
                str(program_file("release.pub")),
                "-in",
                str(payload),
                "-sigfile",
                str(sig),
            ],
            capture_output=True,
            timeout=10,
        )
        if result.returncode:
            raise ValueError("Invalid Watchdog signature. Current release retained")


def unpack(data, stage):
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        for name in PROGRAM:
            if package.getinfo(name).file_size > 2 << 20:
                raise ValueError("Invalid Watchdog archive")
            (stage / name).write_bytes(package.read(name))
    for name in ("launch", "watchdog"):
        (stage / name).chmod(0o700)


def update(check=False):
    data = download(FEED + "/" + ASSET, 12 << 20)
    signature = download(FEED + "/" + ASSET + ".sig", 1024)
    check_signature(data, signature)
    with tempfile.TemporaryDirectory(dir=VERSIONS) as temp:
        stage = Path(temp) / "release"
        stage.mkdir(mode=0o700)
        unpack(data, stage)
        candidate = (stage / "VERSION").read_text().strip()
        current = (CURRENT / "VERSION").read_text().strip()
        if version_number(candidate) <= version_number(current):
            return "Already up to date · " + current
        if check:
            return f"New version {candidate} available · run watchdog update"
        activate(stage)
        return f"Installed {candidate} · reopen the dashboard. Running services update on their next start."


def rollback():
    if not PREVIOUS.is_symlink() or PREVIOUS.resolve().parent != VERSIONS.resolve():
        raise ValueError("No previous release available")
    dest = PREVIOUS.resolve()
    previous = version_number(dest.name)
    if previous < (0, 4, 0) and (policy.STORE / "ai.json").exists():
        raise ValueError("Run watchdog ai disable before rolling back assistant support.")
    if previous < (0, 3, 0):
        sources = json.loads(policy.limited(policy.PROVIDERS, 262144)).values()
        if any(isinstance(v, dict) and v.get("kind") == "quick" for v in sources):
            raise ValueError(
                "Switch away from and remove the dashboard proxy group before rolling back."
            )
        # A replaced provider can still have a pinned original profile.
        for path in policy.PROFILES.glob("*.json"):
            profile = json.loads(policy.limited(path, 1024 * 1024))
            if profile.get("watchdogMetered"):
                raise ValueError(
                    "Switch away from metered proxies and refresh before rolling back."
                )
            if previous < (0, 2, 0) and profile["outbounds"][0]["protocol"] != "vless":
                raise ValueError(
                    "The previous version supports subscriptions only. Switch to a subscription, remove local providers and run watchdog refresh before rolling back."
                )
        if previous < (0, 2, 0) and any(not isinstance(value, str) for value in sources):
            raise ValueError(
                "The previous version supports subscriptions only. Remove local providers before rolling back."
            )
    verify(dest)
    (policy.STORE / "auto-off").touch(mode=0o600)
    link_release(CURRENT, dest.name)
    PREVIOUS.unlink()
    return f"Restored {dest.name} · automatic updates paused"


def owned(link, target):
    return link.is_symlink() and os.readlink(link) == str(target)


def desktop_file():
    # Escape both Desktop Entry string escapes and Exec field codes.
    arg = str(BOOT).replace("%", "%%")
    for ch in ("\\", '"', "`", "$"):
        arg = arg.replace(ch, "\\" + ch)
    arg = arg.replace("\\", "\\\\")
    if any(ch in arg for ch in "\r\n"):
        raise ValueError("Unsupported launcher path")
    return f'[Desktop Entry]\nType=Application\nName=Watchdog Desktop\nExec="{arg}" start\nTerminal=false\n'


def autostart(enabled):
    file = AUTOSTART
    if file.is_symlink() or (
        file.exists() and (not file.is_file() or file.read_text() != desktop_file())
    ):
        raise ValueError("A different login entry exists. It was left alone.")
    if enabled:
        policy.write(file, desktop_file())
    else:
        file.unlink(missing_ok=True)


def install(archive=None):
    import runtime

    requirements()
    if BOOT.exists() or BOOT.is_symlink():
        raise ValueError("~/.local/bin/watchdog already exists. No existing launcher was changed.")
    if policy.ROOT.is_symlink() or policy.ROOT.exists():
        raise ValueError(
            "Watchdog data already exists. Use watchdog update or recover the prior installation."
        )
    policy.ROOT.mkdir(mode=0o700, parents=True)
    try:
        VERSIONS.mkdir(mode=0o700)
        policy.PROFILES.mkdir(mode=0o700, parents=True)
        policy.write(policy.PROVIDERS, "{}")
        policy.write(policy.LIBRARY / "pinned", "")
        for offset in range(0, 20000, 100):
            ports = [10808 + offset, 10809 + offset, 11111 + offset]
            if runtime.ports_free(ports):
                break
        else:
            raise ValueError("No free proxy ports found")
        policy.write(policy.STORE / "ports.json", json.dumps(ports))
        policy.write(policy.SETTINGS, policy.as_toml(policy.DEFAULTS))
        stage = VERSIONS / "stage"
        stage.mkdir(mode=0o700)
        for name in PROGRAM:
            shutil.copyfile(program_file(name), stage / name)
        for name in ("watchdog", "launch"):
            (stage / name).chmod(0o700)
        activate(stage, archive)
        policy.write(MARKER, json.dumps({"application": "watchdog-desktop", "layout": 1}))
        BOOT.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        BOOT.symlink_to(CURRENT / "launch")
    except BaseException:
        if owned(BOOT, CURRENT / "launch"):
            BOOT.unlink()
        shutil.rmtree(policy.ROOT)
        raise
    print(f"Watchdog {VERSION} installed · {BOOT}")
    if str(BOOT.parent) not in os.environ.get("PATH", "").split(":"):
        print("To use the short command, add ~/.local/bin to your PATH or use the full path above.")


def require_install():
    root = policy.ROOT
    if (
        root.is_symlink()
        or root.stat().st_uid != os.getuid()
        or stat.S_IMODE(root.stat().st_mode) != 0o700
        or json.loads(policy.limited(MARKER)) != {"application": "watchdog-desktop", "layout": 1}
    ):
        raise ValueError("Cannot verify installation ownership")


def uninstall():
    import runtime

    require_install()
    allowed = {"versions", "current", "previous", "installed.json", "state"}
    if any(p.name not in allowed for p in policy.ROOT.iterdir()):
        raise ValueError(
            "Unrecognized files in the application folder. Move them before uninstalling."
        )
    with (
        MARKER.open("rb") as marker,
        runtime.lock("command.lock", True),
        runtime.lock("update.lock", True),
    ):
        try:
            fcntl.flock(marker, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Close the dashboard and any other Watchdog commands first.") from None
        runtime.stop()
        with runtime.lock("download.lock", True):
            if (
                AUTOSTART.is_file()
                and not AUTOSTART.is_symlink()
                and AUTOSTART.read_text() == desktop_file()
            ):
                AUTOSTART.unlink()
            if (policy.STORE / "ai.json").exists():
                import onboard

                onboard.disable_ai()
            if owned(BOOT, CURRENT / "launch"):
                BOOT.unlink()
            shutil.rmtree(policy.ROOT)
    print("Watchdog removed, including its private Xray, subscriptions and history.")
    print("Remove any proxy settings you added to your own applications.")
