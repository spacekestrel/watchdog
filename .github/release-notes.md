## Watchdog Desktop 0.4.1

[Quick install](https://github.com/spacekestrel/watchdog#quick-install-for-linux) · [Verify a download](https://github.com/spacekestrel/watchdog/blob/main/docs/manual-setup.md#verify-a-download)

- **New installation** — Copy the Linux install command or use the signed Debian package. The script checks system dependencies and suggests packages when something is missing. The Debian launcher downloads Xray on first use as your regular user.
- **Offline installation** — Download the ZIP for x86-64 or ARM64. It includes the pinned Xray archive. Python 3.11+, OpenSSL 3+, util-linux and CA certificates must already be installed.
- **First connection** — Choose one proxy, separate fields, a TXT list or a VLESS subscription. Assistant setup and named providers are optional. Press S at the connection prompt to skip standby checks on single-session plans.
- **Desktop** — Open Watchdog from Applications. Supported desktops also offer Start, Stop and Diagnostics actions. GNOME proxy configuration is opt-in. Use `watchdog proxy restore` to return to the previous settings.
- **App icons** — Night Shift is the default. Open Settings with **4**, press **I** and use **←** or **→** to switch between Night Shift, Fast Hop, One Eye Open and Unhinged.

### Already using Watchdog?

Use `watchdog update` and reopen the dashboard. Run `watchdog desktop install` to add the new shortcuts. Existing proxy settings stay as they are. Restart services when convenient with `watchdog stop && watchdog start` to run the new background code. This briefly interrupts traffic.

The small `watchdog-desktop.zip` remains available for manual installation. [Setup and troubleshooting](https://github.com/spacekestrel/watchdog/blob/main/docs/manual-setup.md)
