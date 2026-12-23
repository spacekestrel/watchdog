"""Exercise a signed release cycle with disposable keys and an offline test feed."""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))
import distribution as dist

# Substitute only the HTTP transport. All verification, unpacking, activation
# and rollback code comes from the actual installed copy.
UPDATER = """
from pathlib import Path
import sys
sys.path.insert(0,str(Path.home()/".local/share/watchdog-desktop/current"))
import distribution as d, manage
def read(url,limit):
    assert url.startswith(d.FEED+"/")
    data=(Path(sys.argv[1])/url.rsplit("/",1)[1]).read_bytes()
    assert len(data)<=limit
    return data
d.download=read
sys.exit(manage.main(["update",*sys.argv[2:]]))
"""


def run(work, archive):
    home = work / "user with spaces"
    home.mkdir()
    env = {
        "HOME": str(home),
        "PATH": str(Path(sys.executable).parent) + ":/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "XDG_CONFIG_HOME": str(home / ".config"),
    }
    source = work / "source"
    source.mkdir()
    (source / "tools").mkdir()
    for name in (*dist.PROGRAM, "install.sh", "README.md", "tools/release.py"):
        shutil.copy(SOURCE / name, source / name)
    key = work / "temporary.pem"
    feed = work / "releases"
    boot = home / ".local/bin/watchdog"
    root = home / ".local/share/watchdog-desktop"
    cfg = root / "state/settings.toml"

    def call(*args, rc=0):
        proc = subprocess.run(
            args,
            cwd=home,
            capture_output=True,
            env=env,
            timeout=60,
            text=True,
            stdin=subprocess.DEVNULL,
        )
        text = proc.stdout + proc.stderr
        assert proc.returncode == rc and "Traceback" not in text, (proc.returncode, text[-500:])
        return text

    def update(*args, rc=0):
        return call(sys.executable, "-IB", "-c", UPDATER, feed, *args, rc=rc)

    def build(version):
        (source / "VERSION").write_text(version + "\n")
        call(sys.executable, "-IB", source / "tools/release.py", "--key", key, "--out", feed)
        return (feed / dist.ASSET).read_bytes()

    call("openssl", "genpkey", "-algorithm", "ED25519", "-out", key)
    call("openssl", "pkey", "-in", key, "-pubout", "-out", source / "release.pub")
    (source / "secret.pem").write_text("deliberately excluded")
    previous = "1.0.0"
    newer = "1.1.0"
    release = build(previous)
    assert release == build(previous)
    unpacked = work / "unpacked"
    with zipfile.ZipFile(feed / dist.ASSET) as package:
        assert set(package.namelist()) == set(dist.PROGRAM) | {"README.md", "install.sh"}
        package.extractall(unpacked)
    installer = ["sh", unpacked / "install.sh", "--no-setup", "--xray-zip"]
    boot.parent.mkdir(parents=True)
    boot.write_text("other application")
    assert "already exists" in call(*installer, archive, rc=1)
    assert boot.read_text() == "other application" and not root.exists()
    boot.unlink()
    assert "checksum mismatch" in call(*installer, source / "VERSION", rc=1)
    assert not root.exists() and not boot.is_symlink()
    call(*installer, archive)
    assert previous in call(boot, "--version")
    assert root.stat().st_mode & 0o777 == 0o700
    cfg.write_text(cfg.read_text() + "\n# preserved\n")
    original = cfg.read_bytes()
    binary = hashlib.sha256((root / "current/xray").read_bytes()).digest()
    print("Reproducible archive, collision protection and Xray checksum checks passed", flush=True)
    valid = build(newer)
    (feed / dist.ASSET).write_bytes(valid + b"tamper")
    assert "signature" in update("--scheduled", rc=1)
    assert previous in call(boot, "version")
    (feed / dist.ASSET).write_bytes(valid)
    sig = feed / (dist.ASSET + ".sig")
    signature = sig.read_bytes()
    sig.write_bytes(bytes(len(signature)))
    assert "signature" in update(rc=1)
    sig.write_bytes(signature)
    assert newer in update("--check")
    assert previous in call(boot, "version")
    call(boot, "update", "--auto", "off")
    assert not update("--scheduled")
    assert previous in call(boot, "version")
    call(boot, "update", "--auto", "on")
    (source / "watchdog").write_text("raise SystemExit(1)")
    build(newer)
    assert "validation failed" in update(rc=1)
    assert previous in call(boot, "version")
    shutil.copy(SOURCE / "watchdog", source / "watchdog")
    build(newer)
    assert newer in update("--scheduled")
    assert newer in call(boot, "version")
    assert original == cfg.read_bytes()
    assert binary == hashlib.sha256((root / "current/xray").read_bytes()).digest()
    assert json.loads((root / "state/update-status.json").read_text())["result"] == "checked"
    build(previous)
    assert "Already up to date" in update()
    assert newer in call(boot, "version")
    assert previous in call(boot, "update", "--rollback")
    build(newer)
    assert not update("--scheduled")
    assert previous in call(boot, "version") and original == cfg.read_bytes()
    print(
        "Bad signatures, broken signed versions, scheduled update, downgrade refusal and rollback passed",
        flush=True,
    )
    unexpected = root / "personal.txt"
    unexpected.write_text("preserve")
    assert "Unrecognized files" in call(boot, "uninstall", "--yes", rc=1)
    assert unexpected.read_text() == "preserve"
    unexpected.unlink()
    entry = home / ".config/autostart/watchdog-desktop.desktop"
    entry.parent.mkdir(parents=True)
    entry.write_text("other launcher")
    assert "left alone" in call(boot, "autostart", "on", rc=1)
    call(boot, "uninstall", "--yes")
    assert not root.exists() and not boot.is_symlink() and entry.read_text() == "other launcher"
    print("Uninstall preserved an unrelated desktop entry")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), Path(sys.argv[1]).resolve())
