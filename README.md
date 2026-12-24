# Watchdog Desktop

Watchdog monitors **HTTP, HTTPS, SOCKS5 and VLESS** connections from a Linux terminal dashboard. If a proxy stops passing traffic, Watchdog tests a backup and switches. Your apps keep the same local proxy settings.

Add a single proxy, a residential gateway, a TXT list or a VLESS subscription. You can mix providers. Watchdog sets up Xray for you.

[**Manual setup**](docs/manual-setup.md) · [Download the Linux beta](https://github.com/spacekestrel/watchdog/releases/latest) · [Install with AI](#install-with-ai) · [User guide](docs/guide.md) · [For nerds](#for-nerds)

![Watchdog’s live dashboard with an HTTPS connection in Warsaw and SOCKS5, HTTPS and HTTP backups in three other cities.](docs/overview.png)

*Amber theme with sample data. Press **Q** to close the dashboard. The dog stays on duty.*

> 🐕 “Warsaw went bonk. We’re in Frankfurt now. Go back to sleemp, fren.” — Cheems, 03:17

## Ask Watchdog

After your first connection, run `watchdog ai setup` to connect Codex, Claude Code, Gemini CLI or a local Ollama model. Assistant access is off by default. You can start with read-only access and grant testing, switching and imports separately.

| Ask your assistant | What Watchdog does |
| --- | --- |
| “How was my connection yesterday?” | Reports latency, failed checks, DNS problems and traffic for the previous calendar day. |
| “Check three German proxies without switching.” | Tests up to three unmetered alternatives and checks their exit countries. |
| “Try three alternatives and connect to the fastest.” | Tests speed (up to 64 MiB per server) and verifies the winner again when switching. |
| “Import proxies.txt as residential SOCKS5.” | Tests the local list and saves working entries without switching. |

For imports, put `proxies.txt` in `~/Downloads/Watchdog/` and give the assistant only the filename. Keep credentials out of chat.

With Ollama configured, you can ask directly in the terminal.

```sh
watchdog ai ask "How was my connection yesterday?"
```

[Assistant setup and permissions](docs/assistants.md) · [Manual client configuration](docs/assistants.md#manual-client-setup)

## Install

### Manual setup

1. [Download, verify and install](docs/manual-setup.md#install-watchdog) as your regular Linux user. No sudo, AI account or existing Xray installation required.
2. Run `watchdog`. Give your provider a name and choose what you have. For separate fields, you can jump straight to `watchdog setup --manual`.

| What your provider gave you | Choose |
| --- | --- |
| Host, port and optional login | **M** · Enter each field separately |
| One proxy address | **P** · Paste it into a hidden prompt |
| A list of servers | **F** · Import a TXT file |
| A VLESS subscription | **S** · Enter the private HTTPS feed URL |

Let Watchdog test the connection. Use the local address and port it prints in [your app’s proxy settings](docs/manual-setup.md#connect-your-apps).

**Pay per GB?** Choose Residential mode to skip speed tests, standby checks and bulk scans on those proxies. Active checks and failover still use data.

### Install with AI

<details>
<summary>Copy a setup prompt for your desktop assistant</summary>

```text
Install Watchdog Desktop for my Linux user from https://github.com/spacekestrel/watchdog. Follow docs/manual-setup.md. Check prerequisites and stop if an installation or launcher already exists. Download the latest official ZIP and its matching signature in a fresh directory. Verify the ZIP with OpenSSL using an independently trusted release.pub. Ask me if you need that key. Stop on any verification failure. Run the verified installer with --no-setup as my regular user, then check the version. Leave proxy entry, system settings and assistant permissions to me. Show me how to open Watchdog. Never request or read my proxy credentials.
```

</details>

## Providers

**One proxy** gives you live latency, traffic and connection history. **Two or more** let Watchdog test alternatives and recover automatically. It checks real HTTPS requests, retries failures and checks your local network before switching. Calls and downloads can briefly disconnect.

### Add a proxy in the dashboard

Press **2 → A**. Paste one address or a list, or press **Ctrl+F** for separate fields. **Ctrl+R** toggles Residential mode. Press **Enter** to test, then **S** to save working entries or **Enter** to save and connect.

| I want to… | In the dashboard |
| --- | --- |
| Connect to a particular server | **2** → **/** to search → select it → **Enter** and confirm |
| Compare five alternatives without switching | **H** → **5** → **T** |
| Connect to the fastest of five | **H** → **5** → **Enter** |
| Find out why a connection changed | **3** opens History |
| Change backups, themes or Cheems’ personality | **4** opens Settings |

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
| `watchdog start` / `watchdog stop` | Start or stop both Xray and monitoring. |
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

Only apps configured to use Watchdog send traffic through it. Watchdog stores credentials in private plaintext files. [Read about network checks, storage and sharing](docs/guide.md#privacy-and-network-access).

[Setup and troubleshooting](docs/manual-setup.md) · [Updates and removal](docs/guide.md#software-updates) · [Testing and releases](https://github.com/spacekestrel/watchdog/blob/main/docs/releasing.md)
