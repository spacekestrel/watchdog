# SPDX-License-Identifier: MPL-2.0
"""Build the reproducible Linux installer and sign it with an offline Ed25519 key."""

import argparse
import hashlib
import os
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE / "src"))
import distribution as dist

# The offline guides stay in the archive alongside the installer.
EXTRAS = (
    *dist.NOTICES,
    "install.sh",
    "README.md",
    "docs/manual-setup.md",
    "docs/overview.png",
    "docs/night-shift.svg",
    "docs/window.png",
    "docs/failover.gif",
    "docs/hop.gif",
    "docs/import.gif",
    "docs/night-shift.gif",
    "docs/servers.png",
    "docs/hop.png",
    "docs/icons.png",
    "docs/smol-import.png",
    "docs/smol-companion.png",
    "docs/smol-groups.png",
    "docs/smol-home.png",
    "docs/smol-active-group.png",
    "smol/README.md",
    "smol/PRIVACY.md",
    "smol/TESTING.md",
    "docs/guide.md",
    "docs/assistants.md",
    "skills/watchdog/SKILL.md",
)
CONTENTS = (*dist.PROGRAM, *EXTRAS)


def archive(destination):
    dist.version_number(dist.VERSION)
    with zipfile.ZipFile(destination, "w") as package:
        for name in sorted(CONTENTS):
            src = dist.program_file(name) if name in dist.PROGRAM else SOURCE / name
            if src.is_symlink() or not src.is_file() or src.stat().st_size > 2 << 20:
                raise ValueError(f"Bad release input {name}")
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            mode = 0o755 if name in ("install.sh", "watchdog", "launch") else 0o644
            info.external_attr = (stat.S_IFREG | mode) << 16
            # Keep bytes reproducible across different zlib builds on release runners.
            data = src.read_bytes()
            if name == "distribution.py":
                # Through 0.4.1, the signed updater extracts a fixed set of files.
                # Preserve the new files across that upgrade without a second fetch.
                extras = {
                    n: (dist.program_file(n) if n in dist.GUI_FILES else SOURCE / n).read_bytes()
                    for n in (*dist.GUI_FILES, *dist.NOTICES)
                }
                marker = b"LEGACY_EXTRAS = {}"
                if data.count(marker) != 1:
                    raise ValueError("Missing compatibility payload marker")
                data = data.replace(marker, b"LEGACY_EXTRAS = " + repr(extras).encode("ascii"))
                if len(data) > 2 << 20:
                    raise ValueError("Legacy upgrade payload exceeds the member size limit")
            package.writestr(info, data, compress_type=zipfile.ZIP_STORED)


def release(key, out, supplied_signature=None):
    if key is not None:
        key = key.resolve(strict=True)
        if key.is_relative_to(SOURCE) or not key.is_file() or key.stat().st_mode & 0o077:
            raise ValueError("Keep the signing key outside the source tree with mode 0600")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        bundle = Path(tmp) / dist.ASSET
        signature = bundle.with_suffix(".zip.sig")
        sums = bundle.with_name("SHA256SUMS")
        public_key = bundle.with_name("release.pub")
        public_key.write_bytes((SOURCE / "release.pub").read_bytes())
        archive(bundle)
        if supplied_signature is not None:
            signature.write_bytes(supplied_signature.read_bytes())
        else:
            subprocess.run(
                [
                    "openssl",
                    "pkeyutl",
                    "-sign",
                    "-rawin",
                    "-inkey",
                    key,
                    "-in",
                    bundle,
                    "-out",
                    signature,
                ],
                check=True,
            )
        subprocess.run(
            [
                "openssl",
                "pkeyutl",
                "-verify",
                "-rawin",
                "-pubin",
                "-inkey",
                SOURCE / "release.pub",
                "-in",
                bundle,
                "-sigfile",
                signature,
            ],
            check=True,
        )
        sums.write_text(
            "".join(
                f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n"
                for f in (bundle, signature, public_key)
            )
        )
        for f in (bundle, signature, public_key, sums):
            os.replace(f, out / f.name)
        print(f"Watchdog {dist.VERSION} · {out.resolve()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--key", type=Path, help="Path to the offline release signing key")
    mode.add_argument(
        "--signature", type=Path, help="Verify against an existing detached signature"
    )
    parser.add_argument("--out", type=Path, default=SOURCE / "dist")
    args = parser.parse_args()
    release(args.key, args.out, args.signature)
