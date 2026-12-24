# Watchdog Desktop

**Watchdog manages your proxies and automatically switches when one stops working.**

Add your proxies or subscription, choose a server and let Watchdog handle the rest. If your connection breaks, Watchdog finds a working alternative and reconnects you in the background.

Want a faster server? A different country? Let Watchdog test your options and connect you to the best one.

Supports **HTTP, HTTPS, SOCKS5 and VLESS**. Regular proxies work out of the box. Only VLESS needs [Xray](docs/manual-setup.md#optional-xray-for-vless).

[**Install**](#install) · [All downloads](https://github.com/spacekestrel/watchdog/releases/latest) · [Optional AI setup](#optional-ai-setup) · [User guide](docs/guide.md) · [For nerds](#for-nerds)

![Watchdog’s live dashboard with an HTTPS connection in Warsaw and SOCKS5, HTTPS and HTTP backups in three other cities.](docs/overview.png)

*Amber theme with sample data. Press **Q** to close the dashboard. The dog stays on duty.*

> 🐕 “Warsaw went bonk. We’re in Frankfurt now. Go back to sleemp, fren.” — Cheems, 03:17

## Install

> **Source preview** · The built-in proxy is in this checkout. The published 0.4.1 downloads still use Xray for every protocol.

### Quick install for Linux

Copy the whole block into a terminal as your regular user. It checks the installer against the hash below, verifies the signed Watchdog release and installs it for your account. No sudo or existing Xray installation required.

```sh
(
  set -e
  f=$(mktemp)
  trap 'rm -f -- "$f"' EXIT
  curl -qfsSL --proto '=https' --proto-redir '=https' -o "$f" \
    https://github.com/spacekestrel/watchdog/releases/download/v0.4.1/install.sh
  echo "01e0f17c72dc9b371d239bcacd5808ccc264a691c6e56298ec4c1548c996d609  $f" | sha256sum -c -
  sh "$f" --download
)
```

This shortcut trusts the command you copied. For an independent check, [verify the download with a trusted public key](docs/manual-setup.md#verify-a-download). The installer checks dependencies and leaves existing installations alone.

### Other ways to install

| If you prefer… | Download |
| --- | --- |
| A package installer on Ubuntu or Debian | [Watchdog Desktop .deb](https://github.com/spacekestrel/watchdog/releases/latest/download/watchdog-desktop_all.deb) · Open **Watchdog Desktop** after installation. |
| Installing without a GitHub connection on the target PC | Offline ZIP with Xray for [x86-64](https://github.com/spacekestrel/watchdog/releases/latest/download/watchdog-offline-amd64.zip) or [ARM64](https://github.com/spacekestrel/watchdog/releases/latest/download/watchdog-offline-arm64.zip) |
| The small installer or a source checkout | [Manual setup](docs/manual-setup.md#install-watchdog) |

Get the matching `.sig` files on the [release page](https://github.com/spacekestrel/watchdog/releases/latest). [Installation instructions and requirements](docs/manual-setup.md)

### Open Watchdog

**Installed the `.deb`?** Open **Watchdog Desktop** from Applications once to finish installation.

Run this to open the dashboard. The first time, Watchdog guides you through connecting a proxy.

```sh
watchdog
```

To resume setup or add another provider, run the setup wizard directly.

```sh
watchdog setup
```

Use `watchdog setup --manual` to enter the host, port and login separately. Run `watchdog status` to check your connection.

If your shell can’t find `watchdog`, use `~/.local/bin/watchdog` in its place.

### First connection

| What your provider gave you | Choose |
| --- | --- |
| One proxy address | **1** · Paste at the hidden prompt |
| Host, port and optional login | **2** · Enter each field separately |
| A list of servers | **3** · Import a TXT file |
| A VLESS subscription | **4** · Enter the private HTTPS feed URL |

For VLESS, the wizard offers to install a verified copy of Xray or use an executable you already trust. You can mix VLESS and regular proxies in the same backup list. Your apps keep using the same local address.

Choose **5** for [optional AI setup](#optional-ai-setup) or **6** to name providers and add backups. Let Watchdog test the connection. On GNOME, you can opt in to [desktop proxy setup](docs/manual-setup.md#gnome-proxy-setup). Otherwise, use the local address and port it prints in [your app’s proxy settings](docs/manual-setup.md#connect-your-apps).

**Pay per GB?** Choose Residential mode to skip speed tests, standby checks and bulk scans on those proxies. Active checks and failover still use data.

### Optional AI setup

Watchdog works without AI. You can connect **your own assistant** such as Codex, Claude Code, Gemini CLI or a local Ollama model. Watchdog doesn’t include a model or AI credits. Your provider may charge for usage.

Run this in your terminal to choose an assistant and its permissions.

```sh
watchdog ai setup
```

Access is off by default. You can start with read-only reports and grant permission to test, switch or import proxies separately. Keep passwords and subscription links out of chat.

[Example requests and permissions](docs/assistants.md) · [Manual client setup](docs/assistants.md#manual-client-setup)

<details>
<summary>Use an existing assistant to install Watchdog</summary>

```text
Install Watchdog Desktop for my user account from https://github.com/spacekestrel/watchdog. Follow docs/manual-setup.md. Check prerequisites and stop if an installation or launcher already exists. Download the latest official ZIP and its matching signature in a fresh directory. Verify the ZIP with OpenSSL using an independently trusted release.pub. Ask me if you need that key. Stop on any verification failure. Run the verified installer with --no-setup as my regular user, then check the version. Leave proxy entry, system settings and assistant permissions to me. Show me how to open Watchdog. Never request or read my proxy credentials.
```

</details>

## Providers

Add a single proxy, a residential gateway, a TXT list or a VLESS subscription. **One proxy** is enough to connect and track latency, traffic and connection history. **Two or more** let Watchdog switch automatically if one fails.

Watchdog sends HTTPS requests through the active proxy. If they fail, it retries and checks your local network before switching. Calls and downloads can briefly disconnect.

### Add a proxy in the dashboard

Press **2 → A**. Paste one address or a list, or press **Ctrl+F** for separate fields. **Ctrl+R** toggles Residential mode. Press **Enter** to test, then **S** to save working entries or **Enter** to save and connect.

| I want to… | In the dashboard |
| --- | --- |
| Connect to a particular server | **2** → **/** to search → select it → **Enter** and confirm |
| Compare five alternatives without switching | **H** → **5** → **T** |
| Connect to the fastest of five | **H** → **5** → **Enter** |
| Find out why a connection changed | **3** opens History |
| Change backups, themes or Cheems’ personality | **4** opens Settings |
| Pick a [launcher icon](docs/guide.md#application-menu) | **4** → **I** → **←** or **→** to switch and save |

[Compare servers](docs/guide.md#compare-servers) · [Provider formats and refresh rules](docs/guide.md#providers)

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

Only apps using the local proxy directly or through desktop settings send traffic through Watchdog. Watchdog stores credentials in private plaintext files. [Read about network checks, storage and sharing](docs/guide.md#privacy-and-network-access).

[Setup and troubleshooting](docs/manual-setup.md) · [Updates and removal](docs/guide.md#software-updates) · [Testing and releases](https://github.com/spacekestrel/watchdog/blob/main/docs/releasing.md)

## License

Watchdog Desktop’s source code is available under the [Mozilla Public License 2.0](LICENSE).
You can use it commercially. If you distribute a modified version, share the source of the covered files, including your changes, with the people who receive it.

See the [licensing notes](NOTICE.md) for the Cheems illustration, project name and Xray.
