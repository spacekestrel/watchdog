# SPDX-License-Identifier: MPL-2.0
"""Build a strict core24 Snap and optional Xray component without root or a login."""

import argparse
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import distribution as dist


def build(base, out, archive=None):
    arch = {"x86_64": "amd64", "aarch64": "arm64"}.get(platform.machine())
    if not arch:
        raise ValueError("Build natively on amd64 or arm64.")
    version = dist.VERSION
    dist.version_number(version)
    tree = base / "watchdog"
    app = tree / "app" / version
    gui = tree / "meta/gui"
    gui.mkdir(parents=True)
    app.mkdir(parents=True)
    spec = (ROOT / "snap/snap.yaml.in").read_text()
    (tree / "meta/snap.yaml").write_text(spec.replace("@VERSION@", version).replace("@ARCH@", arch))
    shutil.copyfile(ROOT / "snap/watchdog.desktop", gui / "watchdog.desktop")
    (gui / "icon.svg").write_text(dist.ICONS[dist.DEFAULT_ICON])
    for name in dist.PROGRAM:
        if name != "launch" and name not in dist.GUI_FILES:
            src = ROOT / "snap/art.txt" if name == "art.txt" else dist.program_file(name)
            shutil.copyfile(src, app / name)
    for name in dist.NOTICES:
        shutil.copyfile(ROOT / name, tree / name)
    launcher = tree / "bin/watchdog"
    launcher.parent.mkdir()
    launcher.write_text(
        "#!/bin/sh\nset -eu\numask 077\n"
        f'exec /usr/bin/python3 -IB "$SNAP/app/{version}/watchdog" "$@"\n'
    )
    launcher.chmod(0o755)
    targets = [tree]
    if archive:
        component = base / "xray"
        (component / "meta").mkdir(parents=True)
        url, digest = dist.xray_release(app)
        shutil.copyfile(app / "xray.lock", component / "xray.lock")
        dist.install_xray(component, archive)
        (component / "xray").chmod(0o755)
        tag = (app / "xray.lock").read_text().splitlines()[0]
        (component / "meta/component.yaml").write_text(
            f"component: watchdog+xray\ntype: standard\nversion: '{tag}'\n"
        )
        (component / "SOURCE").write_text(
            f"Xray-core {tag}\nhttps://github.com/XTLS/Xray-core/tree/{tag}\n{url}\nArchive SHA-256 {digest}\n"
        )
        targets.append(component)
    out.mkdir(parents=True, exist_ok=True)
    for folder in targets:
        subprocess.run(["snap", "pack", "--compression=xz", folder, out], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument("--xray", type=Path, help="Local official Xray ZIP matching src/xray.lock")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        build(Path(work), args.out, args.xray)
