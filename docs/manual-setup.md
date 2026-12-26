# Set up Watchdog by hand

[Watchdog](../README.md) · [User guide](guide.md) · [Optional assistant setup](assistants.md)

You need a Linux PC and your own proxy or subscription. You can try the offline demo without a provider. One proxy is enough to get started. Add a second working route for automatic failover. Watchdog provides the local proxy software. You supply the upstream accounts.

**Already installed?** Run `watchdog --version`. For a new proxy on an existing setup, use [Add a provider](#add-another-provider) below. For an older installation, see [software updates](guide.md#software-updates).

## Install Watchdog

Use a regular Linux account. You need Python 3.11+, OpenSSL 3+, `setpriv` from util-linux and CA certificates. Use a UTF-8 terminal for the commands below. The Debian package installs the [GTK dependencies](guide.md#graphical-window) for the graphical window. The quick installer also uses curl and sha256sum. The [quick install command](../README.md#quick-install-for-linux) runs the checks and prints package suggestions if anything is missing. Watchdog never runs those suggestions for you. Make sure your distribution offers the minimum versions.

### Choose a download

- **Ubuntu or Debian** — Choose `watchdog-desktop_all.deb` if your package manager can supply the dependencies. Installation requires administrator approval. Watchdog itself runs under your desktop account.
- **Small ZIP** — Choose `watchdog-desktop.zip` for a per-user install on a supported Linux system. HTTP, HTTPS and SOCKS5 work without extra downloads.
- **Offline ZIP** — Check `uname -m`. Use `watchdog-offline-amd64.zip` for `x86_64` or `watchdog-offline-arm64.zip` for `aarch64`. Copy the file, signature and trusted public key to the target PC. These include the matching Xray archive. The system dependencies above must already be installed. Connecting to a provider still requires network access.
- **Installer script** — Download `install.sh` and its signature for a verified online install without copying the quick command.

### Verify a download

In an empty directory, save the file you chose and its matching `.sig` file from the [same release](https://github.com/spacekestrel/watchdog/releases/latest). Obtain an independently trusted copy of [release.pub](https://raw.githubusercontent.com/spacekestrel/watchdog/main/release.pub). Check its fingerprint against a copy you already trust. A key downloaded alongside the file alone cannot establish its authenticity.

Set `file` to the filename you chose. For example, to check the small ZIP, run both lines below.

```sh
file=watchdog-desktop.zip
openssl pkeyutl -verify -rawin -pubin -inkey release.pub -in "$file" -sigfile "$file.sig"
```

Continue only if OpenSSL reports **Signature Verified Successfully**. On failure, stop and check the key and both downloads.

### Run the installer

**Debian package** — Open the verified `.deb` with your package installer or run `sudo apt install ./watchdog-desktop_all.deb`. Open **Watchdog** from Applications or run `watchdog-desktop`. The package installs the menu and launcher system-wide. Your first launch creates your private copy of Watchdog. Existing accounts keep their settings and update through Watchdog.

**Small or offline ZIP** — In the same terminal with `file` set above, run the following. Both use the same installer. The offline version automatically detects its bundled Xray.

```sh
python3 -IB -m zipfile -e "$file" watchdog-desktop &&
  sh watchdog-desktop/install.sh
```

**Installer script** — Run `sh install.sh --download`. It fetches the latest signed release and verifies it before extraction.

Use `--no-setup` to leave provider setup for later or `sh install.sh --check` to check dependencies alone. The installer creates `~/.local/bin/watchdog` and stores Watchdog in `~/.local/share/watchdog-desktop`. It refuses to overwrite an existing launcher or installation there.

<details>
<summary>From a trusted source checkout or with an offline Xray archive</summary>

From the root of a source checkout you already trust, run `sh install.sh --no-setup`. The same installer works in an extracted, verified release directory.

To include VLESS support in a manual offline install, get the official [Xray release](https://github.com/XTLS/Xray-core/releases/tag/v26.12.22) matching the target CPU and Watchdog’s lock file. The file is `src/xray.lock` in the checkout and `xray.lock` in the installer ZIP. For example, on x86-64 run the following from the checkout or extracted directory.

```sh
sh install.sh --no-setup --xray-zip /path/to/Xray-linux-64.zip
```

The installer checks the archive against the pinned SHA-256 digest. The first connection still needs network access. The home filesystem must support executables, local sockets, file locks and atomic directory exchanges. Watchdog also uses `/proc` and `memfd_create`. Tests cover Ubuntu x86-64 with Python 3.11 and 3.14.

</details>

## Optional Xray for VLESS

HTTP, HTTPS and SOCKS5 use Watchdog’s built-in proxy. Skip this step if those are all you use. The offline bundles also include a verified copy of Xray for VLESS.

In the graphical window, choose **Settings → Services → Install Xray**. In the terminal wizard, when you add your first VLESS subscription or file, choose **I** to download a private copy from the official Xray release and verify its checksum. Choose **U** to enter the path to an existing Xray executable you trust. Press **Enter** to cancel without saving the provider.

For scripted imports, enable VLESS once before you send the subscription or list through stdin. Choose one command below.

| What you have | Command |
| --- | --- |
| Internet access | `watchdog xray install` |
| Xray installed in /usr/local/bin | `watchdog xray use /usr/local/bin/xray` |
| Matching offline archive | `watchdog xray install --zip /path/to/Xray-linux-64.zip` |

`watchdog xray` shows whether Watchdog has a private copy, uses an external executable or has no VLESS support yet. `watchdog status` shows the engine currently carrying traffic.

Watchdog runs the selected executable as your user with its own ports and configuration. It checks the program’s version and tests VLESS settings before accepting it. You are responsible for trusting and updating an external executable. Its service and configuration stay untouched. Changes take effect the next time Watchdog starts a VLESS connection. If you move or remove the executable, select its new location or install a private copy.

## Make your first connection

### In the window

Open **Watchdog** from Applications or run `watchdog gui`. Click **Add proxy**, then choose the input that matches your provider.

- **Proxy or proxy list** accepts pasted addresses and TXT files. Use **Manual entry** for a separate host, port and login. Check **Residential** first if you pay by usage. Click **Test proxies**, choose a working server and select **Save and connect**.
- **Subscription** takes a private HTTPS feed URL. Use **VLESS link or mixed list** for individual VLESS addresses. [Enable Xray](#optional-xray-for-vless), enter a provider name and choose **Save provider**. Open **Servers** and click **Connect** beside a server.

Then [connect your apps](#connect-your-apps) using the addresses in Settings. You can [opt in to GNOME proxy settings](#gnome-proxy-setup) separately.

### In the terminal

Press **Enter** after the script installs Watchdog, or run `~/.local/bin/watchdog setup`. If `~/.local/bin` is on your PATH, `watchdog setup` is the short form.

| What you have | Select | What to enter |
| --- | --- | --- |
| One proxy address | **1** | Paste the address at the hidden prompt. |
| Host, port and optional login | **2** or Enter | Fill out the fields below. |
| A TXT list of proxies | **3** | Enter a local file path. |
| A VLESS subscription | **4** | Paste the private HTTPS subscription URL at the hidden prompt. |

The first four options name your source `main`. Choose **5** for [optional assistant setup](assistants.md). Choose **6** to pick your own public provider name and use the original M/P/F/S prompts. Provider names appear in the dashboard. Use 1–24 lowercase letters, digits or underscores, starting with a letter or digit.

A proxy and subscription can both start with `https://`. Choose **1** for a server you connect to directly and **4** for a link that downloads a list. A single `vless://` link belongs in a TXT file. Bare addresses prompt for a default protocol. [Supported formats and examples](guide.md#providers)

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

Choose **Enter** to connect, **A** to add a backup, or **Q** to save for later. Press **S** to connect with background standby checks off for a single-session plan. Manual tests and failover can still open another session. In Advanced setup you’ll get separate prompts for these choices.

Watchdog checks routes and starts the first working one. It prints the local ports and offers optional startup at login. Press Enter to continue. If you postponed this step, run `watchdog setup` to use the profiles you saved. You can retry or manage saved providers after a connection failure.

## GNOME proxy setup

On a supported GNOME desktop, setup offers to route compatible apps through Watchdog. **Enter leaves GNOME unchanged.** Review the local ports and type `y` only if you want to replace the current proxy. You can also run `watchdog proxy enable` later with Watchdog running. This needs PyGObject for `/usr/bin/python3`, writable GNOME proxy settings and a desktop session. If GNOME proxy authentication is enabled, use per-app settings instead.

- `watchdog proxy status` shows the mode and whether there’s a backup.
- `watchdog proxy restore` restores the previous mode and endpoints, including after `watchdog stop --direct`. Depending on your previous settings, apps may connect directly.
- Watchdog keeps bypass rules, clears the separate FTP proxy and sets HTTP, HTTPS and SOCKS to the local ports. The choice persists across logins. If Watchdog stops, apps may lose access until you start it again or restore your settings.
- If someone edits the managed settings, Watchdog refuses to overwrite them. Review your network settings first. To keep your current choices and discard the saved settings, run `watchdog proxy forget` and type `FORGET`. This also cancels a pending resume after a direct stop.

## Connect your apps

Run `~/.local/bin/watchdog ports`. You’ll see two local addresses. An example with the default ports follows.

```text
SOCKS5   127.0.0.1:10808
HTTP     127.0.0.1:10809
```

**Use the ports your installation prints.** Watchdog selects different ones if the defaults are busy. In the browser or app’s proxy settings, choose one of the following.

- **SOCKS5** — Use host `127.0.0.1` and the printed SOCKS5 port. Enable remote DNS if available.
- **HTTP** — Use host `127.0.0.1` and the printed HTTP port for both HTTP and HTTPS destinations.

Leave local authentication blank. Watchdog handles the upstream login. Your app can keep these settings when Watchdog switches providers. Apps with their own proxy settings may ignore GNOME. Watchdog leaves system routing, DNS policy and the firewall alone.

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
