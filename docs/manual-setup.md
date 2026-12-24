# Set up Watchdog by hand

[Watchdog Desktop](../README.md) · [User guide](guide.md) · [Optional assistant setup](assistants.md)

You need a Linux desktop, a terminal and a proxy or subscription you already have. One proxy is enough to get started. Add a second working route for automatic failover. Watchdog provides the local proxy software. You supply the upstream accounts.

**Already installed?** Run `watchdog --version`. For a new proxy on an existing setup, use [Add a provider](#add-another-provider) below. For an older installation, see [software updates](guide.md#software-updates).

## Install Watchdog

Use your regular account. Watchdog needs Python 3.11 or newer, OpenSSL 3 or newer, `setpriv` from util-linux, CA certificates and a UTF-8 terminal. The installer downloads and checks its own copy of Xray. There’s no need to set up a separate Xray service, install Python packages or enable AI.

```sh
python3 --version
openssl version
command -v setpriv
```

### From the signed release

1. Open a new, empty directory. Save [watchdog-desktop.zip](https://github.com/spacekestrel/watchdog/releases/latest/download/watchdog-desktop.zip) and [watchdog-desktop.zip.sig](https://github.com/spacekestrel/watchdog/releases/latest/download/watchdog-desktop.zip.sig) from the **same release** there.
2. Obtain an independently trusted copy of the [Watchdog public key](https://raw.githubusercontent.com/spacekestrel/watchdog/main/release.pub) as `release.pub`. Check its fingerprint against a copy you already trust. A key taken only from the downloaded ZIP cannot establish that ZIP’s authenticity.
3. In that directory, verify the signature before extracting anything.

```sh
openssl pkeyutl -verify -rawin -pubin -inkey release.pub \
  -in watchdog-desktop.zip -sigfile watchdog-desktop.zip.sig
```

Continue only if OpenSSL reports **Signature Verified Successfully**. If verification fails, stop and check the key and both downloads.

```sh
python3 -I -m zipfile -e watchdog-desktop.zip watchdog-desktop &&
  sh watchdog-desktop/install.sh --no-setup
```

`--no-setup` lets you start the wizard yourself. The installer creates `~/.local/bin/watchdog` and stores Watchdog in `~/.local/share/watchdog-desktop`. It refuses to overwrite a launcher or installation already there.

<details>
<summary>From a trusted source checkout or with an offline Xray archive</summary>

From the root of a source checkout you already trust, run `sh install.sh --no-setup`. The same installer works in an extracted, verified release directory.

For an offline install, get the official [Xray release](https://github.com/XTLS/Xray-core/releases/tag/v26.12.22) matching the target CPU and Watchdog’s lock file. The file is `src/xray.lock` in the checkout and `xray.lock` in the installer ZIP. For example, on x86-64 run the following from the checkout or extracted directory.

```sh
sh install.sh --no-setup --xray-zip /path/to/Xray-linux-64.zip
```

The installer checks the archive against the pinned SHA-256 digest. The first connection still needs network access. The home filesystem must support executables, local sockets, file locks and atomic directory exchanges. Watchdog also uses `/proc` and `memfd_create`. Tests cover Ubuntu x86-64 with Python 3.11 and 3.14.

</details>

## Make your first connection

Run the launcher directly. If `~/.local/bin` is already on your PATH, `watchdog` is the short form of the same command.

```sh
~/.local/bin/watchdog
```

Enter a short, public provider name such as `home`. It will appear in the dashboard. Use 1–24 lowercase letters, digits or underscores, starting with a letter or digit. Keep login details out of the name.

| What you have | Select | What to enter |
| --- | --- | --- |
| Host, port and optional login | **M** or Enter | Fill out the fields below. |
| A proxy URL | **P** | Leave the protocol blank for a full URL, then paste at the hidden prompt. |
| A TXT list | **F** | Choose a protocol for bare addresses, then enter the local path. |
| A VLESS subscription | **S** | Paste the private HTTPS subscription URL at the hidden prompt. |

An HTTPS proxy and a subscription feed can both start with `https://`. Choose **P** for a server you connect to directly and **S** for a link that downloads a list. A single `vless://` link belongs in a TXT file. See [supported formats and examples](guide.md#providers).

### Manual proxy fields

You can open these fields directly with `~/.local/bin/watchdog setup --manual`.

| Prompt | Example | What it means |
| --- | --- | --- |
| Protocol | `2` | Choose **1** for HTTP CONNECT, **2** for HTTPS or **3** for SOCKS5. Match your provider’s instructions. |
| Host or IP | `gateway.example` | Only the hostname or IP. Enter the port separately. |
| Port | `8443` | Use the provider’s port, between 1 and 65535. |
| Username | Leave blank for IP authentication | A blank username skips the password prompt. |
| Password | Your provider password | Type the original characters, including `@`, `%` or `:`. |
| Residential or pay per GB? | `y` for metered plans | Skips speed downloads, routine standby checks and bulk scans on those profiles. |

The example host is fictional. Host, username and password input stays hidden, even when pasting. Press Enter after each field. Use **Ctrl+C** during entry to cancel before saving.

Residential is a billing and routing arrangement. Pick the actual HTTP, HTTPS or SOCKS5 protocol your provider supplies. Watchdog does not control how often the provider changes your exit IP. Connecting, active monitoring, manual checks and failover still use data.

### Start monitoring

Add a backup now or later. If your plan allows only one simultaneous connection, answer **yes** to disable standby checks. Testing and recovery may still open another session.

Choose **Start Watchdog now** to check routes and start the first working one. Watchdog shows the local proxy ports and offers optional startup at login. Press Enter to continue. If you postponed this step, run `watchdog setup` to use the profiles you saved.

## Connect your apps

Run `~/.local/bin/watchdog ports`. You’ll see two local addresses. An example with the default ports follows.

```text
SOCKS5   127.0.0.1:10808
HTTP     127.0.0.1:10809
```

**Use the ports your installation prints.** Watchdog selects different ones if the defaults are busy. In the browser or app’s proxy settings, choose one of the following.

- **SOCKS5** — Use host `127.0.0.1` and the printed SOCKS5 port. Enable remote DNS if available.
- **HTTP** — Use host `127.0.0.1` and the printed HTTP port for both HTTP and HTTPS destinations.

Leave local authentication blank. Watchdog handles the upstream login. Your app can keep these settings when Watchdog switches providers. Only configured apps use the proxy. This leaves system routing, DNS policy and the firewall alone.

Run `watchdog status`, open a page in the configured app and look for traffic on **Overview**. Press **Q** to close the dashboard while monitoring continues. Use `watchdog stop` to stop both local services. Revert your app’s proxy setting if you want to connect directly while Watchdog is stopped.

## Add another provider

```sh
watchdog providers add backup --manual
watchdog providers list
```

Open `watchdog`, press **2**, select the new route and press **Enter** to connect. For a quick import without a named provider, press **2 → A**. See [dashboard imports](guide.md#add-a-proxy-in-the-dashboard) for the differences.

## If you get stuck

| Symptom | Next step |
| --- | --- |
| `watchdog` isn’t found or opens something else | Use `~/.local/bin/watchdog`. Check `command -v watchdog` before changing your PATH. |
| The prompt looks frozen | Hidden fields show no characters. Type or paste once and press Enter. |
| No route passes | Run `watchdog providers list`. Check the proxy protocol, port, login and any provider IP allowlist. For HTTPS use the hostname on the certificate. |
| You saved the wrong details | Run `watchdog providers replace home --manual` using your provider name, then `watchdog setup`. An already active profile stays pinned until you switch away. |
| Watchdog is connected but the app cannot load a page | Recheck `watchdog ports` and the app’s proxy type. Run `watchdog doctor` to check local health. |
| A local port is busy | Resolve the conflict first. Watchdog leaves the other process alone. |

Watchdog stores credentials in private plaintext files. Read [privacy and network access](guide.md#privacy-and-network-access) before sharing reports, backups or your proxy with anyone.
