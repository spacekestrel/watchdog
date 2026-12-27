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

The desktop group test runs against the monitor from this checkout. It starts an HTTP provider separately, activates a two-member group, stops that provider and verifies that the monitor picks the other member while a third server remains available. It also checks stale IDs, paused recovery, permission checks, release and manual overrides. The offline desktop suite covers deleted or changed profiles, metered and blocked servers, ordering, exhaustion and rollback.

The PC test needs OpenSSL and an Xray archive matching the project's pinned checksum. Point `WD_XRAY` to that archive and run the test as a regular Linux user.

```bash
python3 -IB smol/tests/native.py "$WD_XRAY"
```

The test creates a temporary home and fixture copy of Watchdog with checks pointed at local endpoints. It never uses the real browser profile or installed service. It exercises both browser message formats, invalid inputs, redaction, control permissions, automatic switching settings, exact and ranked switches, a VLESS hop, stop detection, uninstall and unrelated file preservation.

The test helper suite requires `/usr/bin/curl`. It checks install and removal alongside Companion, invalid input handling and a local HTTPS 204 response through HTTP, HTTPS and SOCKS5. The HTTP and HTTPS fixtures cover both open proxies and Basic logins. Only the test process uses the loopback destination and ephemeral certificate.

## Browser integration

Both browsers exercise the one-screen group editor, filtered additions, manual priority, saving without switching, editing with an older bridge, the disabled switch and update guide in Proxies, one-click group activation, the active group lock, stopping and deleting. The tests check that the Save bar appears only for edits, that Cancel restores the original group and that removing a group via **•••** preserves its proxies. Browser-only groups and saved site routes run separately.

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
  dbus-run-session -- xvfb-run -a -s '-screen 0 1380x1050x24 -nolisten tcp' \
    python3 -IB smol/tests/ui_review.py
)
```

Run the integration tests sequentially because the temporary Watchdog monitors share default ports. The separate `ui_review.py` test uses a simulated Watchdog Desktop installation with 31 fictional servers. It checks one-click pause and resume, restoring browser settings, the server list in Hop, browser defaults on a separate screen under Settings, undo, and preserving website rules when switching defaults, live data estimates, one-click group replacement and recovery from busy errors, long hosts and distinct ports at narrow widths, draft restoration and clearing, adding a proxy inside a website rule, Watchdog Desktop detection, group details, active and paused backups, group creation and assignments, direct routing, undo after removing a rule, Watchdog Desktop settings, rule previews and redacted activity.

Use a dedicated D-Bus session when testing GUI launch. Omit `WD_TEST_GUI` to skip launching the fixture GUI. Driver logs and screenshots go in `WD_TEST`. Each browser gets its own fresh profile and trusts the temporary HTTPS fixture only inside the temporary test home.

The WebDriver suite opens each packaged popup as an extension page. It loads a page through the local Watchdog route, checks one-click server selection and Test & switch, toggles shared recovery, checks browser settings restoration and removes the bridge before the standalone tests. The tests check the bridge setup command, data estimates, line-specific import errors, the first saved proxy, group ordering, hostname matching, pasted links, undo, shortcut navigation, animation on mouse hover and cancellation of direct fallback. Marker responses distinguish direct, HTTP, HTTPS and SOCKS5 traffic. A deliberately unreachable server exercises browser retry and explicit failure. Context-menu callbacks, policy conflicts, permission errors, storage rollback and concurrent requests also have simulated browser API coverage.

The import tests exercise the TXT picker, CSV drag-and-drop, Manual, hidden credentials, residential controls, unsupported SOCKS5 guidance, the separate import tab and optional helper. A local proxy returns a 407 challenge without forwarding traffic. Firefox skips plain HTTP credentials, including during a confirmed test. The suite checks that preview does not contact it and testing leaves routing unchanged.

Repeat with `WD_TEST_LOGIN=1` for the optional sign-in path. In a disposable Firefox profile the test loads the unmodified ZIP, declines and then accepts the browser’s actual permission prompt, answers a local HTTPS proxy's Basic challenge and forgets the login. Chrome uses a separate test copy with site access and privacy permission pre-granted. This run also toggles WebRTC settings and compares two live tabs visiting the same local test hostname before and after the original tab closes.

## Smol 0.2.0 source build checks

- The linked library tests open Proxies, check the selected server, hide empty sections, verify direct import and group creation, check saving either type returns to its visible row below the proxy lists without changing the route, check one-click group switches and test tooltips. Hover, keyboard focus and tap help stay inside the popup and leave controls and confirmation dialogs alone. Moving away or pressing Escape dismisses the tip. The toolbar check opens the extension from a user gesture in each disposable profile and verifies that a resize notification cannot cancel pending hover help. Both Refresh buttons run against the local bridge. Only Proxies has a searchable list. Tests check the animated indicator, completion, search and focus retention, and retry when the bridge is absent.

- Chrome for Testing 159.0.8154.112 and Firefox 155.0.1 passed the isolated standard and optional permission runs on Linux. Both tabs used the temporary proxy in Chrome. Only the chosen tab used it in Firefox. Closing its owner cleared the temporary choice in both.
- All 39 JavaScript tests and the native suite passed. Firefox extension lint returned no errors, warnings or notices. Two fresh builds matched byte for byte.

- JavaScript coverage includes individual proxies, mixed app and website routes, ranking and group validation, temporary choices, undo, session login scoping, permission errors, storage rollback and settings validation.
- Test the optional checks helper with the native suite. It serves a small HTTPS trace locally, verifies the returned IP and country, and rejects an unexpected response. No public IP lookup is needed.
- The browser suite opens extension pages in disposable profiles. It exercises real proxy settings and test requests, plus saved rules, pauses, backup retry, redacted activity, exports and restore. It checks the exit confirmation without sending a public request.
- Compare versioned outputs from two fresh build directories with `cmp first/SHA256SUMS second/SHA256SUMS`. Verify archives by running `sha256sum --check SHA256SUMS` inside the output folder.
- Store signing, managed browser policies, Snap confinement, production providers and older browser versions require separate checks.

## Review results for 0.1.0

- Chrome for Testing 159.0.8154.112 and Firefox 155.0.1 passed the isolated browser suite on Linux.
- All 23 JavaScript tests passed. Firefox extension lint reported zero errors, notices or warnings.
- The native suite passed using the public 0.5.0 code. A second isolated compatibility run with the GUI-enabled 0.4.1 program modules also passed.
- The Firefox binary ran outside Snap confinement. Store signing, managed browsers, confined native messaging, production providers, other operating systems and the oldest declared browser versions were outside these checks.

## Firefox review results for 0.1.1

- All 24 JavaScript tests passed. Mozilla web-ext 10.10.0 reported zero errors, notices or warnings.
- Firefox 155.0.1 on Linux passed both isolated runs using the same unsigned ZIP. This included Companion, routing through HTTP, HTTPS and SOCKS5, site rules, backup retries, failure without a direct fallback and restoring the previous proxy settings.
- Firefox declined and then granted optional permissions in a disposable profile. A local TLS proxy verified the test login. A plain HTTP test proxy received no credentials. Unit tests cover clearing credentials on revocation.
- These checks used local fixtures. They exclude store signing, Snap confinement, production providers, other platforms and the oldest supported Firefox build.
