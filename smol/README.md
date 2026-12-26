# Watchdog Smol – Proxy Manager

*Smol dog. Much proxy. Same bite.*

**Use your own proxies in Chrome or Firefox.** Follow the Watchdog app on this computer, or keep a separate list just for the browser. The toolbar dog shows which mode you picked. Browser routing starts **off**.

**Smol v0.1.0 · Public beta** — [Chrome ZIP](https://github.com/spacekestrel/watchdog/releases/download/smol-v0.1.0/watchdog-smol-chrome.zip) · [Firefox ZIP](https://github.com/spacekestrel/watchdog/releases/download/smol-v0.1.0/watchdog-smol-firefox.zip) · [Complete bundle](https://github.com/spacekestrel/watchdog/releases/download/smol-v0.1.0/Watchdog-Smol-0.1.0.zip) · [Checksums](https://github.com/spacekestrel/watchdog/releases/download/smol-v0.1.0/SHA256SUMS)

Smol has its own version. Installing it leaves the Watchdog app unchanged. Try it in a separate browser profile first. Bring your own proxy details.

## Load the extension

For browser-only use, download the ZIP for your browser. To use [Companion](#companion) or [optional connection tests](#optional-connection-tests), download and extract the complete bundle. It includes both extensions and the Linux helpers.

- **Chrome 120+** — Extract the Chrome ZIP into a folder you can keep. If you downloaded the complete bundle, use its **chrome** folder. Open `chrome://extensions`, turn on **Developer mode**, choose **Load unpacked** and select the folder containing `manifest.json`. [Chrome instructions](https://developer.chrome.com/docs/extensions/get-started/tutorial/hello-world#load-unpacked)
- **Firefox 142+** — Open `about:debugging#/runtime/this-firefox`, choose **Load Temporary Add-on** and select `watchdog-smol-firefox.zip`. In `about:addons`, open Watchdog Smol and allow **Run in Private Windows**. Firefox requires this permission because its proxy settings cover both regular and private windows. The unsigned extension unloads on restart. [Temporary installs](https://extensionworkshop.com/documentation/develop/temporary-installation-in-firefox/) · [Firefox proxy permissions](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/proxy/settings)

For future updates, check [Smol releases](https://github.com/spacekestrel/watchdog/releases?q=smol-v). In Chrome, replace the files in the same folder and click **Reload** in `chrome://extensions`. In Firefox, load the new ZIP as a temporary add-on.

## Your first minute

Pin **Watchdog Smol** to the toolbar and click the dog. **?** explains the current screen.

- **Already using Watchdog on this computer?** Choose **Use the Watchdog app** (Companion). If Smol already shows your server, the app is linked. Otherwise, follow the three steps in the popup. **Copy command** copies the installer command for you to run in a terminal.
- **Have a proxy address or file?** Choose **Use my own proxy list** (Standalone). Paste the list, open a TXT or CSV file, or enter the details manually. Click **Preview proxies**, check the addresses, then **Save**.
- **Ready to browse?** Turn on **Browser proxy** and review which sites will use it. Reload an open page for new requests. A server name on its own means you have selected a proxy. The switch tells you whether Smol has applied your settings.

To change modes, turn off **Browser proxy** and click **Companion** or **Standalone** at the top. Both modes share your site rules within that profile.

## Companion

For an existing, connected Watchdog installation with the graphical dashboard. The included bridge supports the regular per-user Linux installation under `~/.local/share/watchdog-desktop/current`. It talks to the local app through the browser's native messaging system. There is no network control port.

Open a terminal in the folder containing this guide. Use your regular account, without sudo. For the individual bridge ZIP, extract it first.

```bash
python3 -IB native/install.py
```

This registers the bridge for Chrome and Firefox. To register just one, add `--browser google-chrome` or `--browser firefox`. Chromium has a separate `--browser chromium` option. Reopen the popup, choose **Companion** and turn on **Browser proxy**. New requests matching your rules go through Watchdog's local SOCKS5 listener. Watchdog handles the actual provider, including VLESS and authenticated proxies.

The default bridge lets you see the status, browse ranked servers, open the app and route your browser. **It cannot change the shared server or auto-switch setting.** To unlock those controls, run the following command instead, or run it later.

```bash
python3 -IB native/install.py --allow-control
```

This permission is shared by the registered browsers for this Linux user. Each change still asks for confirmation. Run the default installer again to return to read-only controls.

| Control | What it does |
| --- | --- |
| Browser proxy | Applies or removes this extension's proxy rules. Watchdog keeps running. |
| Servers | Search by country, protocol or short server ID. Choose an eligible row to request that exact server. The first 1,000 are shown. |
| Find & switch | Try up to eight other servers and switch once. Choose a country from the list or enter its code. Choose the first working server or the fastest download. Review the data estimate and confirm before testing. |
| Auto-switch | Changes Watchdog's automatic recovery setting for all connected apps. |
| Open Watchdog | Opens the full graphical dashboard. |

**Shared controls affect every app following Watchdog**, even when browser routing is off. Use Standalone for browser-only changes. Blocked and metered servers are excluded from Companion hops.

The exit, latency, traffic and graph come from the desktop app. Rates cover all apps using that route. Server names use a country and short ID to keep arbitrary provider labels out of the browser. An unknown exit means the exit location was unavailable. The dog reacts to available traffic and status readings. Reduced motion is respected.

## Standalone

Choose **Use my own proxy list**. To add more later, use **My proxies → + Add**. You can save and use proxies without installing Watchdog or the bridge.

### What did your provider give you?

- **A block of text** — Choose **Paste text** and paste one proxy per line. Smol hides pasted text. Use **Clear** to replace it.
- **A file** — Select **Import file** or drop a UTF-8 TXT or CSV file onto the form. If the file picker closes the popup, choose **Open in tab** first. Keep files under 1 MiB. For CSV, a header such as `host,port,username,password,type` identifies the columns, even when reordered. Standard host and port rows also work without headers. Quote fields containing commas.
- **Separate details** — Choose **Manual**. Copy the host or IP and port from your provider. Fill in both login fields if given. For IP-based access, leave them blank and follow your provider’s instructions for approving your IP.

Examples with fictional details follow. Use your own provider’s values.

```text
http://proxy.example.org:8080#Office
https://secure.example.org:443#Work
socks5://socks.example.org:1080#Home
gateway.example.org:8000:demo:example-password
demo:example-password@gateway.example.org:8001
https://demo:example-password@gateway.example.org:8002
```

**Proxy type** fills in missing protocols only. Use the provider's HTTP, HTTPS or SOCKS5 setting. A leading `#` comments out a line. Use a short, non-secret name. For passwords with punctuation, Manual avoids URL or CSV escaping. Smol accepts up to 100 saved proxies and one login per host and port. If you have a rotating endpoint, add that gateway once. If a row is invalid or duplicated, fix it before saving the list.

**Residential or pay per GB** is a separate choice. Tick it for the whole import if you pay for traffic. Smol skips those entries during automatic backup selection and disables **Test all**. You can still select or test one yourself. Separate paid and unmetered lists before importing. Smol can't detect your billing plan or cap your spending.

### Preview and sign in

**Preview proxies** checks the format locally. Review the host, port, type and login indicator. Nothing connects during preview. You can save without testing. If backup routing is already active, new unmetered entries can become backups immediately.

By default Smol discards the supplied logins when you save. Enter them again if your browser prompts you. To let Smol answer HTTP or HTTPS Basic proxy login prompts, choose **Use logins this session** before saving and approve the optional site permission. Smol keeps the details in session memory only. Later, use **My proxies → Sign in** or **Forget** on an entry imported with login details. Browsers can cache successful logins separately. HTTP sends proxy logins without encryption. Use HTTPS if your provider supports it.

**SOCKS5 with a login, VLESS or subscriptions** — Add these in the Watchdog app and choose **Companion** in Smol.

### Optional connection tests

For **Test** or **Test all**, install the separate Linux helper once. In the extracted bundle, run this as your regular user. It needs Python 3 and `/usr/bin/curl`. This leaves Companion permissions alone.

```bash
python3 -IB native/install.py --checks-only
```

Confirm the test in the preview. Each check sends one small HTTPS HEAD request to Google's `www.gstatic.com/generate_204` through that proxy, using the supplied login if present. It uses data. A pass means the proxy reached that endpoint. A failed check can also mean the endpoint was blocked. Tests leave browser routing unchanged. **Stop** ends a batch after the current check. Saving keeps all entries, including failures. Edit the source and preview again to exclude any.

To remove only this helper, run `python3 -IB native/install.py --checks-only --remove`.

### Start browsing

1. Choose a server and turn on **Browser proxy**. Confirm the change.
2. **Next proxy** cycles to the next saved proxy. **My proxies** lets you select a specific one or remove old ones. If you have only one, use **+ Add backup** to add a second.
3. **Backup proxies** lets the browser retry eligible saved proxies in list order when a proxy is unreachable. Entries marked residential or pay per GB are skipped. An HTTP error from a website may not trigger a retry.

The popup shows the configured primary. The browser manages retries and can remember unavailable proxies. Smol cannot reliably identify which backup served a particular request. Standalone performs no external speed or IP lookups.

## Site rules

Open **Site rules** or right-click a web page and choose Watchdog Smol. Paste a link or type a website. Smol uses the hostname and shows which rule would apply. If a confirmation doesn't open automatically, click the toolbar dog within a minute.

- **For just a few sites**, set **Default for other sites** to **Skip the proxy**. Add each site with **Use proxy**.
- **For all except one**, choose **Use the proxy** as the default. Enter the exception and click **Skip proxy**. That site may see your normal IP.
- **Only use the proxy for this site** replaces all saved rules after you confirm. Only the chosen site and its subdomains will use the proxy.

The most specific domain wins. Up to 200 rules can be saved. Rules follow request destinations, so a page's images, sign-in or videos on other domains may take different routes. Localhost and loopback addresses stay local. Reload tabs to make new requests after a change. Existing connections can remain open.

## Troubleshooting and removal

- A country badge shows the connected companion exit. **ON** means routing is configured. **!** calls for a connection or permission check. **0** means listed-site mode has no included sites.
- If the bridge is unavailable, check the per-user app and browser installation. Confined browser packages may need native messaging support from the host system. Standalone needs no native host.
- If the Watchdog port changes, turn **Browser proxy** off and on to pick it up. Another extension or an administrator can also control proxy settings. Smol reports a conflict instead of taking over.
- Turning **Browser proxy** off releases Smol's settings. The underlying browser or system proxy may still point to Watchdog. No desktop service is stopped. This extension controls browser proxy settings only. It does not cover every network protocol, all DNS or WebRTC traffic, torrents or other applications.

To remove everything, turn off **Browser proxy** in each profile, remove the browser extensions and run the relevant commands from the extracted bundle for any helpers you installed.

```bash
python3 -IB native/install.py --remove
python3 -IB native/install.py --checks-only --remove
```

The installer tracks its files and refuses to overwrite unrelated files or remove modified ones. This leaves Watchdog and its configuration in place. Read [Privacy and permissions](PRIVACY.md) for what the extension stores and shares.
