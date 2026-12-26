# Watchdog user guide

[Manual setup](manual-setup.md) · [Providers](#providers) · [Privacy](#privacy-and-network-access) · [Updates](#software-updates) · [Assistant controls](assistants.md)

## How failover works

Imagine your browser uses Watchdog’s local SOCKS5 port. The active proxy is an HTTPS server in Warsaw. You also have a SOCKS5 proxy in Frankfurt from another provider.

By default, Watchdog checks three HTTPS sites through the active route every 30 seconds. If fewer than two respond as expected, it retries and checks for a local network or DNS problem. When the problem appears to be the proxy, Watchdog tests alternatives before switching. In this example it can move you to Frankfurt without changing your browser settings.

Watchdog checks the new route again after switching and tries to restore the previous configuration if verification fails. Active calls and downloads can briefly disconnect. If all your routes use one provider, a provider-wide outage can affect every backup.

## Graphical window

Open **Watchdog** from Applications or run `watchdog gui`. The GTK 4 window and terminal dashboard share the same engine, settings and history. Starting in 0.5.0 the standalone downloads include both interfaces. The terminal and background service work without GTK. The separate Snap build is terminal-only.

![Watchdog showing connection status, live charts and three standby servers.](window.png)

On Ubuntu and Debian, install the graphical dependencies if they are missing.

```sh
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-rsvg-2.0 librsvg2-common fonts-noto-color-emoji
```

The Debian package requests these dependencies automatically. The optional tray also needs a desktop that displays AppIndicators and one of `gir1.2-ayatanaappindicator3-0.1` or `gir1.2-appindicator3-0.1`. On GNOME, enable an AppIndicator extension if the icon is missing.

From a source checkout, run `/usr/bin/python3 -IB src/watchdog gui --demo`. With this build installed, run `watchdog gui --demo` for the same offline preview or `watchdog gui` for your actual profile. Use the system Python with the GTK bindings. The preview uses sample data, keeps changes in memory and accepts no credentials. Click **DEMO** to watch a simulated connection fail and recover.

- **Overview** shows the active server, session time, latency, traffic and verified backups. Hover over the charts for readings. Click the local address to copy it. Closing the window keeps the proxy running. **Disconnect** stops the proxy and monitor. Apps configured for it lose connectivity until you reconnect.
- **Hop** tests the number of alternatives you choose. Enter a two-letter code such as `DE` to require a verified exit in that country. **Test and connect** switches to the fastest passing route. **Benchmark** and **Test only** leave the selection unchanged. Tests can use up to 64 MiB per candidate and skip metered routes.
- **Auto-switch** is on by default. Turning it off pauses replacement after a failed health check, including after closing the window. Health checks, restarts of the current route and enforcement of blocked countries continue. Manual switching still works. Turn it back on here. `watchdog status` also reports a pause.
- **Servers** lets you search, sort and connect to a specific server. Use **Add proxy** to paste addresses, enter separate fields or load a UTF-8 TXT list up to 4 MiB. You can also drop the file on this tab. Review the results before saving working proxies. Check **Residential** before testing metered addresses. For VLESS, install Xray under **Settings** first, then add a link, mixed list or HTTPS subscription.
- **History** shows switches, recoveries and transfer totals for the last day, week or month. Choose **All events** for individual checks.
- **Settings** includes ranking, standby size, country preferences, notifications, personality, providers, login startup, proxy addresses and diagnostics. Choose **Professional** for plain status messages.
- **Settings → Desktop → Show tray icon** puts the dog in the top bar now and at login. Click it and choose **Open Watchdog**, or middle-click to go straight to the window. Closing the window keeps the dog available. **Hide tray icon** turns the switch off without changing your connection. The tray needs an AppIndicator host and the GTK 3 bindings for AppIndicator or Ayatana AppIndicator.

Use **Ctrl+1** through **Ctrl+4** for the tabs, **Ctrl+F** to search and **Ctrl+Q** to close the window.

Violet pixels move right for downloads and orchid pixels move left for uploads. The traffic chart uses the same colors. Busier routes show more pixels. Watchdog uses recent transfer rates for the current route without inspecting individual packets. The streams stop when the readings go stale or the connection drops. The animation respects your desktop motion setting and pauses when you leave Overview.

In **Cheems** and **Unhinged** modes, the Night Shift dog types faster as traffic increases. With ten seconds of zero traffic he dozes off. The three dots mean a test is running. A sweat drop marks a slow reading, a red cross means the route is down, and a check with sunglasses briefly marks a switch or recovery. **Unhinged** adds faster panic typing. **Professional** keeps only the portals, as does a system without the optional Rsvg bindings.

## Application menu

New installations create a **Watchdog** shortcut that opens the graphical window. If GTK is unavailable, the shortcut tries a terminal instead. Run `watchdog` for the terminal dashboard at any time. On desktops supporting launcher actions, right-click for **Start monitoring**, **Stop proxy and monitoring** or **Run diagnostics**. Stop leaves app settings in place.

In the terminal dashboard, press <kbd>4</kbd> for Settings, then <kbd>I</kbd> for **App icon**. Use <kbd>←</kbd> or <kbd>→</kbd> to cycle through the four designs. **Night Shift** is the default. Each change saves immediately for your account. Your theme, Cheems’ personality and connection stay as they are.

![Watchdog launcher icons at three sizes. From left to right, Night Shift, Fast Hop, One Eye Open and Unhinged.](icons.png)

The icon appears in your application menu. If your dock caches icons, it may take a moment to refresh. An open terminal window may still show your terminal’s own icon.

Upgraded from an earlier version? Use `watchdog desktop install` for personal shortcuts and `watchdog desktop remove` to remove them. Choosing an icon also creates the personal shortcut if you don’t have one. Watchdog leaves unrelated or modified entries alone. The Debian package has its own system launcher.

[GNOME proxy setup and restoration](manual-setup.md#gnome-proxy-setup) are optional. No proxy settings are changed by an upgrade.

## Everyday controls

Run `watchdog` to open the dashboard. Press <kbd>?</kbd> for help. Desktop alerts let you know when Watchdog switches servers, even with the dashboard closed.

| Key | What you can do |
| --- | --- |
| <kbd>1</kbd> Overview | Watch latency, traffic and standby checks in real time. |
| <kbd>2</kbd> Servers | Add a proxy with `A`, search with `/`, sort with `S`, connect with `Enter` or mark several with `Space`. |
| <kbd>3</kbd> History | Use `←` and `→` to see switches, recovery times and traffic. |
| <kbd>4</kbd> Settings | Manage providers, view ports and configure backups, updates and services. |
| <kbd>H</kbd> Hop | Type a server count. Use `C` and a country code such as `DE` to require a verified exit there. |
| <kbd>D</kbd> Doctor | Check the setup. Press `C` to copy a report without provider links or server names. |
| <kbd>Q</kbd> Quit | Close the dashboard. Use `watchdog stop` to stop the local proxy and monitoring. |

In Settings, press <kbd>T</kbd> for the theme (**Amber** or **Classic**) or <kbd>M</kbd> for the dog’s personality. Use the left and right arrows to change the selected option. **Cheems** is the default. **Professional** sticks to the facts. **Unhinged** has opinions about packet loss.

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

## Add a proxy in the dashboard

Press <kbd>2</kbd> for **Servers**, then <kbd>A</kbd>. Paste a full address like `https://user:pass@gateway.example:443#Home`. The form hides what you paste. Press **Enter** to test, then **Enter** to save and connect or **S** to save without switching. **Esc** cancels before saving. Watchdog checks the route in isolation and shows the exit country when available.

- **Paste a list** with one address per line. In a terminal with bracketed paste, Watchdog reads the list as one entry. Use [TXT import](#providers) in other terminals. Duplicates are skipped. A malformed row shows its line number. You can save the working proxies even when some connections fail. Use ↑↓ to choose which one to connect to.
- **Got separate login details?** Press **Ctrl+F**, enter the host, port, username and password using **Tab**, then use **← →** to choose the protocol. Enter literal credentials in these fields. Leave Name empty for automatic naming or type a public label.
- **Bare addresses** such as `host:port`, `host:port:user:password` and `user:password@host:port` need a protocol. Choose with **← →**. Full URLs keep their own protocol, even in a mixed list.
- **Pay by the gigabyte?** Press **Ctrl+R** before testing to turn on Residential mode for the new entries. Watchdog skips speed downloads, standby checks and bulk scans for these proxies. Connecting, active monitoring, manual connection checks and failover still use data. This setting does not control how often a provider changes your IP.

A single ordinary check includes a speed sample of up to 1 MiB. Bulk imports skip the sample. Watchdog stores dashboard additions in a shared provider called `quick` (or `quick2` if the name is taken). Removing this provider removes the whole group. The [privacy notes](#privacy-and-network-access) explain how credentials are stored.

## Compare servers

Press **2** to view the server list. In this example Frankfurt passed 22 of 22 checks with a lower delay. Amsterdam had the faster download. You might pick Frankfurt for a call and Amsterdam for a large file.

![Server rankings showing SOCKS5, HTTPS, HTTP and VLESS routes with sample performance data.](servers.png)

Search with **/**, highlight a server and press **Enter** to connect. To compare just your favorites, mark them with **Space** and press **B**.

Press **H → 5 → Enter** to try five alternatives and connect to the fastest one that passes. Your current route stays active during testing. Use **T** instead of Enter for results only. A speed race can download up to 64 MiB per server.

![Watchdog's Hop dialog showing five servers, country selection, estimated time, maximum download and Test only.](hop.png)

## Providers

For [quick dashboard imports](#add-a-proxy-in-the-dashboard), press **2 → A**. For a named proxy, subscription or TXT list, open **Settings → Manage providers → Add**. Give the source a short name like `home`. You’ll see that name beside each server in the dashboard. The wizard asks which kind of source you’re adding because both subscriptions and individual proxies can begin with `https://`.

| Choose | What to provide | How it updates |
| --- | --- | --- |
| **M** · Manual entry | Protocol, host, port and optional login in [separate fields](manual-setup.md#manual-proxy-fields) | Replace when details change |
| **P** · Single proxy | One HTTP, HTTPS or SOCKS5 address, with optional username and password | Replace it when details change |
| **F** · TXT file | A local UTF-8 list, one address per line. You can mix proxy types and `vless://` links. | Imports once. Replace the list to pick up edits. |
| **S** · Subscription | Private HTTPS URL for a VLESS feed | Refreshes hourly while running |

**Example TXT file** with fictional addresses. Leave the default protocol blank for a list like this.

```text
# One address per line
http://proxy.example:8080#Office
https://alice:p%40ssword@secure.example:443#Frankfurt
socks5://[2001:db8::1]:1080#Backup
```

The port is required for regular proxies. Add `#Name` if you want a recognizable label. Labels are visible, so keep secrets out of them. In URLs, encode special characters in usernames and passwords, such as `%40` for `@`, `%23` for `#` and `%25` for `%`. A blank line or a line beginning with `#` is ignored. A malformed or duplicate entry rejects the whole import and reports the line number.

**Got a list of `host:port` or `host:port:user:password` rows?** Choose HTTP, HTTPS or SOCKS5 when asked about bare addresses. These rows use literal credentials. Lines with their own scheme keep it.

**Choose a proxy you trust.** Regular proxy profiles carry TCP only. HTTP proxies must support CONNECT. [HTTPS](https://xtls.github.io/en/config/transports/tls.html) verifies the proxy certificate and encrypts the connection to it. Plain [HTTP](https://xtls.github.io/en/config/outbounds/http.html) and [SOCKS5](https://xtls.github.io/en/config/outbounds/socks.html) can expose login details on the way to the proxy. The destination site’s HTTPS connection is separate.

<details>
<summary>Adding proxies from the command line</summary>

```sh
watchdog providers add home --manual
watchdog providers add office --proxy
watchdog providers add paid --manual --type socks5 --metered
watchdog providers add pool --file proxies.txt
watchdog providers replace pool --file updated.txt --type socks5
```

Use `--metered` with `--manual`, `--proxy` or a proxy-only `--file` to enable Residential mode. When replacing a metered source, choose Residential mode again. Named TXT imports validate the whole file and save it as a snapshot. Use the dashboard importer to test every entry and save just the working proxies.

Use `watchdog setup --name main --file proxies.txt` for your first connection. For a secret manager, pipe a single address to `watchdog providers add office --proxy --stdin` or a list to `watchdog providers add pool --file -`. Keep private addresses out of command arguments and shell history.

Watchdog copies the profiles into private storage. It never needs the original file again. Protect that file yourself. To switch now, open **Servers**, highlight a server, press **Enter** and confirm.

</details>

<details>
<summary>VLESS subscriptions, automatic refresh and rollback</summary>

Watchdog reads HTTPS feeds with one `vless://` link per line in plain UTF-8 or Base64. Common TCP/RAW, WebSocket, gRPC and XHTTP settings are supported, including TLS and REALITY. Provider-specific options can vary. Watchdog skips other protocols in remote feeds. Import regular proxies locally. Proprietary app links, YAML and JSON feeds aren’t supported.

```sh
watchdog providers list
watchdog providers add backup
watchdog providers replace backup
watchdog providers remove backup
```

- Use 1–24 lowercase ASCII letters, digits or underscores for names. Start with a letter or digit. The limits are 32 providers, 512 entries and 4 MiB per list, and 2,048 combined profiles.
- For automation, pipe a private subscription URL from a secret manager to `watchdog setup --name main --stdin` or `watchdog providers add backup --stdin`. Keep it out of command arguments and shell history.
- A failed download, invalid profile or drop below 80% of a provider's previous count holds back the whole refresh by default. A changed active profile stays in use until you switch. Switch to another provider before removing the active one.
- `watchdog refresh --dry` previews a refresh. `watchdog refresh` applies it. `watchdog refresh --rollback` restores the previous catalog. Watchdog retains up to five snapshots by default. Editing provider accounts clears old catalog snapshots.

</details>

<details>
<summary>Single-session plans and unverified countries</summary>

Watchdog checks up to three standby servers by default. Set **Standby servers** to zero to disable routine backup checks. Manual tests and failover can still open additional sessions.

**Unverified** means the traffic checks passed but Watchdog couldn't establish the exit country. No countries are blocked by default. A country filter on a manual hop needs a confirmed match. Geographic preferences cannot guarantee location or anonymity.

</details>

## How connections work

Watchdog uses its built-in proxy for HTTP, HTTPS and SOCKS5, including quick checks and benchmarks. It starts [Xray for VLESS](manual-setup.md#optional-xray-for-vless). Automatic failover can switch between both engines. Apps keep the same local ports and may need to reopen existing connections after a switch.

The built-in proxy forwards TCP traffic. Choose SOCKS5 with remote DNS in your app to pass destination names through to the upstream proxy. HTTP and SOCKS5 can expose logins on the link to your provider. HTTPS proxy connections verify the provider’s TLS certificate. If the chosen proxy refuses a connection, Watchdog returns an error to the app. It never retries that request over a direct connection.

## Privacy and network access

Watchdog stores your subscription links, proxy usernames and passwords, profiles, snapshots, rollback data, settings and history in **plaintext** under `~/.local/share/watchdog-desktop`. Directory permissions restrict access to your account. Keep backups private and never share the state folder. History defaults to 30 days.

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

Watchdog checks for [signed releases](https://github.com/spacekestrel/watchdog/releases/latest) daily while running. The running proxy keeps its current version until you restart it. Your subscriptions and settings stay in place.

### Upgrading from 0.4.1

1. Run `watchdog update`. This checks the signed release and installs it for your account.
2. Run `watchdog desktop install` to refresh your personal shortcut. If you installed Watchdog with a script or ZIP, check the [GTK requirements](#graphical-window). You can also install the new Debian package for the system dependencies.
3. When you can briefly interrupt traffic, run `watchdog stop && watchdog start` to switch the background service to the new engine. If it was already stopped, skip this command.
4. Open **Watchdog** or run `watchdog gui`. The existing Xray installation stays available for VLESS. Regular proxies now use Watchdog’s built-in engine.

<details>
<summary>Check, install, pause or roll back an update</summary>

The 0.x series is the public beta. Reopen the dashboard to load new interface code. Before activating a newer version, Watchdog checks the Ed25519 signature with its installed public key and tests the staged code, the active configuration and Xray when enabled. A signed release can change the pinned Xray version. An unavailable feed leaves the installed version in place.

| Command | Purpose |
| --- | --- |
| `watchdog --version` | Show the installed version. |
| `watchdog update --check` | Check the signed feed without installing. |
| `watchdog update` | Install a newer signed release now. |
| `watchdog update --auto off` | Disable daily software updates. Use `on` to re-enable. |
| `watchdog update --rollback` | Restore the previous installed version and pause automatic updates. |

Before rolling back below 0.4.1, run `watchdog proxy restore` if you enabled GNOME integration. Going back to 0.4.1 restores its terminal shortcut and turns off the optional tray. Earlier releases remove personal menu shortcuts. If assistant access is enabled, run `watchdog ai disable` before rolling back to 0.3.0 or earlier. To roll back to 0.2.0, switch away from dashboard-added and metered profiles, remove those groups or replace metered sources with unmetered ones, then run `watchdog refresh`. Keep a private copy of the original addresses if you plan to import them again. To roll back to the subscription-only 0.1.0 release, switch to a subscription, remove local providers and run `watchdog refresh` first.

</details>

## Troubleshooting and removal

<details>
<summary>What if my first connection fails?</summary>

Check `watchdog providers list` and run `watchdog refresh --dry` to validate the saved profiles and check subscriptions. For regular proxies, confirm the protocol, credentials and port. For HTTPS, use the hostname on the certificate. Retry `watchdog setup` once the source and network are working. If a port is busy at startup, resolve the conflict before retrying. Watchdog never stops another program to free a port.

</details>

<details>
<summary>How do I uninstall Watchdog?</summary>

Undo any proxy settings you added to your apps. Close the dashboard and run `watchdog uninstall`. Confirm to stop the private processes and delete the managed launcher, matching login entry, installed versions, any private Xray copy, credentials, settings and history. Watchdog also restores any saved GNOME proxy settings and removes its unmodified personal shortcuts. If GNOME settings have changed, [review your choices](manual-setup.md#gnome-proxy-setup) and retry. Your original TXT lists, downloaded ZIP, source folder and manually added assistant entries stay in place.

**Debian package users** can remove the shared launcher separately with `sudo apt remove watchdog-desktop`. It never removes personal files or stops user services. Each user should run `~/.local/bin/watchdog uninstall` for their own account first.

</details>

---

[Testing and release instructions](https://github.com/spacekestrel/watchdog/blob/main/docs/releasing.md) · [Mozilla Public License 2.0](../LICENSE) · [Artwork and third-party notices](../NOTICE.md)

The installer stores Xray's upstream license beside the downloaded executable as `XRAY-LICENSE`.
