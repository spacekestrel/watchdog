# Watchdog Desktop

**Stop babysitting your proxies.**

Point your apps at one local address. Give Watchdog your **HTTP, HTTPS or SOCKS5** proxies. If one stops passing traffic, Watchdog tests a backup and switches. Your browser keeps the same settings.

Bring a single proxy, a residential gateway, a TXT list or a VLESS subscription. Mix providers in one Linux terminal dashboard. Watchdog sets up Xray for you.

[**Manual setup**](docs/manual-setup.md) · [Download the Linux beta](https://github.com/spacekestrel/watchdog/releases/latest) · [Install with AI](#install-with-ai) · [User guide](docs/guide.md)

![Watchdog’s live dashboard with an HTTPS connection in Warsaw and SOCKS5, HTTPS and HTTP backups in three other cities.](docs/overview.png)

*Amber theme with sample data. Press **Q** to close the dashboard. The dog stays on duty.*

> 🐕 “Warsaw went bonk. We’re in Frankfurt now. Go back to sleemp, fren.” — Cheems, 03:17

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

Speed tests can download up to 64 MiB per server. [Compare servers and manage providers](docs/guide.md#compare-servers).

## Ask Watchdog

“Check three German proxies without switching.” “What happened yesterday?” “Import my residential list and keep the working ones.”

Assistant access is off by default. Run `watchdog ai setup` to choose tools and permissions, or [configure a client manually](docs/assistants.md#manual-client-setup). Keep credentials out of chat.

## Privacy and network access

Only apps configured to use Watchdog send traffic through it. Watchdog stores credentials in private plaintext files. [Read about network checks, storage and sharing](docs/guide.md#privacy-and-network-access).

[Setup and troubleshooting](docs/manual-setup.md) · [Updates and removal](docs/guide.md#software-updates) · [Testing and releases](https://github.com/spacekestrel/watchdog/blob/main/docs/releasing.md)
