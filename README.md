# Watchdog Desktop

**Stop babysitting your proxy.**

Watchdog is a Linux terminal app for Xray. Give it your VLESS subscription and point your apps at one local address. If your server stops passing traffic, Watchdog tests alternatives and switches when it finds one that works. Your apps keep the same settings.

[**Download the Linux beta**](https://github.com/spacekestrel/watchdog/releases/latest) · [Install](#install) · [Supported subscriptions](#providers) · [Privacy](#privacy-and-network-access)

![Watchdog in the Amber theme. Warsaw is connected, with live latency and traffic charts and three recently tested backups in Frankfurt, Amsterdam and Stockholm.](https://raw.githubusercontent.com/spacekestrel/watchdog/main/docs/overview.png)

*Amber theme, sample data. Press <kbd>Q</kbd> to close the dashboard. The dog stays on duty.*

## What if Warsaw goes down?

> 🐕 “Warsaw went bonk. We’re in Frankfurt now. Go back to sleemp, fren.” — **Cheems, 03:17**

In this example, Warsaw is carrying your traffic. Watchdog checked Frankfurt a minute ago. Amsterdam and Stockholm are on standby too.

Even when Xray says it’s connected, pages can stop loading. By default, Watchdog sends HTTPS requests to three sites every 30 seconds. If fewer than two respond as expected, it retries and checks whether your own network is down.

**If the problem is the proxy, Watchdog tests a backup before switching.** It checks the new route again after the switch and tries to restore the previous configuration if verification fails. Active calls or downloads can briefly disconnect.

The three standby slots can draw from different providers. Watchdog refreshes your server list **every hour** while running. If a provider sends an empty or suspiciously short list, Watchdog keeps the last good one.

## Slow connection? Race five servers.

Press <kbd>H</kbd> <kbd>5</kbd> <kbd>Enter</kbd> to try five alternatives and connect to the fastest one that passes. Your current route stays active during testing. Just curious? Finish with <kbd>T</kbd> to see the results without switching.

![Watchdog's Hop dialog showing five servers, the country selector, estimated time, maximum download and Test only option.](https://raw.githubusercontent.com/spacekestrel/watchdog/main/docs/hop.png)

On a metered connection, try a smaller number. Speed tests can download up to 64 MiB per server.

<details>
<summary><strong>Prefer to pick a server yourself?</strong> Compare Frankfurt and Amsterdam</summary>

Frankfurt passed **22 of 22** checks and had the lower delay. Amsterdam had the faster download at **75.2 Mbit/s**. You might pick Frankfurt for a video call and Amsterdam for a 10 GB download.

![The Servers tab compares two providers by exit country, successful checks, download speed, delay and overall score.](https://raw.githubusercontent.com/spacekestrel/watchdog/main/docs/servers.png)

Press <kbd>2</kbd>, find a server with <kbd>/</kbd>, highlight it, press <kbd>Enter</kbd> and confirm. To compare just your favorites, mark them with <kbd>Space</kbd> and press <kbd>B</kbd>.

</details>

## Install

The installer sets up Xray in your home directory. **No sudo, pip or system service required.** Tested on Ubuntu x86-64 with Python 3.11 and 3.14.

Bring an [HTTPS VLESS subscription](#providers), Python 3.11+, OpenSSL 3+, `setpriv` from util-linux, CA certificates and a UTF-8 terminal.

**1. Download and verify.** Save the [installer ZIP](https://github.com/spacekestrel/watchdog/releases/latest/download/watchdog-desktop.zip) and [signature](https://github.com/spacekestrel/watchdog/releases/latest/download/watchdog-desktop.zip.sig) in a fresh directory. Verify them with a copy of [`release.pub`](https://raw.githubusercontent.com/spacekestrel/watchdog/main/release.pub) you trust independently.

```sh
openssl pkeyutl -verify -rawin -pubin -inkey release.pub \
  -in watchdog-desktop.zip -sigfile watchdog-desktop.zip.sig
```

**2. Install after verification succeeds.** From a trusted source checkout, run just the last line.

```sh
python3 -m zipfile -e watchdog-desktop.zip watchdog-desktop
cd watchdog-desktop
sh install.sh
```

**3. Paste your subscription URL** at the hidden prompt. The wizard finds a working route and offers to start Watchdog at login. On a single-session plan, disable standby checks.

**4. Set your app’s proxy.** Run `watchdog ports` to see the addresses. Choose SOCKS5 with remote DNS if available, or use the HTTP proxy for both HTTP and HTTPS.

> Watchdog only handles traffic from apps configured to use its proxy. It leaves system routing and firewall settings alone. There’s no system-wide VPN, DNS enforcement or kill switch.

<details>
<summary>Already running Xray, installing offline or using another Linux distribution?</summary>

Watchdog installs to `~/.local/share/watchdog-desktop`. It refuses to overwrite an existing launcher or application directory and picks alternative ports when the default ones are busy. Run `~/.local/bin/watchdog` if `~/.local/bin` is outside your PATH or another command has the same name.

The installer downloads [Xray-core](https://github.com/XTLS/Xray-core/releases/tag/v26.12.22) for your CPU and verifies its SHA-256 digest against `xray.lock`. To supply the matching official archive yourself on x86-64, use `sh install.sh --xray-zip /path/to/Xray-linux-64.zip`. Add `--no-setup` to postpone the wizard until the first interactive launch.

Your home filesystem must support executables, local sockets, file locks and atomic directory exchanges (`renameat2`). The kernel needs `/proc` and `memfd_create`. Other Linux platforms and provider-specific options may need further testing.

</details>

## Everyday controls

Run `watchdog` to open the dashboard. Press <kbd>?</kbd> for help. Desktop alerts let you know when Watchdog switches servers, even with the dashboard closed.

| Key | What you can do |
| --- | --- |
| <kbd>1</kbd> Overview | Watch latency, traffic and standby checks in real time. |
| <kbd>2</kbd> Servers | Search with `/`, sort with `S`, connect with `Enter` or mark several with `Space`. |
| <kbd>3</kbd> History | Use `←` and `→` to see switches, recovery times and traffic. |
| <kbd>4</kbd> Settings | Manage providers, view ports and configure backups, updates and services. |
| <kbd>H</kbd> Hop | Type a server count. Use `C` and a country code such as `DE` to require a verified exit there. |
| <kbd>D</kbd> Doctor | Check the setup. Press `C` to copy a report without provider links or server names. |
| <kbd>Q</kbd> Quit | Close the dashboard. Use `watchdog stop` to stop both Xray and monitoring. |

In Settings, <kbd>T</kbd> switches between **Amber** and **Classic**. Press <kbd>M</kbd> to change the dog’s personality. **Cheems** is the default. **Professional** sticks to the facts. **Unhinged** has opinions about packet loss.

<details>
<summary>Terminal commands, alerts and startup</summary>

```sh
watchdog status
watchdog hop --best 5 --preview
watchdog doctor
watchdog report
watchdog stop
watchdog start
watchdog autostart on
watchdog autostart off
```

Run `watchdog help` for a quick introduction or `watchdog help --all` for advanced commands. Desktop alerts use `notify-send` and a desktop session bus. Login startup is optional and uses XDG autostart.

On GNOME, `watchdog stop --direct` can temporarily pause a matching manual proxy. This exposes your regular network address. `watchdog start` restores the saved mode if the settings still match. A plain `watchdog stop` leaves desktop proxy preferences in place.

</details>

## Providers

Watchdog reads **HTTPS subscriptions** with one `vless://` link per line, in plain UTF-8 or Base64. It supports common TCP/RAW, WebSocket, gRPC and XHTTP configurations, including TLS and REALITY. Provider-specific options can vary. Proprietary app links, YAML and JSON feeds aren’t supported.

Go to **Settings → Manage providers** to add another subscription. A provider name appears beside every server so you can tell two identically named locations apart. Treat each subscription URL like a password.

<details>
<summary>Managing subscriptions, automatic refresh and rollback</summary>

```sh
watchdog providers list
watchdog providers add backup
watchdog providers replace backup
watchdog providers remove backup
```

- Use 1–24 lowercase ASCII letters, digits or underscores for names. Start with a letter or digit. The limits are 32 providers, 512 entries or 4 MiB per response, and 2,048 combined profiles.
- For automation, pipe a URL from a secret manager to `watchdog setup --name main --stdin` or `watchdog providers add backup --stdin`. Keep it out of command arguments and shell history.
- A failed download, invalid profile or drop below 80% of a provider's previous count holds back the whole refresh by default. A changed active profile stays in use until you switch. Switch to another provider before removing the active one.
- `watchdog refresh --dry` previews a refresh. `watchdog refresh` applies it. `watchdog refresh --rollback` restores the previous catalog. Watchdog retains up to five snapshots by default. Editing provider accounts clears old catalog snapshots.

</details>

<details>
<summary>Single-session plans and unverified countries</summary>

Watchdog checks up to three standby servers by default. Set **Standby servers** to zero to disable routine backup checks. Manual tests and failover can still open additional sessions.

**Unverified** means the traffic checks passed but Watchdog couldn't establish the exit country. No countries are blocked by default. A country filter on a manual hop needs a confirmed match. Geographic preferences cannot guarantee location or anonymity.

</details>

## Privacy and network access

Watchdog stores your subscription links, Xray profiles, snapshots, rollback data, settings and history in **plaintext** under `~/.local/share/watchdog-desktop`. Directory permissions restrict access to your account. Keep backups private and never share the state folder. History defaults to 30 days.

<details>
<summary>Which sites does Watchdog contact?</summary>

Subscription requests and GitHub downloads use direct HTTPS. Watchdog checks Google, Cloudflare and Apple through the proxy. It uses ipify to obtain the exit IP and may send that address directly to ipinfo.io for a country lookup. Those services see the requesting IP. Direct network and DNS checks help distinguish a local outage from proxy failure. Speed tests use Cloudflare.

</details>

<details>
<summary>Local access and optional LAN sharing</summary>

By default, all proxy and metrics listeners bind to loopback. Other users on a shared machine can reach loopback ports.

`watchdog share` enables password-protected SOCKS and HTTP on all IPv4 interfaces and prints the password. Use only on trusted networks because client-to-proxy authentication can travel in cleartext. Sharing persists across switches. `watchdog share --rotate` replaces the password. `watchdog share --disable` removes the network listeners.

</details>

## Software updates

Watchdog checks for [signed releases](https://github.com/spacekestrel/watchdog/releases/latest) daily while running. The running proxy keeps its current version until you restart it.

<details>
<summary>Check, install, pause or roll back an update</summary>

The 0.x series is the public beta. Reopen the dashboard to load new interface code. Before activating a newer version, Watchdog checks the Ed25519 signature with its installed public key and tests the staged code, Xray and active configuration. A signed release can change the pinned Xray version. An unavailable feed leaves the installed version in place.

| Command | Purpose |
| --- | --- |
| `watchdog --version` | Show the installed version. |
| `watchdog update --check` | Check the signed feed without installing. |
| `watchdog update` | Install a newer signed release now. |
| `watchdog update --auto off` | Disable daily software updates. Use `on` to re-enable. |
| `watchdog update --rollback` | Restore the previous installed version and pause automatic updates. |

Run `watchdog stop && watchdog start` to apply the installed version when a short interruption is convenient.

</details>

## Troubleshooting and removal

<details>
<summary>What if my first connection fails?</summary>

Check `watchdog providers list` and run `watchdog refresh --dry` to validate the subscription. Retry `watchdog setup` once the feed and network are working. If a port is busy at startup, resolve the conflict before retrying. Watchdog never stops another program to free a port.

</details>

<details>
<summary>How do I uninstall Watchdog?</summary>

Undo any proxy settings you added to your apps. Close the dashboard and run `watchdog uninstall`. Confirm to stop the private processes and delete the managed launcher, matching login entry, installed versions, Xray, credentials, settings and history. The downloaded ZIP and source folder remain yours.

</details>

---

[Testing and release instructions](https://github.com/spacekestrel/watchdog/blob/main/RELEASING.md) · The Watchdog license is undecided. The installer stores Xray's upstream license beside the downloaded executable as `XRAY-LICENSE`.
