#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Build both MV3 extensions from the same sources and Watchdog's actual artwork."""

import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path[:0] = [str(BASE / "native"), str(BASE.parent / "src")]
import install

VERSION = "0.2.0"


def art(out):
    import cairo

    import gui_office as office
    from distribution import ICONS

    if not office._rsvg():
        raise SystemExit("Install librsvg, PyGObject, python3-gi-cairo and Pycairo.")
    rsvg = office._rsvg()
    icon = rsvg.Handle.new_from_data(ICONS["Night Shift"].encode())
    for size in (16, 32, 48, 128):
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
        view = rsvg.Rectangle()
        view.width = view.height = size
        icon.render_document(cairo.Context(surface), view)
        surface.write_to_png(str(out / f"dog{size}.png"))
    # Share the exact native pixel grid, including the animated paws and glasses.
    for pose, frames, levels in [
        ("stopped", 1, (0, 0)),
        ("checking", 40, (0, 0)),
        ("lost", 50, (0, 0)),
        ("success", 50, (2, 2)),
        ("idle", 125, (0, 0)),
        ("work", 125, (3, 3)),
        ("busy", 125, (6, 5)),
    ]:
        sheet = cairo.ImageSurface(
            cairo.FORMAT_ARGB32, 112 * min(frames, 10), 31 * ((frames + 9) // 10)
        )
        cr = cairo.Context(sheet)
        for i in range(frames):
            cr.save()
            cr.translate(112 * (i % 10), 31 * (i // 10))
            cr.rectangle(0, 0, 112, 31)
            cr.clip()
            office.render(
                cr,
                112,
                31,
                online=pose not in ("stopped", "lost", "checking"),
                lost=pose == "lost",
                levels=levels,
                frame=i,
                change=i if pose == "success" else 500,
                mode="Cheems",
                state=pose,
                age=i,
            )
            cr.restore()
        sheet.write_to_png(str(out / f"{pose}.png"))


def manifest(browser):
    icons = {str(n): f"dog{n}.png" for n in (16, 32, 48, 128)}
    m = dict(
        manifest_version=3,
        name="Watchdog Smol – Proxy Manager",
        short_name="Watchdog Smol",
        version=VERSION,
        description="Route this browser through your own proxies. Control Watchdog or use a local list, with per-site routing and backup servers.",
        permissions=[
            "proxy",
            "storage",
            "activeTab",
            "contextMenus",
            "nativeMessaging",
            "alarms",
            "webRequest",
            "webRequestAuthProvider",
        ],
        optional_permissions=["privacy"],
        optional_host_permissions=["<all_urls>"],
        icons=icons,
        action=dict(default_title="Watchdog Smol", default_icon=icons, default_popup="popup.html"),
    )
    if browser == "firefox":
        m.update(
            background=dict(scripts=["core.js", "import-list.js", "background.js"]),
            browser_specific_settings=dict(
                gecko=dict(
                    id=install.GECKO,
                    strict_min_version="142.0",
                    data_collection_permissions={
                        "required": ["browsingActivity"],
                        "optional": ["authenticationInfo"],
                    },
                )
            ),
        )
    else:
        m.update(
            key=install.KEY,
            minimum_chrome_version="120",
            background=dict(service_worker="worker.js"),
        )
    return m


def pack(root, path, files):
    with zipfile.ZipFile(path, "w") as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.external_attr = 0o100644 << 16
            archive.writestr(info, (root / name).read_bytes(), compress_type=zipfile.ZIP_DEFLATED)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=BASE.parent / "dist/smol")
    out = parser.parse_args().out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    import tempfile

    with tempfile.TemporaryDirectory() as temp:
        images = Path(temp)
        art(images)
        for kind in ("chrome", "firefox"):
            dest = out / kind
            dest.mkdir(exist_ok=True)
            files = [
                "popup.html",
                "popup.css",
                "popup.js",
                "import-ui.js",
                "import-list.js",
                "artwork.js",
                "hints.js",
                "selection.js",
                "preferences.js",
                "library.js",
                "desktop-groups.js",
                "routes.js",
                "core.js",
                "background.js",
            ]
            if kind == "chrome":
                files.append("worker.js")
            for name in files:
                shutil.copyfile(BASE / "web" / name, dest / name)
            for path in images.iterdir():
                shutil.copyfile(path, dest / path.name)
                files.append(path.name)
            for name in ["LICENSE", "NOTICE.md"]:
                shutil.copyfile(BASE.parent / name, dest / name)
                files.append(name)
            (dest / "manifest.json").write_text(json.dumps(manifest(kind), indent=2) + "\n")
            files.append("manifest.json")
            pack(dest, out / f"watchdog-smol-{kind}.zip", files)
            if kind == "chrome":
                chrome = ["chrome/" + name for name in files]
    for name in ("LICENSE", "NOTICE.md"):
        shutil.copyfile(BASE.parent / name, out / name)
    for name in ("README.md", "PRIVACY.md"):
        shutil.copyfile(BASE / name, out / name)
    (out / "native").mkdir(exist_ok=True)
    bridge = ["native/install.py", "native/bridge.py", "native/check.py", "native/chrome.pub"]
    for name in bridge:
        shutil.copyfile(BASE / name, out / name)
    shared = bridge + ["LICENSE", "NOTICE.md", "README.md", "PRIVACY.md"]
    pack(out, out / "watchdog-smol-linux-bridge.zip", shared)
    bundle = f"Watchdog-Smol-{VERSION}.zip"
    pack(out, out / bundle, shared + chrome + ["watchdog-smol-firefox.zip"])
    archives = [
        bundle,
        "watchdog-smol-chrome.zip",
        "watchdog-smol-firefox.zip",
        "watchdog-smol-linux-bridge.zip",
    ]
    (out / "SHA256SUMS").write_text(
        "".join(
            hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name + "\n"
            for p in (out / name for name in archives)
        )
    )
    print("Built Watchdog Smol", VERSION, "for Chrome and Firefox")


if __name__ == "__main__":
    main()
