## Stop babysitting your proxies.

Watchdog 0.5.0 brings automatic proxy switching to a graphical window. Open **Watchdog** from Applications or run `watchdog gui`. Prefer the terminal? The original `watchdog` command opens the same dashboard you know.

- **Watch a backup take over.** Run `watchdog gui --demo` and click **DEMO → Simulate**. No account or real connection required.
- **Bring your own proxies.** Paste a list, enter a host and port or drop a TXT file on Servers. Review the working addresses before saving. Choose Residential for metered plans.
- **Pick a server or use Hop.** Choose how many alternatives to compare, optionally filter by exit country, then test or connect to the fastest passing server.
- **Keep an eye on traffic.** Watch upload and download streams, check latency and review switches in History. Enable the optional tray icon in Settings on supported desktops.
- **Use Xray only for VLESS.** HTTP, HTTPS and SOCKS5 use Watchdog's built-in proxy. Install Xray from Settings for VLESS, or point Watchdog at an existing executable.

### New installation

[Ubuntu / Debian package](https://github.com/spacekestrel/watchdog/releases/download/v0.5.0/watchdog-desktop_all.deb) · [Other Linux installs](https://github.com/spacekestrel/watchdog#install) · [Verify a download](https://github.com/spacekestrel/watchdog/blob/v0.5.0/docs/manual-setup.md#verify-a-download)

Connect your apps to the local address shown in Settings. Only apps using the proxy will switch with Watchdog. You need at least two working servers for automatic failover.

### Upgrading

Run `watchdog update`, then `watchdog desktop install` to refresh the application shortcut. Check the [GTK dependencies](https://github.com/spacekestrel/watchdog/blob/v0.5.0/docs/guide.md#graphical-window) if you used the previous installer. The terminal still works without GTK.

When a brief interruption is convenient, restart the running service with `watchdog stop && watchdog start` to use the new engine. Your profiles, settings and Xray installation stay in place. [Upgrade and rollback guide](https://github.com/spacekestrel/watchdog/blob/v0.5.0/docs/guide.md#software-updates)
