# SPDX-License-Identifier: MPL-2.0
"""Validate generated upstream profiles using their respective engines."""

import base64
import hashlib
import sys
import tempfile
import zipfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / "src"
sys.path.insert(0, str(SOURCE))
import distribution as dist
import onboard
import policy2 as policy


def check(archive):
    _, checksum = dist.xray_release(SOURCE)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != checksum:
        raise ValueError("Wrong Xray archive")
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(archive) as package:
        binary = Path(tmp) / "xray"
        binary.write_bytes(package.read("xray"))
        binary.chmod(0o700)
        policy.XRAY = str(binary)
        catalog = onboard.catalog()
        # The public key and UUID only need to be syntactically valid.
        base = "vless://c81e728d-9d4c-4f63-af06-7f89cc14862c@example.invalid:443?"
        key = base64.urlsafe_b64encode(bytes(range(32))).decode().rstrip("=")
        reality = f"security=reality&sni=example.invalid&fp=chrome&pbk={key}&sid=abcdef12"
        for query in (
            "type=tcp&security=tls&sni=example.invalid",
            "type=ws&security=tls&path=%2Ftest&host=example.invalid",
            "type=xhttp&security=tls&mode=auto&path=%2Ftest",
            "type=grpc&serviceName=tunnel&" + reality,
            "type=raw&flow=xtls-rprx-vision&" + reality,
        ):
            transport = query.split("&")[0]
            print("Validating", transport, flush=True)
            cfg = catalog["build"](base + query)[1]
            catalog["validate_profiles"]({transport: cfg})
        samples = "\n".join(
            f"{scheme}://{auth}example.invalid:8443"
            for scheme in ("http", "https", "socks5")
            for auth in ("", "user:pass%3Aword@")
        )
        proxies = dict(catalog["local_profiles"](samples))
        assert len(proxies) == 6
        catalog["validate_profiles"](proxies)
        print(
            "Xray accepted five VLESS profiles. Built-in validation accepted six regular proxies."
        )


if __name__ == "__main__":
    check(Path(sys.argv[1]))
