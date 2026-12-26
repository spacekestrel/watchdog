# SPDX-License-Identifier: MPL-2.0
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
CURRENT = LIB if policy.SNAPPED else policy.ROOT / "current"
PREVIOUS = policy.ROOT / "previous"
VERSIONS = policy.ROOT / "versions"
BOOT = Path("/snap/bin/watchdog") if policy.SNAPPED else policy.HOME / ".local/bin/watchdog"
MARKER = policy.ROOT / "installed.json"
AUTOSTART = (
    Path(os.environ.get("XDG_CONFIG_HOME") or policy.HOME / ".config")
    / "autostart/watchdog-desktop.desktop"
)
if policy.SNAPPED:
    AUTOSTART = Path(os.environ["SNAP_USER_DATA"]) / ".config/autostart/watchdog.desktop"
INSTALL_ID = {"application": "watchdog-snap" if policy.SNAPPED else "watchdog-desktop", "layout": 1}

# Legacy updaters ignore new ZIP entries. The release builder includes these
# files in the signed distribution module as well, for the staging check only.
LEGACY_EXTRAS = {}
NOTICES = ("LICENSE", "NOTICE.md")
GUI_FILES = ("gui.py", "gui_model.py", "gui_art.py", "gui.css", "gui_office.py", "tray.py")
PROGRAM = (
    *GUI_FILES,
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


def complete_legacy_stage():
    """An old updater has verified the ZIP and copied only its known files."""
    if not LEGACY_EXTRAS or LIB.name != "release" or LIB.parent.parent != VERSIONS:
        return
    for name in (*GUI_FILES, *NOTICES):
        target = LIB / name
        payload = LEGACY_EXTRAS[name]
        if target.is_symlink():
            raise ValueError(f"Unexpected symlink in release: {name}")
        if not target.exists():
            with target.open("xb") as file:
                file.write(payload)
        elif target.read_bytes() != payload:
            raise ValueError(f"Inconsistent release file: {name}")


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
    req = urllib.request.Request(url, headers={"User-Agent": "Watchdog/" + VERSION})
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


def install_xray(stage, archive=None, *, reuse=False):
    url, digest = xray_release(stage)
    if (
        reuse
        and archive is None
        and (CURRENT / "xray").is_file()
        and not (CURRENT / "xray").is_symlink()
        and (CURRENT / "XRAY-LICENSE").is_file()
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


def vless_sample():
    import onboard

    return onboard.catalog()["build"](
        "vless://c81e728d-9d4c-4f63-af06-7f89cc14862c@example.invalid:443?security=tls&type=tcp"
    )[1]


def xray_status():
    path = Path(policy.XRAY)
    if not path.is_file() or not os.access(path, os.X_OK):
        return "unavailable"
    if policy.SNAPPED:
        return "Snap component"
    return "external" if path.is_symlink() else "private"


def configure_xray(*, external=None, archive=None):
    """Only explicit user actions can add an executable to an installed release."""
    if policy.SNAPPED:
        raise ValueError("Snap manages Xray. Use sudo snap install watchdog+xray.")
    import runtime

    with runtime.lock("update.lock", True):
        if CURRENT.resolve() != LIB:
            raise ValueError("Reopen Watchdog before configuring Xray.")
        with tempfile.TemporaryDirectory(dir=LIB) as tmp:
            stage = Path(tmp)
            candidate = stage / "xray"
            if external is not None:
                # The user selects a trusted executable, never its service or config.
                external = Path(external).expanduser().resolve(strict=True)
                if (
                    not external.is_file()
                    or not os.access(external, os.X_OK)
                    or external.is_relative_to(policy.ROOT)
                ):
                    raise ValueError("Choose a trusted executable outside Watchdog.")
                result = subprocess.run(
                    [external, "version"],
                    capture_output=True,
                    timeout=5,
                    stdin=subprocess.DEVNULL,
                )
                if result.returncode or not re.match(
                    rb"Xray [0-9]+[.][0-9]+[.][0-9]+", result.stdout
                ):
                    raise ValueError("Choose a compatible Xray executable.")
                candidate.symlink_to(external)
            else:
                shutil.copyfile(LIB / "xray.lock", stage / "xray.lock")
                install_xray(stage, archive)
            runtime.validate_profile(vless_sample(), binary=candidate)
            for path in policy.PROFILES.glob("*.json"):
                cfg = json.loads(policy.limited(path, 1 << 20))
                if runtime.needs_xray(cfg):
                    runtime.validate_profile(cfg, binary=candidate)
            # Never hold up outage recovery while downloading or testing the catalog.
            with runtime.lock("switch.lock"):
                if runtime.ACTIVE.is_file():
                    cfg = json.loads(policy.limited(runtime.ACTIVE, 1 << 20))
                    if runtime.needs_xray(cfg):
                        runtime.validate_profile(cfg, binary=candidate)
                if external is None:
                    os.replace(stage / "XRAY-LICENSE", LIB / "XRAY-LICENSE")
                os.replace(candidate, LIB / "xray")
    print("  ✓ VLESS ready ·", xray_status(), "Xray")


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
    import runtime

    if runtime.ACTIVE.is_file():
        cfg = json.loads(policy.limited(runtime.ACTIVE, 1 << 20))
        runtime.validate_profile(cfg, binary=stage / "xray")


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
        source = CURRENT / "xray"
        if archive is not None:
            install_xray(stage, archive)
        elif source.is_symlink():
            (stage / "xray").symlink_to(source.resolve(strict=True))
        elif source.is_file():
            install_xray(stage, reuse=True)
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
        # A check for updates can still receive a signed archive from before MPL.
        notices = [name for name in NOTICES if name in package.namelist()]
        # An older signed ZIP can still be returned by the release feed.
        files = [n for n in PROGRAM if n not in GUI_FILES or "gui.py" in package.namelist()]
        if "gui_office.py" in files and "gui_office.py" not in package.namelist():
            files[files.index("gui_office.py")] = "cities.png"  # Legacy skyline build.
        if "tray.py" in files and "tray.py" not in package.namelist():
            files.remove("tray.py")  # Earlier GUI packages predate the optional indicator.
        for name in (*files, *notices):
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
    if previous < (0, 4, 1) and PROXY_BACKUP.exists():
        raise ValueError(
            "Run watchdog proxy restore before rolling back to a version without desktop proxy setup."
        )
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
    if not (dest / "xray").is_file() and (CURRENT / "xray").is_file():
        import runtime

        if any(
            runtime.needs_xray(json.loads(policy.limited(path, 1 << 20)))
            for path in policy.PROFILES.glob("*.json")
        ):
            raise ValueError(
                "Previous release has no Xray for your VLESS profiles. Rollback cancelled."
            )
    verify(dest)
    (policy.STORE / "auto-off").touch(mode=0o600)
    if previous < (0, 4, 1):
        menu_remove()
    elif previous == (0, 4, 1) and MENU_STATE.exists() and not (dest / "gui.py").is_file():
        try:
            menu_install(rollback=True)
        except (ValueError, OSError):
            print("  Kept a modified application shortcut.")
    if not (dest / "tray.py").is_file() and tray_enabled():
        tray_autostart(False)
    link_release(CURRENT, dest.name)
    PREVIOUS.unlink()
    return f"Restored {dest.name} · automatic updates paused"


def owned(link, target):
    return link.is_symlink() and os.readlink(link) == str(target)


# Keep these resources embedded. Upgraders from 0.1–0.4.0 extract only PROGRAM.
DEFAULT_ICON = "Night Shift"


def _tile(title, x, y, color, drawing):
    # All four drawings share the same footprint and transparent outer margin.
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="{x - 13} {y - 13} 552 552">
<title>Watchdog · {title}</title>
<rect x="{x}" y="{y}" width="526" height="526" rx="103" fill="{color}"/>
{drawing}</svg>
"""


NIGHT_SHIFT = """<defs>
  <radialGradient id="glow" cx=".84" cy=".98" r=".68">
    <stop stop-color="#6df4ad"/><stop offset=".46" stop-color="#bdffb6"/>
    <stop offset=".84" stop-color="#ffe7bc" stop-opacity="0"/>
  </radialGradient>
  <clipPath id="tile"><rect x="75" y="38" width="526" height="526" rx="103"/></clipPath>
</defs>
<path fill="#ffa142" d="M119 411Q133 350 166 311Q149 317 130 336Q141 290 196 222
  Q205 135 235 85Q249 59 272 77Q303 103 332 144Q357 140 383 144
  Q405 93 439 64C466 42 478 76 486 115Q494 154 492 193Q540 243 543 292
  Q544 332 503 367L521 419H119Z"/>
<g fill="#ffe7bc">
  <path d="M240 190Q238 137 249 104Q254 88 267 99Q287 117 305 152Z
    M423 150Q431 119 447 92Q461 71 467 103Q474 140 473 178Z"/>
  <path d="M197 348C165 315 225 248 298 276Q344 302 399 268Q440 246 490 264
    C566 246 560 354 476 380Q393 404 290 391Z"/>
  <path fill="url(#glow)" d="M197 348C165 315 225 248 298 276Q344 302 399 268Q440 246 490 264
    C566 246 560 354 476 380Q393 404 290 391Z"/>
  <path d="M276 244Q288 274 342 273Q386 272 393 236ZM437 234Q445 258 473 260Q503 260 508 230Z"/>
  <path d="M332 197C334 177 395 189 387 209Q384 220 351 212Q331 208 332 197Z
    M439 200C442 182 482 181 480 199C478 211 437 217 439 200Z"/>
</g>
<path fill="#a24d32" d="M223 208Q235 179 305 152C274 165 241 202 223 208Z
  M385 144Q443 140 477 181Q433 155 385 144Z"/>
<g fill="#2c1725">
<!-- eyes -->  <path d="M274 247C268 247 268 238 274 238L391 232Q397 232 394 242
    C386 271 357 270 354 243ZM438 239C432 239 432 230 438 230L505 226Q512 225 508 236
    C503 261 479 263 476 237Z"/>
<!-- nose -->  <path d="M430 273C429 261 477 256 479 269Q479 283 460 295Q433 288 430 273Z"/>
<!-- mouth -->  <path d="M425 323Q451 300 469 307C476 311 474 320 468 317Q455 309 429 328Q422 331 425 323Z"/>
<!-- paws --></g>
<path fill="#c26636" d="M119 411C151 336 291 309 293 408H408C413 345 530 337 544 410Z"/>
<g clip-path="url(#tile)">
  <rect x="110" y="414" width="454" height="198" rx="25" fill="#2c1725" stroke="#603747" stroke-width="17"/>
</g>
<g fill="#ffe7bc" stroke="#2c1725" stroke-width="2.8" stroke-linejoin="round">
  <path d="M161 405C168 346 257 335 277 383Q289 414 258 425Q263 408 253 393
    Q263 435 226 429Q228 408 220 396Q226 428 216 429Q192 430 180 404Z" stroke="none"/>
  <path d="M419 406C425 354 518 352 531 405H518Q506 434 481 435Q471 435 477 404
    Q468 413 469 433Q436 443 444 398Q433 409 436 430Q418 426 419 406Z" stroke="none"/>
  <path fill="#2c1725" stroke="none" d="M219 396Q224 414 217 428H227ZM253 393L261 427L252 433Q259 411 253 393Z
    M444 398L435 431L446 436Q437 418 444 398ZM477 404L468 435H481Q472 424 477 404Z"/>
  <path fill="none" d="M180 403Q191 429 214 429Q227 430 220 396Q227 409 226 428
    Q265 440 253 393Q264 409 258 426Q275 420 279 407
    M419 407Q418 426 437 431Q433 410 444 398Q433 445 469 434Q468 414 477 404
    Q471 435 481 435Q506 434 518 405"/>
</g>
"""

ICONS = {
    DEFAULT_ICON: _tile(
        DEFAULT_ICON,
        75,
        38,
        "#2c1725",
        re.sub(r"<!-- (?:eyes|nose|mouth|paws) -->", "", NIGHT_SHIFT)
        + """<path fill="#69e8ad" d="M168 448L220 479V490L168 522V505L201 485L168 464ZM226 510H290V526H226Z"/>
""",
    ),
    "Fast Hop": _tile(
        "Fast Hop",
        650,
        39,
        "#ffa142",
        """<g fill="#ffe9c2">
  <path d="M688 255L745 254C761 254 754 276 737 276L674 277C660 277 669 255 688 255Z
    M696 311L778 308C795 308 786 330 766 331L684 334C666 334 677 311 696 311Z"/>
  <path d="M819 311C750 303 742 218 807 180C855 152 920 180 920 232
    Q918 274 870 275Q879 239 846 246Q811 265 851 301Z"/>
</g>
<path fill="#2c1725" d="M704 452C695 446 700 432 712 412C740 353 742 367 770 357
  Q786 352 800 329Q813 312 818 310Q832 310 844 301C796 291 814 226 856 227
  C886 227 890 261 871 274Q891 282 929 279Q953 252 969 241Q967 202 980 173
  C990 150 1005 169 1028 189Q1039 132 1075 200Q1114 212 1116 250L1147 251
  Q1162 252 1149 275Q1140 297 1107 312L1075 330C1124 341 1150 364 1146 379
  C1141 399 1114 375 1075 376Q1108 416 1089 423Q957 329 873 394L810 418
  C782 439 765 472 743 460L751 434Z"/>
<g fill="#ffe9c2">
  <path d="M993 234Q983 168 1003 184Q1019 198 1028 212Q1008 222 993 234Z"/>
  <path d="M993 310C995 271 1056 231 1087 260Q1097 269 1106 260Q1114 252 1131 254
    Q1127 263 1145 272Q1143 311 1076 330Q1066 336 1051 350Q1021 324 993 310Z"/>
  <path d="M1063 227C1068 214 1102 228 1096 240Q1093 246 1072 238Q1060 234 1063 227Z"/>
  <path d="M772 385C801 411 854 397 898 369C954 333 1006 349 1077 402
    C1106 426 1083 446 1055 432C984 397 930 370 892 392C862 411 843 422 807 420
    C765 413 764 446 735 466C714 480 693 466 709 442Q750 384 772 385Z"/>
</g>
<path fill="none" stroke="#2c1725" stroke-width="5" stroke-linecap="round" d="M1113 283Q1131 291 1146 279"/>
""",
    ),
    "One Eye Open": _tile(
        "One Eye Open",
        72,
        645,
        "#2c1725",
        """<path fill="#65e6ad" d="M514 683A48 48 0 1 0 552 753A42 42 0 0 1 514 683Z"/>
<path fill="#ffa142" d="M351 719C207 692 100 803 101 924C101 1069 226 1152 356 1146
  Q484 1135 502 957L315 965C371 981 505 962 506 890Q509 826 435 788
  Q421 700 398 708Q359 715 318 791Q305 795 298 800L303 809C262 769 252 750 225 801
  Q202 835 192 879Q180 851 219 788C246 745 266 758 297 789L310 784Q319 747 351 719Z"/>
<path fill="#a54e32" d="M120 998C131 905 250 889 338 978L316 977C241 911 148 926 120 998Z"/>
<g fill="#ffe7bc">
  <path d="M233 876Q232 840 249 805Q255 790 267 800Q288 818 298 838Q266 850 233 876Z
    M360 783Q392 720 403 736Q412 748 419 791Q392 782 360 783Z"/>
  <path d="M317 870C321 852 371 860 369 881Q367 897 333 886Q313 881 317 870Z
    M410 864C396 851 426 818 442 829C458 840 423 875 410 864Z"/>
  <path d="M336 978Q397 896 446 918Q475 936 493 928Q442 994 336 978Z"/>
  <path d="M316 976C390 1018 514 967 518 891C578 954 549 1111 394 1141
    C311 1160 239 1122 223 1037Q263 1068 302 1068Q269 1037 268 1000
    Q312 1034 374 1025Q330 1015 318 977Z"/>
</g>
<path fill="#2c1725" d="M316 976C408 995 502 954 506 890L518 891C514 967 390 1018 316 976Z
  M283 925C288 905 349 906 372 925Q380 934 369 937
  Q329 921 291 931Q283 933 283 925ZM404 952C406 942 446 928 450 939Q454 950 435 968
  Q400 963 404 952ZM424 887L477 858Q483 855 484 868Q487 910 450 917Q430 920 422 899Q419 890 424 887Z"/>
<path fill="#ffe7bc" d="M449 884L476 871Q482 916 447 917Q458 903 449 884Z"/>
""",
    ),
    "Unhinged": _tile(
        "Unhinged",
        650,
        645,
        "#65e6ad",
        """<path fill="#2c1725" d="M679 934H696V878H714V789H733V733H752V697H808V715H833V734H852V751H870V769H931
  V751H949V733H967V715H986V697H1005V679H1035V697H1055V746H1074V821H1093V853H1111
  V869L1158 865V911L1141 912V930H1124V947H1142V1014H1124V1049H1106V1073H1089
  V1091H1070V1121H1014V1139H869V1122H802V1102H763V1082H715V1066H696V1035H679Z"/>
<path fill="#ffa142" d="M697 934H714V892H733V790H752V734H770V716H807V733H832V751H852V766H869V790H949
  V760H967V733H985V716H1005V697H1035V746H1055V825H1074V853H1093V931L904 1078H762V1060H715V1033H697Z"/>
<g fill="#ffe7bc">
  <path d="M777 848V762L785 752H806L809 767H822V787H834V811H816V823H794V848Z
    M989 789V768H1004V746H1017V727H1035V802H1024V789Z"/>
  <ellipse cx="913" cy="855" rx="32" ry="17" transform="rotate(12 913 855)"/>
  <ellipse cx="1028" cy="845" rx="24" ry="15" transform="rotate(-24 1028 845)"/>
  <path d="M737 1015H753V997H774V985H796V975L864 967L982 946L1033 937L1122 936V1014H1106V1049H1089
    V1072H1070V1091H1052V1102H1007V1118H877V1102H818V1082H782V1065H761V1048H737Z"/>
</g>
<path fill="#2c1725" d="M731 945L749 942L747 914Q956 882 1158 865V911L1140 912V930L1123 931V947
  L1055 955L1053 942L1035 944L1033 927L1015 930L1013 908L983 911L986 946L966 949
  L967 966L949 968L949 979L856 992L854 971L837 974L835 954L818 956L816 932L765 940
  L768 962L733 967Z"/>
<g transform="rotate(-8 880 942)">
  <path fill="#fff0d4" d="M860 949H878V967H860ZM878 931H896V949H878ZM896 913H914V931H896ZM896 949H914V967H896Z
    M914 931H932V949H914ZM932 913H950V931H932ZM1057 934H1075V952H1057ZM1075 916H1093V934H1075Z
    M1093 934H1111V952H1093ZM1111 916H1129V934H1111Z"/>
</g>
<path fill="#2c1725" d="M1001 965Q1000 960 1006 960L1045 953Q1052 952 1053 958L1055 973Q1056 981 1038 986
  L1040 1002L1068 996L1070 1009L1057 1013L1061 1048L1048 1051L1050 1064L1013 1072L1010 1059L998 1061
  L993 1036L967 1041L964 1026L951 1028L949 1013L963 1010L965 1021Q978 1023 1027 1005L1025 988
  Q1004 988 1004 982Z"/>
<path fill="#ff8885" d="M1004 1026L1044 1015L1048 1051Q1030 1058 1010 1058Z"/>
""",
    ),
}

APP_ID = "io.github.spacekestrel.Watchdog"
TRAY_ENTRY = AUTOSTART.with_name("watchdog-tray.desktop")
MENU_STATE = policy.STORE / "menu.json"
PROXY_BACKUP = policy.STORE / "desktop-proxy.json"


def exec_path(path):
    # Escape both Desktop Entry string escapes and Exec field codes.
    arg = str(path).replace("%", "%%")
    for ch in ("\\", '"', "`", "$"):
        arg = arg.replace(ch, "\\" + ch)
    arg = arg.replace("\\", "\\\\")
    if any(ch in arg for ch in "\r\n"):
        raise ValueError("Unsupported launcher path")
    return f'"{arg}"'


def desktop_file():
    if policy.SNAPPED:
        return "[Desktop Entry]\nType=Application\nName=Watchdog\nExec=watchdog start\nTerminal=false\n"
    return f"[Desktop Entry]\nType=Application\nName=Watchdog\nExec={exec_path(BOOT)} start\nTerminal=false\n"


def desktop_process(*args):
    """Keep the dashboard and tray out of each other's desktop service lifetime."""
    command = ["/usr/bin/python3", "-IB", *args]
    session = os.environ.get("XDG_RUNTIME_DIR")
    if (
        session
        and (Path(session) / "systemd/private").is_socket()
        and os.access("/usr/bin/systemd-run", os.X_OK)
    ):
        return ["/usr/bin/systemd-run", "--user", "--scope", "--quiet", "--collect", *command]
    return command


def tray_file():
    return (
        "[Desktop Entry]\nType=Application\nName=Watchdog Tray\n"
        f"Exec=/usr/bin/python3 -IB {exec_path(CURRENT / 'tray.py')}\n"
        f"Icon={APP_ID}\nTerminal=false\nNoDisplay=true\n"
    )


def tray_enabled():
    try:
        return (
            not TRAY_ENTRY.is_symlink()
            and TRAY_ENTRY.is_file()
            and policy.limited(TRAY_ENTRY) == tray_file().encode()
        )
    except (OSError, ValueError):
        return False


def tray_autostart(enabled):
    """Keep the tray preference separate from proxy startup and monitoring."""
    if tray_enabled():
        if not enabled:
            TRAY_ENTRY.unlink()
    elif os.path.lexists(TRAY_ENTRY):
        raise ValueError("A different tray login entry exists. It was left alone.")
    elif enabled:
        TRAY_ENTRY.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with TRAY_ENTRY.open("x", encoding="utf-8") as file:
            file.write(tray_file())


def legacy_label(entry):
    """Reproduce the exact launcher written before the rename."""
    return entry.replace("\nName=Watchdog\n", "\nName=Watchdog Desktop\n", 1)


def owned_autostart(path):
    entry = desktop_file()
    return (
        not path.is_symlink()
        and path.is_file()
        and path.read_text() in (entry, legacy_label(entry))
    )


def icon_id(name):
    if name not in ICONS:
        raise ValueError("Unknown Watchdog icon")
    if name == DEFAULT_ICON:
        return APP_ID
    return APP_ID + "-" + name.lower().replace(" ", "-")


def menu_file(system=False, *, icon=DEFAULT_ICON, terminal=False):
    command = "/usr/bin/watchdog-desktop" if system else exec_path(BOOT) + " desktop"
    entry = (
        "[Desktop Entry]\nType=Application\nName=Watchdog\n"
        f"Comment={'Monitor proxies and switch connections' if terminal else 'Manage proxies and switch automatically when a server fails'}\n"
        f"Exec={command} open\nIcon={icon_id(icon)}\nTerminal={str(terminal).lower()}\n"
        "Categories=Network;\nKeywords=Proxy;SOCKS;Xray;VLESS;\n"
        "Actions=Start;Stop;Doctor;\n"
    )
    for name, label in (
        ("Start", "Start monitoring"),
        ("Stop", "Stop proxy and monitoring"),
        ("Doctor", "Run diagnostics"),
    ):
        entry += f"\n[Desktop Action {name}]\nName={label}\nExec={command} {name.lower()}\n"
    return entry


def menu_path(data):
    return data / f"applications/{APP_ID}.desktop"


def menu_data():
    data = Path(os.environ.get("XDG_DATA_HOME") or policy.HOME / ".local/share")
    if not data.is_absolute():
        raise ValueError("XDG_DATA_HOME must be absolute")
    return data


def menu_files(data, *, icon=DEFAULT_ICON, system=False):
    folder = data / "icons/hicolor/scalable/apps"
    return {
        **{folder / f"{icon_id(name)}.svg": svg for name, svg in ICONS.items()},
        menu_path(data): menu_file(system=system, icon=icon),
    }


def selected_icon():
    # The personal launcher is the preference. A single atomic replacement
    # updates both the Settings value and the desktop's icon lookup.
    try:
        if MENU_STATE.exists():
            entry = policy.limited(menu_path(menu_data()))
            for name in ICONS:
                old = menu_file(icon=name, terminal=True)
                if entry in (
                    menu_file(icon=name).encode(),
                    old.encode(),
                    legacy_label(old).encode(),
                ):
                    return name
    except (OSError, ValueError):
        pass
    return DEFAULT_ICON


def menu_record(data, files, *, legacy=False, terminal=False):
    # Record all supported launcher variants once, so changing Icon= never
    # invalidates the ownership check for later removal or rollback.
    hashes = {
        path.name: [hashlib.sha256(body.encode()).hexdigest()] for path, body in files.items()
    }
    old = [menu_file(icon=name, terminal=True) for name in ICONS]
    variants = [legacy_label(body) for body in old]
    if not legacy:
        variants.extend(old)
        if not terminal:
            variants.extend(menu_file(icon=name) for name in ICONS)
    hashes[menu_path(data).name] = [hashlib.sha256(body.encode()).hexdigest() for body in variants]
    return {"directory": str(data), "hashes": hashes}


def menu_install(icon=None, *, rollback=False):
    data = menu_data()
    entry = menu_path(data)
    files = menu_files(data, icon=DEFAULT_ICON if icon is None else icon)
    record = menu_record(data, files)
    if MENU_STATE.exists():
        installed = json.loads(policy.limited(MENU_STATE))
        if installed not in (
            record,
            menu_record(data, files, legacy=True),
            menu_record(data, files, terminal=True),
        ) or not all(
            not path.is_symlink()
            and path.is_file()
            and hashlib.sha256(policy.limited(path)).hexdigest() in installed["hashes"][path.name]
            for path in files
        ):
            raise ValueError(
                "Menu files changed. Check them before running watchdog desktop remove."
            )
        # Version 0.4.1 needs its exact terminal entry and ownership record.
        if rollback:
            policy.write(entry, legacy_label(menu_file(icon=selected_icon(), terminal=True)))
            policy.write(MENU_STATE, json.dumps(menu_record(data, files, legacy=True)))
            return
        # Record both labels first so an interrupted rename can be retried.
        if installed != record:
            policy.write(MENU_STATE, json.dumps(record))
        desired = menu_file(icon=selected_icon()) if icon is None else files[entry]
        if policy.limited(entry) != desired.encode():
            policy.write(entry, desired)
        return
    created = []
    try:
        for path, body in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as f:
                created.append(path)
                f.write(body)
        policy.write(MENU_STATE, json.dumps(record))
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        raise


def menu_remove():
    if not MENU_STATE.exists():
        return
    record = json.loads(policy.limited(MENU_STATE))
    data = Path(record["directory"])
    if not data.is_absolute():
        raise ValueError("Invalid menu path")
    hashes = record["hashes"]
    if isinstance(hashes, list) and len(hashes) == 2:
        # Single-icon preview builds recorded the SVG and launcher in order.
        hashes = {f"{APP_ID}.svg": [hashes[0]], menu_path(data).name: [hashes[1]]}
    if not isinstance(hashes, dict):
        raise ValueError("Invalid menu record")
    for path in menu_files(data):
        if not path.exists() and not path.is_symlink():
            continue
        if (
            path.is_symlink()
            or not path.is_file()
            or path.stat().st_size > 65536
            or hashlib.sha256(policy.limited(path)).hexdigest() not in hashes.get(path.name, ())
        ):
            print("  Kept a modified menu file ·", path.name)
            continue
        path.unlink()
    MENU_STATE.unlink()


def desktop(action):
    import runtime

    if action in ("install", "remove"):
        with runtime.lock("command.lock", True):
            if action == "install":
                menu_install()
                print("Watchdog is in your application menu.")
            else:
                menu_remove()
                print("Removed Watchdog’s personal shortcuts.")
        return
    graphical = os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    if graphical and action == "open":
        try:
            from gui import Gdk
        except (ImportError, ValueError):
            pass
        else:
            if Gdk.Display.get_default():
                os.execv(sys.executable, [sys.executable, "-IB", str(CURRENT / "watchdog"), "gui"])
    if graphical and not sys.stdin.isatty():
        # Keep terminal-only setups and the existing desktop actions usable.
        for terminal, flag in (
            ("x-terminal-emulator", "-e"),
            ("gnome-terminal", "--"),
            ("konsole", "-e"),
            ("xfce4-terminal", "-x"),
            ("xterm", "-e"),
        ):
            path = shutil.which(terminal)
            if path:
                return subprocess.call([path, flag, str(BOOT), "desktop", action])
        raise ValueError("Install GTK 4 or launch watchdog from a terminal.")
    rc = subprocess.call([BOOT] if action == "open" else [BOOT, action])
    if (rc or action != "open") and sys.stdin.isatty():
        input("\n  Press Enter to close. ")
    return rc


def autostart(enabled):
    file = AUTOSTART
    if file.is_symlink() or (file.exists() and not owned_autostart(file)):
        raise ValueError("A different login entry exists. It was left alone.")
    if enabled:
        policy.write(file, desktop_file())
    else:
        file.unlink(missing_ok=True)


def initialize_data(store):
    import runtime

    library = store / "library"
    (library / "profiles").mkdir(mode=0o700, parents=True)
    policy.write(library / "providers.json", "{}")
    policy.write(library / "pinned", "")
    for offset in range(0, 20000, 100):
        ports = [10808 + offset, 10809 + offset, 11111 + offset]
        if runtime.ports_free(ports):
            break
    else:
        raise ValueError("No free proxy ports found")
    policy.write(store / "ports.json", json.dumps(ports))
    policy.write(store / "settings.toml", policy.as_toml(policy.DEFAULTS))
    return ports


def prepare_snap():
    """Initialize a user's private data once, including concurrent first launches."""
    if not policy.SNAPPED or os.geteuid() == 0:
        raise ValueError("Run the Watchdog snap as your regular user.")
    root = policy.ROOT
    if not root.exists():
        with (root.parent / "setup.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not root.exists():
                with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
                    stage = Path(tmp) / "new"
                    stage.mkdir(mode=0o700)
                    initialize_data(stage / "state")
                    policy.write(stage / MARKER.name, json.dumps(INSTALL_ID))
                    stage.rename(root)
    require_install()


def install(archive=None):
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
        ports = initialize_data(policy.STORE)
        stage = VERSIONS / "stage"
        stage.mkdir(mode=0o700)
        for name in PROGRAM:
            shutil.copyfile(program_file(name), stage / name)
        for name in NOTICES:
            if (PROJECT / name).is_file():
                shutil.copyfile(PROJECT / name, stage / name)
        for name in ("watchdog", "launch"):
            (stage / name).chmod(0o700)
        activate(stage, archive)
        policy.write(MARKER, json.dumps(INSTALL_ID))
        BOOT.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        BOOT.symlink_to(CURRENT / "launch")
    except BaseException:
        if owned(BOOT, CURRENT / "launch"):
            BOOT.unlink()
        shutil.rmtree(policy.ROOT)
        raise
    print("  ✓ Built-in proxy   · HTTP, HTTPS and SOCKS5")
    if archive is not None:
        print("  ✓ Xray verified    ·", platform.machine())
    print(f"  ✓ Local ports      · SOCKS5 {ports[0]}  HTTP {ports[1]}")
    try:
        menu_install()
        print("  ✓ Application menu · Watchdog")
    except (OSError, ValueError) as exc:
        print("  ! Menu skipped ·", exc)
        print("    Retry with watchdog desktop install.")
    print(f"  ✓ Watchdog {VERSION} installed · {BOOT}")
    if str(BOOT.parent) not in os.environ.get("PATH", "").split(":"):
        print("To use the short command, add ~/.local/bin to your PATH or use the full path above.")


def require_install():
    root = policy.ROOT
    if (
        root.is_symlink()
        or root.stat().st_uid != os.getuid()
        or stat.S_IMODE(root.stat().st_mode) != 0o700
        or json.loads(policy.limited(MARKER)) != INSTALL_ID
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
        if PROXY_BACKUP.exists():
            import onboard

            onboard.desktop_proxy("restore")
        if tray_enabled():
            tray_autostart(False)
        menu_remove()
        runtime.stop()
        with runtime.lock("download.lock", True):
            if owned_autostart(AUTOSTART):
                AUTOSTART.unlink()
            if (policy.STORE / "ai.json").exists():
                import onboard

                onboard.disable_ai()
            if owned(BOOT, CURRENT / "launch"):
                BOOT.unlink()
            shutil.rmtree(policy.ROOT)
    print("Watchdog removed, including subscriptions, private components and history.")
    print("Remove any proxy settings you added to your own applications.")
