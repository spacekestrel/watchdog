# Building and checking Watchdog Smol

Run the following from the root of the public Watchdog source checkout containing `smol/`. The builder renders the GUI's existing dog, portals and launcher icon using the system Python, Pycairo, PyGObject, GI Cairo and librsvg. No browser extension dependencies are downloaded at build time.

```bash
python3 -IB smol/build.py
node smol/tests/core.test.cjs
node smol/tests/background.test.cjs
node smol/tests/import.test.cjs
web-ext lint --source-dir dist/smol/firefox --no-config-discovery
(cd dist/smol && sha256sum --check SHA256SUMS)
```

The versioned ZIP contains a Chrome folder, the Firefox ZIP, native bridge sources and instructions. The individual platform archives are available alongside it. The public key in `smol/native/chrome.pub` gives the unpacked build its stable ID. A store release must use a matching key or update the allowlist. There is no signing key in this tree.

## Publishing Smol

Smol takes its version from `smol/build.py`. Update the version, the Smol links in both READMEs and `.github/smol-release-notes.md` together. After the checks below, tag the tested public commit with `smol-v` followed by the version, for example `smol-v0.1.0`.

Pushing the tag runs the Smol workflow. It tests the JavaScript, builds both extensions, checks each manifest against the tag and publishes four ZIPs with checksums. The release is marked as a prerelease with Latest disabled. The Linux app uses its own `VERSION`, `v*` tags and signed installers at `releases/latest/download`.

## Native bridge integration

The PC test needs OpenSSL and an Xray archive matching the project's pinned checksum. Point `WD_XRAY` to that archive and run the test as a regular Linux user.

```bash
python3 -IB smol/tests/native.py "$WD_XRAY"
```

The test creates a temporary home and fixture copy of Watchdog with checks pointed at local endpoints. It never uses the real browser profile or installed service. It exercises both browser message formats, invalid inputs, redaction, control permissions, automatic switching settings, exact and ranked switches, a VLESS hop, stop detection, uninstall and unrelated file preservation.

The test helper suite requires `/usr/bin/curl`. It checks install and removal alongside Companion, invalid input handling and a local HTTPS 204 response through HTTP, HTTPS and SOCKS5. The HTTP and HTTPS fixtures cover both open proxies and Basic logins. Only the test process uses the loopback destination and ephemeral certificate.

## Browser integration

Install the matching browser drivers, Xvfb, xauth, D-Bus, the GUI dependencies and NSS `certutil` in the test environment. Set `CHROME`, `CHROMEDRIVER`, `FIREFOX`, `GECKODRIVER` and `WD_XRAY` to absolute paths. Use Chrome for Testing for unpacked loading and the Firefox executable directly. Run in a disposable graphical session.

```bash
export WD_BUILDS="$PWD/dist/smol"
export WD_TEST="$(mktemp -d)"
(
  export HOME="$WD_TEST/home"
  export XDG_CONFIG_HOME="$HOME/.config" XDG_DATA_HOME="$HOME/.local/share"
  export XDG_CACHE_HOME="$HOME/.cache" XDG_RUNTIME_DIR="$HOME/runtime"
  mkdir -p -m 700 "$XDG_RUNTIME_DIR"
  unset DBUS_SESSION_BUS_ADDRESS WAYLAND_DISPLAY
  export GTK_A11Y=none GSK_RENDERER=cairo GDK_BACKEND=x11 WD_TEST_GUI=1
  dbus-run-session -- xvfb-run -a -s '-screen 0 1380x1050x24 -nolisten tcp' \
    python3 -IB smol/tests/browser.py
)
```

Use a dedicated D-Bus session when testing GUI launch. Omit `WD_TEST_GUI` to skip launching the fixture GUI. Driver logs and screenshots go in `WD_TEST`. Each browser gets its own fresh profile and trusts the temporary HTTPS fixture only inside the temporary test home.

The WebDriver suite opens each packaged popup as an extension page. It loads a page through the local Watchdog route, checks cancelled and confirmed hops, toggles shared recovery, checks browser settings restoration and removes the bridge before the standalone tests. The tests also check screen help, the bridge setup command, data estimates, line-specific import errors, the first saved proxy, empty site lists, pasted links and cancellation of a direct exception. Marker responses distinguish direct, HTTP, HTTPS and SOCKS5 traffic. A deliberately unreachable server exercises browser retry and explicit failure. Context-menu callbacks, policy conflicts, permission errors, storage rollback and concurrent requests also have simulated browser API coverage.

The import tests exercise the TXT picker, CSV drag-and-drop, Manual, hidden credentials, residential controls, unsupported SOCKS5 guidance, the separate import tab and optional helper. A local proxy returns a 407 challenge and records a synthetic login without forwarding traffic. The suite checks that preview does not contact it and testing leaves routing unchanged.

Repeat with `WD_TEST_LOGIN=1` for the optional sign-in path. This creates disposable copies of both extensions with the site permission pre-granted, tests real HTTP Basic proxy challenges, and forgets the session login. The regular builds keep this permission optional. The suite does not automate the browser permission dialog.

## Review results for 0.1.0

- Chrome for Testing 159.0.8154.112 and Firefox 155.0.1 passed the isolated browser suite on Linux.
- All 23 JavaScript tests passed. Firefox extension lint reported zero errors, notices or warnings.
- The native suite passed using the public 0.5.0 code. A second isolated compatibility run with the GUI-enabled 0.4.1 program modules also passed.
- The Firefox binary ran outside Snap confinement. Store signing, managed browsers, confined native messaging, production providers, other operating systems and the oldest declared browser versions were outside these checks.
