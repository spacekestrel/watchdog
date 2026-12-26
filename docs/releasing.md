# Preparing a Watchdog release

The local release builder signs the Linux installer. Pushing a version tag to the public repository starts publication. Each installer bundle includes the [Mozilla Public License 2.0](../LICENSE) and [licensing notes](../NOTICE.md). Check the redistribution rights for artwork and third-party files before publishing.

## Source layout

- `src/` holds the launchers, Python modules, runtime assets and Xray checksums.
- `tests/` holds the offline unit tests. `tests/integration/` runs the terminal, installer and loopback exercises.
- `tools/` builds releases and runs checks. `skills/` holds the installable assistant instructions.
- `VERSION` and `release.pub` stay at the root beside `install.sh`. Run the commands below from that directory.

## Run the checks

Use an unprivileged Linux account with the installer dependencies. The release checks also need an official Xray Linux ZIP for the test machine. Use the exact version and SHA-256 from `src/xray.lock`. For example, on x86-64 run the following from the source directory.

```sh
version=$(head -n 1 src/xray.lock)
mkdir -p dist
curl --fail --location --proto '=https' --proto-redir '=https' \
  "https://github.com/XTLS/Xray-core/releases/download/$version/Xray-linux-64.zip" \
  -o dist/Xray-linux-64.zip
python3 -IB tools/check.py dist/Xray-linux-64.zip
```

The suite runs the Python unit tests, terminal controls and resize tests, built-in forwarding and Xray parser checks, installer collision checks, signed upgrade and rollback tests, and outage drills with and without VLESS support. The mixed test starts Watchdog without Xray, tests regular proxy switches, verifies cancellation, then selects an external executable for VLESS. The fixture runs temporary VLESS, HTTP CONNECT, HTTPS and SOCKS5 servers. It checks hidden input, TXT snapshots, authenticated and anonymous connections, mixed benchmarks, failed authentication, invalid certificates and automatic recovery across protocols. It redirects the test copy's probes to loopback, uses a disposable home and disables software downloads. The signing test substitutes a local feed and disposable publisher key.

The dashboard check also drives a pseudo-terminal through separate fields, masked paste, cancellation, multi-line review and a direct connection. It counts speed requests against the local endpoint to check Residential mode. Run just this check with `python3 -IB tests/integration/local.py dist/Xray-linux-64.zip --dashboard`.

To test the optional graphical window, install [the GTK dependencies](guide.md#graphical-window), Xvfb, xauth and dbus-run-session. Run the following separately from the headless suite. It opens a private display and tests demo navigation, import review, exact selection, authenticated proxies, VLESS, subscriptions, benchmark, settings, history, disconnect and reconnect with the loopback fixtures.

```sh
GDK_BACKEND=x11 GTK_A11Y=none GSK_RENDERER=cairo dbus-run-session -- xvfb-run -a /usr/bin/python3 -IB tests/integration/graphical.py dist/Xray-linux-64.zip
```

The manual setup check uses the real first connection wizard, covers cancellation during password entry and checks metered profiles after refresh. It stops the selected HTTPS provider and verifies recovery over SOCKS5 with Xray absent from the Watchdog installation. Run it alone with `python3 -IB tests/integration/manual.py dist/Xray-linux-64.zip`.

The assistant check runs the setup wizard, a simulated Ollama HTTP service and a real MCP client in a throwaway home. It verifies authenticated imports, metered exclusions, connection switching, revocation and cleanup. Run it alone with `python3 -IB tests/integration/assistant.py dist/Xray-linux-64.zip`. Keep the source skill in sync with the embedded version in `src/onboard.py`. The unit tests compare them byte for byte.

Add `--gnome` to test GNOME integration on a machine with `/usr/bin/gsettings`, desktop schemas and PyGObject for `/usr/bin/python3`. It uses a private GSettings backend. To run just the offline Python unit tests, use `HOME="$(mktemp -d)" python3 -B -m unittest discover`.

Optional formatting and lint checks use Ruff.

```sh
ruff format --check src src/watchdog tests tools
ruff check src src/watchdog tests tools
```

## Build and sign

During the beta, fixes and installation improvements can use a patch version such as 0.4.1. Reserve minor versions for larger feature updates. Never reuse a published version with different files. Provider refreshes and server switches leave the software version alone.

1. Review `distribution.PROGRAM`. Older updaters extract only the existing list. Keep the runtime flat and test upgrades across skipped versions. Through 0.4.1 the signed updater extracts a fixed file list. The release builder also packs the GUI modules and notices as bytes in `distribution.py`. During the old updater’s pre-activation check, `manage.py --smoke` restores missing entries from that same signed archive inside the temporary release directory. Test a signed 0.4.1 upgrade, menu refresh and rollback. Regenerate `docs/night-shift.svg` from the default launcher icon after artwork changes.
2. Check `src/xray.lock` against the [official Xray releases](https://github.com/XTLS/Xray-core/releases). Obtain both official Linux archives. The packaging tool checks their SHA-256 digests and copies the original files unchanged into the offline bundles with license and source information.
3. Set `VERSION`. Update the versioned URL and `sha256sum install.sh` value in the README. Check that the installer pins the same publisher key as `release.pub`. New publishers must also change both download addresses, replace the public key and use their own signing key. Changing the key on an existing feed without an authenticated migration will break updates.
4. Sign in a trusted checkout on Linux with `dpkg-deb` and OpenSSL 3+. Keep the Ed25519 signing key outside the checkout with mode `0600` and maintain a separate private backup. Anyone with this key could sign updates for installed clients.

```sh
version=$(head -n 1 src/xray.lock)
mkdir -p dist
for file in Xray-linux-64.zip Xray-linux-arm64-v8a.zip; do
  curl -qfsSL --proto '=https' --proto-redir '=https' \
    "https://github.com/XTLS/Xray-core/releases/download/$version/$file" -o "dist/$file"
done
python3 -IB tools/packages.py --key /private/path/to/signing-key.pem --out dist/release \
  --amd64 dist/Xray-linux-64.zip --arm64 dist/Xray-linux-arm64-v8a.zip
(cd dist/release && sha256sum -c SHA256SUMS)
python3 -IB tests/integration/installer.py dist/release dist/Xray-linux-64.zip
```

The installer check stubs curl, verifies the real signatures, rejects tampered downloads, exercises an interactive first launch, unpacks the Debian package without sudo and verifies that first launch works without Xray. The GNOME suite checks that GIO resolves all four icon choices across dashboard restarts. It also covers opt-in, private backups, conflicting edits, pause, restore and removal. For only the small ZIP, `tools/release.py` still accepts `--key` or `--signature`.

## Distribution

Copy only the detached signatures into the checkout. Verify a fresh build before committing the release.

```sh
cp dist/release/*.sig .github/
python3 -IB tools/packages.py --signatures .github --out dist/rebuilt \
  --amd64 dist/Xray-linux-64.zip --arm64 dist/Xray-linux-arm64-v8a.zip
diff -r dist/release dist/rebuilt
```

Commit the reviewed source, version and signatures together. Push the commit to `main` and then tag that commit with `v` followed by the contents of `VERSION`. The tag starts the public release workflow on `spacekestrel/watchdog`. It checks the tag, rebuilds every package, verifies all five signatures and runs the installer test before publishing. A regular branch push never publishes a release. The ZIP entries and Debian tar members use fixed times and no compression for reproducibility.

The 0.x releases are labeled public beta and published in the latest channel used by the updater. Publish the public key fingerprint through a separate trusted channel so first-time users can authenticate it. A checksum downloaded alongside the archive can detect corruption but does not establish who signed it.

Clients fetch the ZIP and signature from `https://github.com/spacekestrel/watchdog/releases/latest/download/`. Source snapshots generated by GitHub cannot replace the signed assets. Verify `watchdog update --check` from an older test installation once there is a public release. A failed check must leave the working installation in place.

Only source files belong in the repository. Keep signing keys, real subscriptions, profiles, state files, databases, logs and local build directories out of commits and release uploads.
