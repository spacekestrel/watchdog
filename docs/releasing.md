# Preparing a Watchdog Desktop release

The local release builder signs the Linux installer. Pushing a version tag to the public repository starts publication. The Watchdog license is undecided.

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

The suite runs the Python unit tests, terminal controls and resize tests, Xray parser checks, installer collision checks, signed upgrade and rollback tests, and two end-to-end outage drills. The fixture runs temporary VLESS, HTTP CONNECT, HTTPS and SOCKS5 servers. It checks hidden input, TXT snapshots, authenticated and anonymous connections, mixed benchmarks, failed authentication, invalid certificates and automatic recovery across protocols. It redirects the test copy's probes to loopback, uses a disposable home and disables software downloads. The signing test substitutes a local feed and disposable publisher key.

The dashboard check also drives a pseudo-terminal through separate fields, masked paste, cancellation, multi-line review and a direct connection. It counts speed requests against the local endpoint to check Residential mode. Run just this check with `python3 -IB tests/integration/local.py dist/Xray-linux-64.zip --dashboard`.

The manual setup check uses the real first connection wizard, covers cancellation during password entry and checks metered profiles after refresh. Run it alone with `python3 -IB tests/integration/manual.py dist/Xray-linux-64.zip`.

The assistant check runs the setup wizard, a simulated Ollama HTTP service and a real MCP client in a throwaway home. It verifies authenticated imports, metered exclusions, connection switching, revocation and cleanup. Run it alone with `python3 -IB tests/integration/assistant.py dist/Xray-linux-64.zip`. Keep the source skill in sync with the embedded version in `src/onboard.py`. The unit tests compare them byte for byte.

Add `--gnome` to test GNOME integration on a machine with `/usr/bin/gsettings`, desktop schemas and PyGObject for `/usr/bin/python3`. It uses a private GSettings backend. To run just the offline Python unit tests, use `HOME="$(mktemp -d)" python3 -B -m unittest discover`.

Optional formatting and lint checks use Ruff.

```sh
ruff format --check src src/watchdog tests tools
ruff check src src/watchdog tests tools
```

## Build and sign

1. During the public beta, use patch versions for fixes (e.g. `0.2.1`), minor versions for new features (e.g. `0.3.0`), and `1.0.0` for the first stable release. After 1.0, bump the major version for incompatible changes. Provider refreshes and server switches leave the software version alone. Never reuse a published version with different files.
2. Review `distribution.PROGRAM`. The signed ZIP keeps the runtime flat and adds the installer and offline guides, screenshots and skill listed in `tools/release.py`. Older updaters extract their own allowlist. If a new file becomes mandatory, maintain a compatible bootstrap for users skipping intermediate versions.
3. Review any change to `src/xray.lock` against the [official Xray releases](https://github.com/XTLS/Xray-core/releases). Match the release tag, asset names and SHA-256 digests, including architecture suffixes in `distribution.MACHINES`. Re-run the parser and connection checks before signing.
4. Sign from a trusted checkout. Use the existing Ed25519 key matching `release.pub`. Keep it outside the checkout with mode `0600` and maintain a separate private backup. Anyone with this key could sign code for installed clients. The builder verifies the signature before writing the release files.

```sh
python3 -IB tools/release.py --key /private/path/to/signing-key.pem --out dist/release
cd dist/release
sha256sum -c SHA256SUMS
openssl pkeyutl -verify -rawin -pubin -inkey release.pub \
  -in watchdog-desktop.zip -sigfile watchdog-desktop.zip.sig
```

A new independent publisher must generate their own key pair before the first release, set the correct feed in `src/distribution.py` and replace the bundled public key. An existing installation trusts its installed public key. Replacing the key without an authenticated migration will break updates.

## Distribution

From the source root, copy only the detached signature into the checkout. Verify a fresh build against that signature before committing the release.

```sh
cp dist/release/watchdog-desktop.zip.sig .github/watchdog-desktop.zip.sig
python3 -IB tools/release.py --signature .github/watchdog-desktop.zip.sig --out dist/rebuilt
diff -r dist/release dist/rebuilt
```

Commit the reviewed source, version and signature together. Push the commit to `main` and then tag that commit with `v` followed by the contents of `VERSION`. Pushing the tag triggers the release workflow on `spacekestrel/watchdog`. It checks the tag, rebuilds the exact archive from the tagged files and verifies the signature before uploading `watchdog-desktop.zip`, `watchdog-desktop.zip.sig`, `release.pub` and `SHA256SUMS`. A regular branch push never publishes a release. The ZIP uses uncompressed entries for identical bytes across compression library versions.

The 0.x releases are labeled public beta and published in the latest channel used by the updater. Publish the public key fingerprint through a separate trusted channel so first-time users can authenticate it. A checksum downloaded alongside the archive can detect corruption but does not establish who signed it.

Clients fetch the ZIP and signature from `https://github.com/spacekestrel/watchdog/releases/latest/download/`. Source snapshots generated by GitHub cannot replace the signed assets. Verify `watchdog update --check` from an older test installation once there is a public release. A failed check must leave the working installation in place.

Only source files belong in the repository. Keep signing keys, real subscriptions, profiles, state files, databases, logs and local build directories out of commits and release uploads.
