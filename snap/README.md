# Watchdog for Snap

The Snap is a local beta. It runs the terminal dashboard as your regular user and keeps its files in `~/snap/watchdog/common/watchdog`. It never migrates or replaces a standalone Watchdog installation. If both are installed, use `snap run watchdog` to select this one explicitly.

## Using the Snap

- Run `watchdog` for the first connection. Add a backup to enable automatic switching. Press **Q** to close the dashboard while the proxy and monitor continue running.
- Run `watchdog ports` and enter one of the displayed addresses in your apps. The Snap does not change GNOME proxy settings. Keep using the same address after a switch.
- HTTP, HTTPS and SOCKS5 use Watchdog’s built-in engine. VLESS requires the matching optional **xray** component. The component includes the pinned Xray executable, license and source reference. The Snap cannot use a host Xray executable.
- `watchdog autostart on` enables startup in desktop sessions supporting Snap autostart. `watchdog autostart off` removes it. Snap owns the app menu icon.
- `watchdog ai setup` lets you choose permissions for manual MCP or a local Ollama model. To connect an MCP client on Ubuntu, use the command `/snap/bin/watchdog` and arguments `["ai", "mcp"]`. Client settings stay under your control. Disable access with `watchdog ai disable`.
- Snap handles software updates. Watchdog still refreshes subscriptions. If Snap reports a busy app, quit the dashboard and run `watchdog stop` when you can interrupt the connection. Retry the refresh, then run `watchdog start`.

## Build and test

On an amd64 or arm64 Ubuntu machine with Python 3.11+ and snapd 2.67+, run these commands from the repository root. The optional ZIP must be the official release for your build machine and match the SHA-256 in `src/xray.lock`.

```sh
python3 -B -m unittest tests.test_snap
python3 -IB tools/build_snap.py --out dist --xray /path/to/Xray-linux-64.zip
```

Omit `--xray` to build just the small base package. The builder uses `snap pack` and an explicit file list. It does not sign in, publish, or copy local profiles. For a test with both parts, install the matching local Snap and component together in a disposable Ubuntu VM. Check that the component is listed by `watchdog xray`.

The package uses strict confinement. The network plugs connect to remote servers and listen on local ports. The home plug supports user-selected proxy lists and the optional assistant inbox. The desktop plug supports notifications. LAN sharing is opt-in. The Snap ships its own text illustration in place of the standalone help artwork.
