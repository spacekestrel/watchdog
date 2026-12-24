# SPDX-License-Identifier: MPL-2.0
"""Verify every installer locally with fake downloads, a real pinned Xray and no sudo."""

import hashlib
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SOURCE / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from manual import dialog

import distribution as dist


def test(work, assets, archive):
    home = work / "user home"
    home.mkdir()
    xdg = home / "menu resources"
    boot = home / ".local/bin/watchdog"
    root = home / ".local/share/watchdog-desktop"
    tools = work / "tools"
    tools.mkdir()
    env = dict(
        HOME=str(home),
        LANG="C.UTF-8",
        PATH=f"{tools}:{Path(sys.executable).parent}:/usr/bin:/bin",
        XDG_DATA_HOME=str(xdg),
        ASSETS=str(assets),
        VERSION=dist.VERSION,
        TMPDIR=str(work),
    )

    def call(*args, code=0):
        p = subprocess.run(
            args,
            env=env,
            cwd=home,
            capture_output=True,
            text=True,
            timeout=60,
            stdin=subprocess.DEVNULL,
        )
        result = p.stdout + p.stderr
        assert p.returncode == code and "Traceback" not in result, (p.returncode, result[-1000:])
        return result

    # Only the HTTPS transport is stubbed. All verification runs unchanged.
    curl = tools / "curl"
    curl.write_text("""#!/bin/sh
set -eu
while [ "$1" != -o ]; do shift; done
case "$3" in
  https://github.com/spacekestrel/watchdog/releases/latest/download/*) ;;
  "https://github.com/spacekestrel/watchdog/releases/download/v$VERSION/install.sh") ;;
  *) exit 20 ;;
esac
cp "$ASSETS/${3##*/}" "$2"
if [ "${CORRUPT:-}" = "${3##*/}" ]; then printf bad >> "$2"; fi
""")
    curl.chmod(0o700)
    installer = assets / "install.sh"
    for sig in assets.glob("*.sig"):
        call(
            "openssl",
            "pkeyutl",
            "-verify",
            "-rawin",
            "-pubin",
            "-inkey",
            SOURCE / "release.pub",
            "-in",
            sig.with_suffix(""),
            "-sigfile",
            sig,
        )
    assert installer.read_bytes() == (SOURCE / "install.sh").read_bytes()
    assert hashlib.sha256(installer.read_bytes()).hexdigest() in (SOURCE / "README.md").read_text()
    assert "Dependencies" in call("sh", installer, "--check")
    assert not root.exists()
    fake = tools / "python3"
    fake.write_text("#!/bin/sh\nexit 1\n")
    fake.chmod(0o700)
    assert "3.11" in call("sh", installer, "--check", code=1)
    fake.unlink()
    quick = ["--download"]
    for fail in (dist.ASSET, dist.ASSET + ".sig"):
        env["CORRUPT"] = fail
        assert "signature verification failed" in call("sh", installer, *quick, code=1)
        assert not root.exists() and not boot.exists()
    # The standard installer no longer needs Xray.
    readme = (SOURCE / "README.md").read_text()
    block = readme.split("### Quick install for Linux")[1].split("```sh\n")[1].split("```")[0]
    assert block.count('sh "$f" --download') == 1
    env["CORRUPT"] = "install.sh"
    assert "FAILED" in call("/bin/sh", "-c", block, code=1)
    assert not root.exists()
    del env["CORRUPT"]
    dialog(
        "/bin/sh",
        env,
        ["-c", block],
        [("Set up your first connection", ""), ("Choose 1–6", "q")],
    )
    assert dist.VERSION in call(boot, "--version")
    assert not (root / "current/xray").exists()
    assert "unavailable" in call(boot, "xray")
    assert "checksum mismatch" in call(boot, "xray", "install", "--zip", installer, code=1)
    assert not (root / "current/xray").exists()
    assert "private" in call(boot, "xray", "install", "--zip", archive)
    assert "private" in call(boot, "xray", "status")
    notices = {name: (SOURCE / name).read_bytes() for name in ("LICENSE", "NOTICE.md")}
    for name, body in notices.items():
        assert (root / "current" / name).read_bytes() == body
    assert "Existing launcher" in call("sh", installer, *quick, code=1)
    assert not (root / "state/active.json").exists()
    assert not (root / "state/ai.json").exists()
    personal = dist.menu_files(xdg)
    assert all(path.is_file() for path in personal)
    call(boot, "uninstall", "--yes")
    assert not any(path.exists() for path in personal)
    print(
        "Dependency detection, signed bootstrap, rejected tampering, interactive setup and collision checks passed.",
        flush=True,
    )
    for arch, label in (("amd64", "64"), ("arm64", "arm64-v8a")):
        path = assets / f"watchdog-offline-{arch}.zip"
        with zipfile.ZipFile(path) as z:
            for name, body in notices.items():
                assert z.read(name) == body
            assert "XRAY-LICENSE" in z.namelist()
            assert (
                hashlib.sha256(z.read("xray-offline.zip")).hexdigest()
                == dict(
                    line.split() for line in (SOURCE / "src/xray.lock").read_text().splitlines()[1:]
                )[label]
            )
            if dist.MACHINES.get(platform.machine()) == label:
                z.extractall(work / "offline")
    call("sh", work / "offline/install.sh", "--no-setup")
    assert dist.VERSION in call(boot, "--version")
    call(boot, "uninstall", "--yes")
    (work / "offline/xray-offline.zip").write_bytes(b"bad")
    assert "checksum mismatch" in call("sh", work / "offline/install.sh", "--no-setup", code=1)
    assert not root.exists()
    print(
        "Both offline pins verified. Native install, cleanup and invalid Xray rejection passed.",
        flush=True,
    )
    deb = assets / "watchdog-desktop_all.deb"
    tree = work / "unpacked"
    assert call("dpkg-deb", "-f", deb, "Version").strip() == dist.VERSION
    call("dpkg-deb", "-R", deb, tree)
    copyright_text = (tree / "usr/share/doc/watchdog-desktop/copyright").read_bytes()
    for name, body in notices.items():
        assert body in copyright_text
        assert (tree / "usr/share/watchdog-desktop" / name).read_bytes() == body
    assert {p.name for p in (tree / "DEBIAN").iterdir()} == {"control"}
    entry = tree / f"usr/share/applications/{dist.APP_ID}.desktop"
    system = dist.menu_files(tree / "usr/share", system=True)
    assert all(path.read_text() == body for path, body in system.items())
    if shutil.which("desktop-file-validate"):
        call("desktop-file-validate", entry)
    wrapper = tree / "usr/bin/watchdog-desktop"
    assert "Open Watchdog Desktop first" in call(wrapper, "start", code=1)
    assert not root.exists()
    dialog(wrapper, env, [], [("Choose 1–6", "q")])
    assert dist.VERSION in call(boot, "version")
    assert "Proxy service" in call(wrapper, "doctor", code=1)
    assert not (root / "current/xray").exists()
    call(boot, "uninstall", "--yes")
    assert not root.exists() and wrapper.is_file()
    print("Debian package metadata, launcher, first run and user-only removal passed.", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        test(Path(work), Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
