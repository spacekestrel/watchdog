<p align="center">
  <img src="docs/night-shift.svg" alt="Watchdog" width="82" height="82">
</p>

<h1 align="center">Stop babysitting your proxies.</h1>

<p align="center">
  <strong>Watchdog is a free app for managing, testing and switching between your own proxies.</strong>
</p>

<p align="center">
  Bring your proxy addresses, lists or subscriptions from your existing providers. Watchdog helps you find the fastest servers, track reliability, switch locations and automatically recover from connection failures.
</p>

<p align="center">
  Set up your apps once. Watchdog handles the rest, even with the window closed.
</p>

<p align="center">
  <strong>HTTP &nbsp;·&nbsp; HTTPS &nbsp;·&nbsp; SOCKS5 &nbsp;·&nbsp; VLESS &nbsp;·&nbsp; Residential proxies</strong>
</p>

<p align="center">
  <a href="https://github.com/spacekestrel/watchdog/releases/latest/download/watchdog-desktop_all.deb"><strong>Download for Ubuntu / Debian</strong></a> &nbsp;·&nbsp;
  <a href="#install">Other installs</a> &nbsp;·&nbsp;
  <a href="#watchdog-smol">Chrome &amp; Firefox</a> &nbsp;·&nbsp;
  <a href="docs/guide.md">Guide</a> &nbsp;·&nbsp;
  <a href="#for-nerds">For nerds</a>
</p>

![Watchdog's offline demo shows Warsaw stop responding and Frankfurt take over automatically.](docs/failover.gif)

> 🐕 “Warsaw went bonk. We’re in Frankfurt now. Go back to sleemp.” — Cheems, 03:17

**Try it yourself.** Run `watchdog gui --demo` and click **DEMO → Simulate**. The window uses sample servers and speeds up the outage so you can see the switch. [Still image](docs/window.png) · [How failover works](docs/guide.md#how-failover-works)

## Install

**Ubuntu or Debian** · [Download the .deb](https://github.com/spacekestrel/watchdog/releases/latest/download/watchdog-desktop_all.deb), open it with your package installer, then launch **Watchdog** from Applications. It includes the graphical window and terminal dashboard.

**Other Linux distributions** · [Small ZIP](https://github.com/spacekestrel/watchdog/releases/latest/download/watchdog-desktop.zip) · [Manual setup](docs/manual-setup.md#install-watchdog) · [GTK requirements](docs/guide.md#graphical-window)

**Offline with Xray** · [x86-64](https://github.com/spacekestrel/watchdog/releases/latest/download/watchdog-offline-amd64.zip) · [ARM64](https://github.com/spacekestrel/watchdog/releases/latest/download/watchdog-offline-arm64.zip)

[Linux downloads and signatures](https://github.com/spacekestrel/watchdog/releases/latest) · [Verify a download](docs/manual-setup.md#verify-a-download) · [Upgrading from 0.4.1](docs/guide.md#software-updates)

**Chrome or Firefox** · [Watchdog Smol](#watchdog-smol) works with your own proxies or follows Watchdog Desktop. For backup groups, [build Smol from source](smol/README.md#build-from-source).

<details>
<summary><strong>Install from a terminal</strong> · Linux, Python 3.11+, no sudo</summary>

### Quick install for Linux

Run the whole block as your regular user. It checks the installer against the hash below and verifies the signed release before installing it for your account. The terminal dashboard works without GTK. [Add the graphical dependencies](docs/guide.md#graphical-window) to use the window.

```sh
(
  set -e
  f=$(mktemp)
  trap 'rm -f -- "$f"' EXIT
  curl -qfsSL --proto '=https' --proto-redir '=https' -o "$f" \
    https://github.com/spacekestrel/watchdog/releases/download/v0.5.0/install.sh
  echo "f2a8a2c3eb00018e6cfa114c2f933e4d19df8169a924e5cf33b6f7b2bff571c5  $f" | sha256sum -c -
  sh "$f" --download
)
```

This shortcut trusts the command you copied. You can also [verify a download with an independently trusted key](docs/manual-setup.md#verify-a-download). The installer leaves existing installations alone.

</details>

### Open Watchdog

| I want to… | Command |
| --- | --- |
| Open the window | `watchdog gui` |
| Try a simulated outage, no account needed | `watchdog gui --demo` |
| Open the terminal dashboard | `watchdog` |
| Run the setup wizard | `watchdog setup` |
| Enter the host, port and login separately | `watchdog setup --manual` |

If your shell can’t find `watchdog`, use `~/.local/bin/watchdog` instead.

### Optional AI setup

Watchdog works on its own. Run `watchdog ai setup` to connect **your own** Codex, Claude Code, Gemini CLI or local Ollama model. Watchdog includes no model or AI credits. Your provider may charge for usage.

Assistant access starts off. You can allow read-only reports and grant permission to test, switch or import separately. Keep passwords and subscription links out of chat.

[Examples and permissions](docs/assistants.md) · [Manual client setup](docs/assistants.md#manual-client-setup)

<details>
<summary>Use an existing assistant to install Watchdog</summary>

```text
Install Watchdog for my user account from https://github.com/spacekestrel/watchdog. Follow docs/manual-setup.md. Check prerequisites and stop if an installation or launcher already exists. Download the latest official ZIP and its matching signature in a fresh directory. Verify the ZIP with OpenSSL using an independently trusted release.pub. Ask me if you need that key. Stop on any verification failure. Run the verified installer with --no-setup as my regular user, then check the version. Leave proxy entry, system settings and assistant permissions to me. Show me how to open Watchdog. Never request or read my proxy credentials.
```

</details>

## Your first connection

1. **Bring your own proxy.** Click **Add proxy** to paste an address, enter the details separately or load a TXT file. For a VLESS link or subscription, enable [Xray](docs/manual-setup.md#optional-xray-for-vless) in **Settings → Services** first.
2. **Pick a server.** For regular proxies, click **Test proxies → Save and connect**. For a subscription, choose **Save provider**, then **Connect** on the Servers tab. One working server gets you online. Add a second for automatic switching.
3. **Connect your apps.** Copy the SOCKS5 or HTTP address from **Settings → Local addresses** into [your app’s proxy settings](docs/manual-setup.md#connect-your-apps). You can also [enable the GNOME proxy](docs/manual-setup.md#gnome-proxy-setup) for compatible apps.

Only apps using those settings send traffic through Watchdog. When it changes servers, the local address stays the same. Active calls and downloads may briefly reconnect.

## Pick a server or let Watchdog choose

| What you want | Where to go |
| --- | --- |
| Switch to a specific server | **Servers** → search by name or country → **Connect** |
| Find the fastest of five backups | **Hop** → set the count to 5 → **Test and connect** |
| Compare speeds and stay connected | **Benchmark** → **Test only** |
| See what changed overnight | **History** → choose a day, week or month |
| Open the window from the top bar | **Settings → Desktop → Show tray icon** on an AppIndicator desktop |

<details>
<summary><strong>Watch a hop</strong> · Compare two alternatives and connect to the faster one</summary>

![The Hop dialog lets you choose how many servers to test. Two sample servers compete and Frankfurt wins.](docs/hop.gif)

Set **Exit country** to a two-letter code such as `DE` to require a verified match. A speed test can use up to 64 MiB per server. [Comparing servers](docs/guide.md#compare-servers)

</details>

<details>
<summary><strong>Import a residential list</strong> · Test addresses and save only the ones that work</summary>

![Two example proxies are pasted into Add proxy, tested with Residential enabled and saved without switching.](docs/import.gif)

Pay per GB? Check **Residential** before testing. Watchdog skips speed samples, background standby checks and bulk scans for those proxies. Connection tests, active health checks and failover still use data.

Drop a TXT file on **Servers** to import a snapshot. A VLESS subscription refreshes automatically. [Formats and refresh rules](docs/guide.md#providers)

</details>

## Choose your watchdog

![Night Shift types faster as traffic increases, reacts to a dropped connection and puts on sunglasses after recovery.](docs/night-shift.gif)

The upper stream shows downloads. The lower one shows uploads. Cheems types faster as traffic picks up and naps when it goes quiet.

Under **Settings → Preferences → Personality**, choose **Cheems** for the default dog, **Professional** for just the portals, or **Unhinged** for panic typing and a few choice words about packet loss.

## Prefer the terminal?

Run `watchdog`. Both dashboards share the same servers, settings and history. Press **Q** to close the terminal dashboard. The dog stays on duty.

![Watchdog's Amber terminal dashboard showing the same Warsaw connection and three backups.](docs/overview.png)

**2 → A** adds proxies. **H** opens Hop. **3** shows History. **4** opens Settings. Press **?** for help or browse the [keyboard shortcuts](docs/guide.md#everyday-controls).

## Watchdog Smol

**Give a site its own proxy, or let your browser follow Watchdog Desktop.** Smol works in Chrome and Firefox. Paste your provider’s list, drop a TXT or CSV file, or enter one address. Smol recognizes common formats and shows you the results before saving.

<p align="center">
  <img src="docs/smol-home.png" width="31%" alt="Smol in Chrome showing the current proxy, Hop, Backup servers and Proxy IP.">
  <img src="docs/smol-active-group.png" width="31%" alt="The Proxies list with a switch beside the active Streaming group.">
  <img src="docs/smol-groups.png" width="31%" alt="Creating a Watchdog Desktop group in Firefox with Germany and Poland.">
</p>

**Smol 0.2.0 is available [from source on main](smol/README.md#build-from-source).** The screenshots show this build. The packaged Smol 0.1.0 and Watchdog Desktop 0.5.0 downloads predate groups.

### Choose your backups

Suppose you have 31 servers but only want to use Germany and Poland for work. Put those two in a Watchdog Desktop group. If Germany goes offline, Watchdog Desktop tries Poland. If both fail, it waits and retries within the group.

| Where you want the group to work | What to choose |
| --- | --- |
| One website or just your browser | [Browser groups](smol/README.md#browser-groups) use your own HTTP, HTTPS or SOCKS5 proxies. Assign different groups to different sites. They work without Watchdog Desktop. |
| Every app following Watchdog Desktop | [Watchdog Desktop groups](smol/README.md#watchdog-desktop-groups) can include servers from VLESS subscriptions. One group can be active at a time. It stays active after you close the browser. |

1. Open **Proxies → New group** and add at least two servers. Choose **Lowest ping** to rank them by measured delay or **My order** to set the priority yourself. **Save** creates the group without switching servers.
2. Click a group name to see its servers and order. Turn off an active Watchdog Desktop group before editing it. **Save** and **Cancel** appear when you make a change. To delete a group, open **•••** and choose **Delete group**. Your servers stay in the list.
3. For a browser group, click **Use for…** and choose where it applies. For a Watchdog Desktop group, use the switch beside its name. Turning it off keeps the current server and restores normal backups.

Open **Backup servers** on the home screen to see the current server and which backups come next. If automatic switching is paused, you can resume it here.

Shared groups need [Watchdog Desktop and the bridge from the same checkout](smol/README.md#enable-shared-groups), shared controls and **Auto-switch**. Metered proxies stay out of groups.

### More browser controls

Pause or resume Smol with one click. Pausing restores your browser’s usual settings and keeps your rules. Watchdog Desktop keeps running.

- **Hop** searches your browser proxies and linked servers by country, name, port or ID. Under **Watchdog Desktop servers**, choose a server or **Test & switch**. Smol shows how much data the speed test could use before you start.
- Open **Settings → How Firefox connects** or **Settings → How Chrome connects** to choose your default. **Follow Watchdog Desktop** keeps your browser on the same server as Watchdog Desktop, even when it switches. **Connect directly** skips the proxy. You can also pick a saved browser proxy. Website and temporary rules still apply.
- In **Website rules**, check which saved rule matches a link before visiting it. Right-click a page to use or skip a proxy for that site.
- **Activity** shows recent switches, checks and errors without logging site addresses. **Proxy IP** checks your first-choice proxy on request.
- **Import & export** lets you copy proxy addresses without logins or transfer browser groups and rules. [Privacy and permissions](smol/PRIVACY.md)

[Build and install Smol 0.2.0](smol/README.md#build-from-source) · [Connect to Watchdog Desktop](smol/README.md#companion) · [Test the build](smol/TESTING.md)

<details>
<summary><strong>Prefer a packaged download?</strong> Smol 0.1.0 public beta</summary>

This version supports browser proxies, site rules, list backups and Companion mode. For groups, use the source build above.

[Chrome ZIP](https://github.com/spacekestrel/watchdog/releases/download/smol-v0.1.0/watchdog-smol-chrome.zip) · [Firefox ZIP](https://github.com/spacekestrel/watchdog/releases/download/smol-v0.1.0/watchdog-smol-firefox.zip) · [Both browsers and Linux helpers](https://github.com/spacekestrel/watchdog/releases/download/smol-v0.1.0/Watchdog-Smol-0.1.0.zip)

[Setup guide for 0.1.0](https://github.com/spacekestrel/watchdog/blob/smol-v0.1.0/smol/README.md) · [Release notes](https://github.com/spacekestrel/watchdog/releases/tag/smol-v0.1.0)

</details>

## For nerds

To compare servers from the terminal, replace `3` with the number of alternatives you want to try.

| Command | What happens |
| --- | --- |
| `watchdog rank --stable` | Rank servers using past results, favoring reliability. |
| `watchdog hop --best 3 --dry` | List up to three candidates without contacting them. |
| `watchdog hop --best 3 --preview` | Benchmark up to three alternatives and **keep the current connection**. |
| `watchdog hop --best 3` | Run a fresh benchmark and **switch** to the fastest passing server. |
| `watchdog hop --country DE` | **Switch** to the first working alternative with a verified German exit. |
| `watchdog jump --list` | Show available names and filenames. |
| `watchdog jump "Frankfurt"` | Test and **switch** to a specific server. Use a unique name from the list. |

You can combine flags. `watchdog hop --best 3 --country DE` picks the fastest verified German exit in the sample. `--best` skips metered proxies. Speed tests can use up to 64 MiB per candidate, even in preview mode.

<details>
<summary>Monitoring, providers and service commands</summary>

| Command | Purpose |
| --- | --- |
| `watchdog status` | Show the active connection and the last 24 hours. |
| `watchdog ports` | Find the local SOCKS5 and HTTP addresses for your apps. |
| `watchdog standby` | List recently verified backups. |
| `watchdog stats --7d` | Review weekly reliability and see traffic broken down by profile. |
| `watchdog history -n 10` | Show up to ten recent events from the past day. |
| `watchdog logs -f` | Follow events live. Press Ctrl+C to stop following. |
| `watchdog doctor` | Check services, settings, counters and history storage. |
| `watchdog report` | Print diagnostics and totals without server names or provider links. |
| `watchdog providers add home --manual` | Add a named proxy with hidden host and login fields. |
| `watchdog providers add pool --file proxies.txt` | Import a snapshot of a TXT list. |
| `watchdog refresh --dry` | Fetch and validate subscription changes without applying them. |
| `watchdog update --check` | Check for a signed software update without installing it. |
| `watchdog settings --edit` | Edit TOML settings and validate them before saving. |
| `watchdog ai status` / `watchdog ai disable` | Review or revoke assistant access. |
| `watchdog start` / `watchdog stop` | Start or stop the local proxy and monitoring. |
| `watchdog xray` | Check whether VLESS support is available. |
| `watchdog xray install` / `watchdog xray use PATH` | Install a verified copy or select a trusted Xray executable. |
| `watchdog help --all` | Browse the full command list. |

</details>

<details>
<summary>JSON for scripts and status bars</summary>

`status`, `rank`, `history` and `doctor` accept `--json` even with assistant access off. These read-only views omit credentials, hostnames, server labels and exit IPs. The examples below use `jq`.

```sh
watchdog status --json | jq '{state, country, latency_ms, standby}'
watchdog rank --json | jq '.servers[:3][] | {country, transport, score, mbps}'
watchdog history --json --period yesterday | jq '{checks, failed, dns_samples, median_ms}'
watchdog doctor --json | jq '.issues'
```

History defaults to the last 24 hours. `yesterday` runs from midnight to midnight in local time. A `null` latency or speed means there was no measurement.

</details>

<details>
<summary>How health checks, ranking and failover work</summary>

- **Health checks.** Every 30 seconds by default, Watchdog sends three HTTPS requests in parallel through the active proxy. Two expected responses count as a pass. The dashboard latency is the time to the second successful response.
- **Failover.** Watchdog retries a failed check after five seconds by default. If that fails too, it checks local connectivity and DNS before trying another proxy. It verifies the new route after switching and tries to restore the previous route if verification fails.
- **Ranking.** The default score favors successful checks. It also accounts for latency, jitter, speed and session length. Recent results carry more weight. Speed samples expire after 24 hours.
- **Standby.** By default, Watchdog keeps up to three verified backups, preferring different hosts and then different transports. Metered profiles stay out of this pool.

</details>

## Privacy and network access

Only apps using the local proxy directly or through system proxy settings send traffic through Watchdog. Watchdog stores credentials in private plaintext files. [Read about network checks, storage and sharing](docs/guide.md#privacy-and-network-access).

[Setup and troubleshooting](docs/manual-setup.md) · [Updates and removal](docs/guide.md#software-updates) · [Testing and releases](https://github.com/spacekestrel/watchdog/blob/main/docs/releasing.md)

## License

Watchdog’s source code is available under the [Mozilla Public License 2.0](LICENSE).
If you distribute a modified version, share the source of the covered files, including your changes, with the people who receive it.

See the [licensing notes](NOTICE.md) for the artwork, project name and Xray.
