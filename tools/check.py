# SPDX-License-Identifier: MPL-2.0
"""Run all desktop checks with a temporary home and a local, pinned Xray ZIP."""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "archive", type=Path, help="Official Xray ZIP matching the local CPU and xray.lock"
    )
    parser.add_argument(
        "--gnome", action="store_true", help="Include the private GSettings backend exercise"
    )
    args = parser.parse_args()
    archive = args.archive.resolve(strict=True)
    with tempfile.TemporaryDirectory() as home:
        env = {
            "HOME": home,
            "XDG_CONFIG_HOME": str(Path(home) / ".config"),
            "LANG": "C.UTF-8",
            "PATH": str(Path(sys.executable).parent) + ":/usr/bin:/bin",
        }
        for step in (
            ["-m", "unittest", "discover"],
            ["tests/integration/terminal.py"],
            ["tests/integration/profiles.py", archive],
            ["tests/integration/release.py", archive],
            ["tests/integration/local.py", archive],
            ["tests/integration/local.py", archive, "--proxies"],
            ["tests/integration/local.py", archive, "--dashboard"],
            ["tests/integration/manual.py", archive],
            ["tests/integration/assistant.py", archive],
            ["tests/integration/desktop.py", archive],
            ["tests/integration/gnome.py"],
        ):
            if (
                step[0] in ("tests/integration/gnome.py", "tests/integration/desktop.py")
                and not args.gnome
            ):
                continue
            print("Running", step[0], flush=True)
            subprocess.run(
                [sys.executable, "-B", *step], env=env, cwd=ROOT, check=True, timeout=240
            )
    print("All requested desktop checks passed.")


if __name__ == "__main__":
    main()
