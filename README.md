# Watchdog Desktop

**Public beta** · [Download for Linux](https://github.com/spacekestrel/watchdog/releases/latest) · [Install](#install) · [Everyday controls](#everyday-controls)

A Linux terminal dashboard that keeps a local Xray proxy running, checks whether traffic actually gets through, and finds a working backup when a route fails. Bring your own VLESS subscription.

```text
 /ᐠ •ᴥ• ᐟ\   WATCHDOG                                      14:32

 [1] Overview       [2] Servers       [3] History       [4] Settings
 ────────────────────────────────────────────────────────────────
 PT   Lisbon · main                                   ● CONNECTED
      GRPC / REALITY                                  Session 54m

 LATENCY                  176 ms    TRAFFIC            1.9 GiB 24h
 ▁▁▂▁▂▁▁▁▅▂▁▁▃▁▁▁▂▁▁▁▁▁▂▁▂▁▁▂▂▁    ↓  5.9 KiB/s     ▁▂▃▁▅▃▂▂▅▃▂▁
                                    ↑  4.9 KiB/s     ▁▂▁▂▂▃▂▁▁▃▁▁

 [H] Hop      [B] Benchmark       [D] Doctor      [?] Help   [Q] Quit
```

*Illustrative data.* Watchdog is a local HTTP and SOCKS5 proxy. Only applications configured to use it send traffic through it. There is no system-wide VPN, DNS enforcement or kill switch.

## Install

Use a regular Linux desktop account with Python 3.11 or newer, OpenSSL 3+, `setpriv` from util-linux, CA certificates and a UTF-8 terminal. The home filesystem must allow executables, local sockets, file locks and atomic directory exchanges (`renameat2`). The kernel needs `/proc` and `memfd_create`. No administrator access, Python packages or system service setup is needed.

1. Get `watchdog-desktop.zip` and `watchdog-desktop.zip.sig` from the [latest release](https://github.com/spacekestrel/watchdog/releases/latest). Verify them before running the installer. With an independently trusted copy of `release.pub`, the following command must succeed.

   ```sh
   openssl pkeyutl -verify -rawin -pubin -inkey release.pub \
       -in watchdog-desktop.zip -sigfile watchdog-desktop.zip.sig
   ```

2. Extract into a fresh directory, then run the installer. From a trusted source checkout, run just the last line.

   ```sh
   python3 -m zipfile -e watchdog-desktop.zip watchdog-desktop
   cd watchdog-desktop
   sh install.sh
   ```

3. Give your provider a short name like `main`. Paste the private HTTPS subscription URL at the **hidden** prompt and press Enter. Add another provider if desired. Disable standby probes if your plan limits simultaneous sessions.
4. Choose whether to start now and whether to start on desktop login. Watchdog checks prospective servers, starts the first working route and shows the addresses to use. The installer leaves browser, desktop proxy, firewall and network settings alone.
5. In your browser or application, choose SOCKS5 at `127.0.0.1` and the port shown by `watchdog ports`. Enable remote DNS for SOCKS5 if supported. Alternatively set the displayed HTTP proxy for HTTP and HTTPS. Check that the application uses the expected exit.

The installer downloads a private copy of [Xray-core](https://github.com/XTLS/Xray-core/releases/tag/v26.12.22) for your CPU. It checks the archive against the SHA-256 digest in `xray.lock` before extracting Xray. To supply the matching official Linux archive yourself, use `sh install.sh --xray-zip /path/to/Xray-linux-64.zip` on x86-64. Add `--no-setup` to postpone the wizard until the first interactive launch.

Run `~/.local/bin/watchdog` if `~/.local/bin` is outside your PATH or another command has the same name. The installer refuses to overwrite an existing launcher or application directory. It selects alternative ports when the default ones are occupied. Existing Xray installations remain separate.

## Everyday controls

Run `watchdog` in a terminal to open the dashboard. Press **?** for shortcuts. Closing the dashboard with **Q** leaves the proxy and monitor running. Use `watchdog stop` to stop both, and `watchdog start` to resume.

| Key | What it does |
| --- | --- |
| **1** | See your route, latency, traffic and standby servers. |
| **2** | Search with **/**, sort with **S**, highlight a server and press **Enter** to connect. |
| **Space** | Mark several servers in the list. **B** tests them. **Enter** opens a race. |
| **H** | Type a number, then **Enter** to try that many servers and connect to the fastest. **T** tests only. |
| **3** | Use **← →** for activity, recent events and traffic. |
| **4** | Manage subscriptions, view ports, configure updates, change failover rules and control services. |
| **T** / **M** in Settings | Switch between Amber and Classic or choose Cheems, Professional or Unhinged. |
| **D** | Run diagnostics. Press **C** to copy a report without provider links or server names. |

`watchdog help` gives a short overview. `watchdog help --all` lists advanced commands. For example, `watchdog hop --best 5 --preview` tests five servers without switching. Speed tests can download up to 64 MiB per server.

### Providers

Choose **Settings → Manage providers**, or use the following commands. Enter the URL only at the hidden prompt. Treat it as a password.

```sh
watchdog providers list
watchdog providers add backup
watchdog providers replace backup
watchdog providers remove backup
```

- Supported feeds are HTTPS responses with one `vless://` link per line in UTF-8, either plain or Base64 encoded. Common TCP/RAW, WebSocket, gRPC and XHTTP settings are supported, including TLS and REALITY. Compatibility depends on provider options. Proprietary app links, YAML, arbitrary JSON and other protocols are outside the importer.
- Names have 1–24 lowercase ASCII letters, digits or underscores and start with a letter or digit. There is a limit of 32 providers, 512 entries or 4 MiB per response, and 2,048 combined profiles. Provider names distinguish identical server labels.
- For automation, pipe a URL from a secret manager to `watchdog setup --name main --stdin` or `watchdog providers add backup --stdin`. Keep it out of command arguments and shell history.
- While running, Watchdog refreshes the catalog hourly. A failed download, invalid profile or drop below 80% of a provider's previous count holds back the whole refresh. A changed active profile stays in use until you switch. Switch to another provider before removing the active one.
- `watchdog refresh --dry` previews a refresh. `watchdog refresh` applies it. `watchdog refresh --rollback` restores the previous catalog. Up to five snapshots are retained by default. Editing provider accounts clears old catalog snapshots.

### What runs in the background

Watchdog checks connectivity every 30 seconds by default. Two of three HTTPS checks must pass. If a failure persists and the local network is working, Watchdog tests alternatives before switching. If a new route fails verification, it tries to restore the previous configuration. A switch can interrupt active connections.

**Unverified** means traffic passed but the exit country could not be established. With the default settings no countries are blocked. A country filter on a manual hop needs a confirmed match. Geographic preferences are routing aids and cannot guarantee location or anonymity.

Three backup slots are enabled by default. Standby probes, manual tests and failover can open additional sessions. Set **Standby servers** to zero to disable routine background backup checks. Desktop alerts use `notify-send` and a desktop session bus when available. Start at login is optional on desktops supporting XDG autostart.

```sh
watchdog status
watchdog ports
watchdog doctor
watchdog report
watchdog autostart on
watchdog autostart off
```

### Privacy and network access

- The application directory is `~/.local/share/watchdog-desktop`. It includes local settings, subscription links, Xray profiles, snapshots, rollback data and SQLite history. Directory permissions restrict access to your account. Files are stored in plaintext. Keep backups private. Do not share the state folder. History defaults to 30 days.
- Subscription requests and GitHub downloads use direct HTTPS. For connectivity checks, Watchdog contacts Google, Cloudflare and Apple through the proxy. It uses ipify to obtain the exit IP and may send that address directly to ipinfo.io for a country lookup. Those services see the requesting IP. Direct network and DNS checks help distinguish a local outage from proxy failure. Speed tests use Cloudflare.
- By default all proxy and metrics listeners bind to loopback. Other local users on a shared machine can reach loopback ports. Use a trusted desktop. **LAN sharing is optional**. `watchdog share` enables password-protected SOCKS and HTTP on all IPv4 interfaces and prints the password. Use only on trusted networks because client-to-proxy authentication can travel in cleartext. Sharing persists across switches. `watchdog share --rotate` replaces the password. `watchdog share --disable` removes the network listeners.
- `watchdog stop` leaves desktop proxy preferences in place. On GNOME, `watchdog stop --direct` can temporarily pause a matching manual proxy. This exposes your regular network address. `watchdog start` restores the saved mode if the settings still match.

## Software updates

Automatic updates are enabled by default while Watchdog runs. Once a day it tries to fetch a signed ZIP from [spacekestrel/watchdog releases](https://github.com/spacekestrel/watchdog/releases/latest). The 0.x series is the public beta. An unavailable feed leaves the installed version in place.

Before activating a newer version, Watchdog checks the Ed25519 signature with its installed public key and tests the staged code, Xray and active configuration. A signed release can change the pinned Xray version. Reopen the dashboard to load new interface code. Running services keep their existing version until the next start. To apply immediately, run `watchdog stop && watchdog start` when a short interruption is convenient.

| Command | Purpose |
| --- | --- |
| `watchdog --version` | Show the installed version. |
| `watchdog update --check` | Check the signed feed without installing. |
| `watchdog update` | Install a newer signed release now. |
| `watchdog update --auto off` | Disable daily software updates. Use `on` to re-enable. |
| `watchdog update --rollback` | Restore the previous installed version and pause automatic updates. |

## Troubleshooting and removal

If first connection fails, run `watchdog providers list`, check the subscription format and network, then retry `watchdog setup`. Use `watchdog refresh --dry` to check for feed errors. If a port is busy at startup, resolve the conflict before retrying. Watchdog never stops another program to free a port.

To remove Watchdog, first undo any proxy settings you added to your applications. Close the dashboard and run `watchdog uninstall`. Confirm to stop the private processes and delete the managed launcher, matching login entry, installed versions, Xray, credentials, settings and history. The downloaded ZIP and source folder remain yours.

## Project status

The Watchdog license is undecided. This distribution includes no Xray executable. The installer keeps the upstream license beside the downloaded executable as `XRAY-LICENSE`. The source checkout includes test and release instructions in `RELEASING.md`.
