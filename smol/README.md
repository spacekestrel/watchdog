# Watchdog Smol – Proxy Manager

*Smol dog. Much proxy. Same bite.*

**Smol 0.2.0 for Chrome and Firefox** · Source build on `main` · [Packaged 0.1.0 guide](https://github.com/spacekestrel/watchdog/blob/smol-v0.1.0/smol/README.md)

Bring your own HTTP, HTTPS or SOCKS5 proxies, or follow Watchdog Desktop on this computer. You can use a group for one website, a different proxy for another and your normal connection everywhere else. Smol starts **paused** in a fresh profile.

Use a separate browser profile for testing. The build shares the existing extension ID, so loading it in a profile with Smol already present could replace that copy.

## Build from source

The packaged Smol 0.1.0 download predates groups. Build the current extension from the Watchdog repository. If you already have the built files, skip to [Load the extension](#load-the-extension).

On Linux, use Python 3.11 or newer with Pycairo, PyGObject, GI Cairo and librsvg. On Ubuntu or Debian you can install the build dependencies with the first command below.

```bash
sudo apt install git python3-cairo python3-gi python3-gi-cairo gir1.2-rsvg-2.0
git clone --depth 1 --branch main https://github.com/spacekestrel/watchdog.git
cd watchdog
/usr/bin/python3 -IB smol/build.py
```

The build writes to `dist/smol/`. You can copy the Chrome folder or Firefox ZIP to the computer where you browse. Browser groups work without Watchdog Desktop. For a group shared with other apps, also [enable shared groups](#enable-shared-groups).

## Load the extension

Use the files in `dist/smol/` or an extracted complete bundle.

- **Chrome 120+** — Use the **chrome** folder or extract `watchdog-smol-chrome.zip` into a folder you can keep. Open `chrome://extensions`, turn on **Developer mode**, choose **Load unpacked** and select the folder containing `manifest.json`. [Chrome instructions](https://developer.chrome.com/docs/extensions/get-started/tutorial/hello-world#load-unpacked)
- **Firefox 142+** — Open `about:debugging#/runtime/this-firefox`, choose **Load Temporary Add-on** and select `watchdog-smol-firefox.zip`. In `about:addons`, open Watchdog Smol and allow **Run in Private Windows**. Firefox requires this permission because its proxy settings cover both regular and private windows. The unsigned extension unloads on restart. [Temporary installs](https://extensionworkshop.com/documentation/develop/temporary-installation-in-firefox/) · [Firefox proxy permissions](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/proxy/settings)

For future updates, check [Smol releases](https://github.com/spacekestrel/watchdog/releases?q=smol-v). In Chrome, replace the files in the same folder and click **Reload** in `chrome://extensions`. In Firefox, load the new ZIP as a temporary add-on.

## Your first minute

Pin Smol and click the toolbar dog while visiting a website.

1. Choose **Add my own proxies** to paste addresses, load a file or enter details manually. Click **Review proxies**, then **Save**. If Watchdog Desktop is already linked, you can start with it or open **Proxies → + Add**.
2. Open **Settings → How Firefox connects** or **Settings → How Chrome connects**. Pick the default for sites without a rule. You can undo the change. If Smol is paused, your choice takes effect when you resume.
   - **Follow Watchdog Desktop** keeps the browser on the same server as Watchdog Desktop. If it switches from Poland to Germany, your browser follows.
   - **Connect directly** skips the proxy. Websites may see your usual IP. This leaves Watchdog Desktop and your other apps alone.
   - **Use a saved proxy** lets you choose a proxy or group saved in this browser.
3. **Smol is on** means your rules are on. A site can still connect directly. The line under the switch tells you which choice applies and where it came from. One click pauses or resumes Smol across the browser. Pausing restores the browser’s usual settings and keeps your rules. Reload open sites to reconnect. Watchdog Desktop keeps running when Smol pauses.

Use **Proxies → Add** to save more proxies. **Hop** lets you switch between saved servers and groups. Pick a browser proxy to use it on one site or as your default. **Always on…** also covers subdomains.

To change the shared server, use **Hop → Watchdog Desktop servers**. Search for a country or server ID, then pick a server or **Test & switch**. Review the impact on other apps and the data estimate before starting the speed test. A successful test switches all linked apps to the winner. Website rules can follow Watchdog Desktop without changing its server.

On a blank or browser settings page, only the browser default is available for browser rules. Use **Settings → Website rules → Add rule** to enter a hostname. Hover over a **?** or use Tab to focus it. Move away or press Escape to hide the tip. On a touchscreen, tap **?** and then tap elsewhere. Press **?** for help with the current screen. On the home screen use **R** for Hop, **2** for Proxies, **3** for Website rules and **4** for Activity. Escape goes back.

## Proxies

Open **Proxies** and search by country, ID, protocol, port or name. Browser proxies show the host and port together, even when several share one host. Click a section heading to fold it. The active Watchdog Desktop server appears first. **Show all** expands the list, and **Refresh** keeps your search.

- **Watchdog Desktop servers** shows the servers shared with your other apps. Selecting one switches all linked apps to that server.
- Your first browser proxy appears under **Firefox proxies** or **Chrome proxies**. **+ Add** opens the import form directly. Paste a list, load a file or enter an address.
- **New group** creates a backup group. If both lists have enough servers, choose **All apps using Watchdog Desktop** for shared backups or **Firefox only** or **Chrome only** for browser backups. Saved groups appear below the proxy lists.

Click a group’s name to edit it. An active Watchdog Desktop group opens in **Group details**. Turn it off in **Proxies** to edit it. **Save** and **Cancel** appear at the bottom when you change the name, members or order. **Cancel** restores the original settings and keeps the editor open. To remove the group, choose **••• → Delete group** and confirm. Its servers stay in your library.

## Enable shared groups

You need Watchdog Desktop and the Smol bridge from the same source checkout. The signed Watchdog Desktop 0.5.0 download lacks group support, even though the development build still reports the same version. **If you already use a released Watchdog Desktop installation, try the source build in a separate Linux user account.** The source installer only handles fresh installations.

For a fresh account, check the [Watchdog Desktop requirements](https://github.com/spacekestrel/watchdog/blob/main/docs/manual-setup.md#install-watchdog). Run these commands from the repository root as your regular user. Set up your own provider when prompted.

```bash
sh install.sh
/usr/bin/python3 -IB smol/native/install.py --allow-control
```

If you already run Watchdog Desktop from this checkout, only the second command is needed. This lets the registered browsers change the server for all linked apps. Reopen Smol, go to **Settings → Watchdog Desktop** and choose **Follow Watchdog Desktop**. Pick which sites should follow it. Keep **Auto-switch** on for group recovery. For read-only access, see [Companion](#companion).

## Watchdog Desktop groups

1. In **Proxies**, click a saved group’s name to edit it. For a new group choose **New group**, then **All apps using Watchdog Desktop** if prompted.
2. On the same screen, name the group or keep the suggested name. Add at least two servers with **+** and remove members with **−**. Search by country, protocol or ID. **Add all** adds the remaining matches. Blocked and metered servers stay out of the list.
3. **Lowest ping** ranks by measured delay, with unknown delays last. **My order** puts arrows beside the members so you can move them up or down.
4. Choose **Save** to return to **Proxies**. If you go back with unsaved edits, Smol asks before discarding them. Neither action changes your connection.

Open **Backup servers** from Home to see the current server and backup order for the active group. If automatic switching is paused, choose **Resume auto-switch**.

The switch beside a group’s name turns it on or off with one click. Turning on a group replaces the active one for all linked apps. Watchdog Desktop verifies each server before switching. If a server fails, it tries other eligible members, even with the browser closed. It checks recently failed servers last and waits before retrying if none work. A failed activation preserves the previous route.

Turn the group off to edit or delete it. This keeps the current server and returns to the usual backup pool. Browser-only routes stay separate. A successful manual switch to an individual server also ends the group. After a provider changes its list, replace missing servers in the editor.

You can save a group while linked to an older version of Watchdog Desktop. Activation needs the matching Watchdog Desktop monitor from this build, the updated [Companion](#companion) bridge with shared controls, and Auto-switch enabled. Reloading the extension alone cannot upgrade the running monitor. If the bridge is read-only, you can still prepare groups.

## Browser groups

Choose **Proxies → New group**, then **Firefox only** or **Chrome only** if prompted. Give it a name and pick at least two unmetered proxies. Choose **My order** for manual priority or **Lowest ping** to rank them by the most recent successful test time. Untested entries follow measured ones, then failed entries. Open **Proxies** and choose **Test proxies** beside your browser’s proxy list to update the order. The measurement includes helper startup and the HTTPS request. It does not measure download speed.

**Save** returns to **Proxies**. Click the group to edit it, or choose **Use for…** beside it to assign it to websites. Smol shows whether the group is your browser default and how many sites use it. **Backup servers** shows the configured order or helps you choose or create a group. The browser manages retries on connection failures and may remember an unavailable server. A rejected login or a website error may not trigger a retry. The popup shows the primary and cannot identify the proxy used by every individual request. Upgrades keep previous whole-list backups until you turn them off or choose a new default proxy.

## Website choices

- **Firefox** offers **Settings → Website rules → Just this tab** on ordinary websites. With optional website access, the choice follows the tab across websites until it closes. Requests without that tab ID follow the website rules.
- **Chrome** offers **example.org in every tab** for a proxy. All tabs visiting that exact hostname share the temporary choice. Close the original tab to clear it. For direct access, use a saved website exception.
- To add a proxy while creating a rule, choose **Add proxy** in the picker. Save the import and choose **Use … for …** to finish. Back leaves the proxy in your library without creating a rule or changing your default.
- **Settings → Website rules** shows temporary choices, saved websites and the default. **Check a website** previews saved choices without contacting the website. The longest matching hostname wins. Up to 200 saved rules are supported. Temporary choices take priority.
- To use proxies for only a few sites, set the default to **Connect directly**, then add each site. Localhost and loopback always stay direct. Embedded resources on other hosts can follow different rules.
- Right-click a page to use or skip a proxy for the site, remove its rule or replace the list with just that site. If confirmation does not open automatically, click the toolbar dog within a minute.

## Activity, privacy and transfer

**Settings → Activity** shows recent actions, proxy checks and browser-reported proxy errors. A route change shows the scope and type of proxy. Website addresses, proxy names and login details stay out of the log. Copy or clear the session log at any time.

**Settings → Privacy** omits direct fallback by default. Allowing direct fallback can expose your regular IP if all chosen proxies fail. **Limit WebRTC** requests the optional privacy permission to restrict direct UDP in web calls. It affects the browser even when Smol is paused. Switch it off to release the setting.

**Settings → Import & export** copies addresses without logins. Settings transfer includes browser groups, saved site names, the default, direct fallback and keyboard shortcuts. To restore, first import the same proxy endpoints and mark any metered ones. Pause Smol and clear temporary choices. Paste trusted settings and review the confirmation. Logins, tab choices, WebRTC, individual labels, test results and the legacy whole-list backup flag do not transfer.

## Companion

Connect Smol to an existing Watchdog Desktop installation with the graphical dashboard. The included bridge supports the regular per-user Linux installation under `~/.local/share/watchdog-desktop/current`. It talks to Watchdog Desktop through the browser's native messaging system. There is no network control port.

From the repository root, run `cd smol`. If you are using the complete bundle or the bridge ZIP, open a terminal in the extracted folder instead. Run the following as your regular user, without sudo.

```bash
python3 -IB native/install.py
```

This registers the bridge for Chrome and Firefox. To register just one, add `--browser google-chrome` or `--browser firefox`. Chromium has a separate `--browser chromium` option. Reopen the popup, open **Settings → Watchdog Desktop**, choose **Follow Watchdog Desktop** and select a scope. New requests matching your rules go through Watchdog Desktop's local SOCKS5 listener. It handles the provider, including VLESS and authenticated proxies.

The default bridge lets you see the status, browse ranked servers, open Watchdog Desktop and route your browser. **It cannot change the shared server, active group or auto-switch setting.** To unlock those controls, run the following command instead, or run it later.

```bash
python3 -IB native/install.py --allow-control
```

This permission is shared by the registered browsers for this Linux user. Server selections, group switches and Auto-switch take effect with one click. Run the default installer again to return to read-only controls.

| Control | What it does |
| --- | --- |
| Smol is on | Applies or removes this extension's proxy rules. Watchdog Desktop keeps running. |
| Proxies → Watchdog Desktop servers | Search by country, protocol or short server ID. Choose an eligible row to request that exact server. The first 1,000 are shown. |
| Hop → Test & switch | Try up to eight other servers and switch once. Choose a country from the list. Choose the first working server or the fastest download. Review the data estimate and confirm before testing. |
| Auto-switch | Changes Watchdog Desktop's automatic recovery setting for all connected apps. |
| Open Watchdog Desktop | Opens the full graphical dashboard. |

**Shared controls affect every app following Watchdog Desktop**, even when browser routing is off. Use Standalone for browser-only changes. Blocked and metered servers are excluded from Companion hops.

The exit country, latency, traffic and graph come from Watchdog Desktop. Rates cover all apps using that route. Server names use a country and short ID to keep arbitrary provider labels out of the browser. An unknown exit means the exit location was unavailable. The dog reacts to connection status. Reduced motion is respected.

## Standalone

Choose **Add my own proxies**. To add more later, open **Proxies → + Add**. You can save and use proxies without installing Watchdog Desktop or the bridge.

### What did your provider give you?

- **A block of text** — Choose **Paste** and paste one proxy per line. Smol hides pasted text. Paste again to replace it.
- **A file** — Select **File** or drop a UTF-8 TXT or CSV file onto the form. If the file picker closes the popup, choose **Open in tab** first. Keep files under 1 MiB. For CSV, a header such as `host,port,username,password,type` identifies the columns, even when reordered. Standard host and port rows also work without headers. Quote fields containing commas.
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

**Default proxy type** fills in missing protocols only. Use the provider's HTTP, HTTPS or SOCKS5 setting. A leading `#` comments out a line. Use a short, non-secret name. For passwords with punctuation, Manual avoids URL or CSV escaping. Smol accepts up to 100 saved proxies and one login per host and port. If you have a rotating endpoint, add that gateway once. If a row is invalid or duplicated, fix it before saving the list.

**I pay for data usage** is a separate choice. Tick it for the whole import if you pay for traffic. Smol skips those entries during automatic backup selection and disables **Test all**. You can still select or test one yourself. Separate paid and unmetered lists before importing. Smol can't detect your billing plan or cap your spending.

### Preview and sign in

**Review proxies** checks the format locally. **Back** from Review restores the list, file or manual fields along with the type and billing choice. Leaving the import form or closing the popup clears the draft. Review the host, port, type and login indicator. Nothing connects during preview. You can save without testing. New entries join a group only when you add them. Older whole-list backup configurations can include new unmetered entries immediately.

Smol discards supplied logins when you save unless you choose **Sign in until Firefox closes** or **Sign in until Chrome closes**. You can leave this off and enter your credentials when your browser asks. For automatic Basic proxy sign-in, approve the optional site access prompt. Smol for Firefox also asks for authentication data permission and only offers this feature for **HTTPS proxies**. This refers to the connection to the proxy itself. Plain HTTP sends proxy logins without encryption.

Smol keeps these credentials in session storage. Open an entry with login details under **Proxies** to sign in or choose **Forget login**. Browsers can cache successful logins separately.

**SOCKS5 with a login, VLESS or subscriptions** — Add these in Watchdog Desktop and choose **Follow Watchdog Desktop** in Smol.

### Optional connection tests

For **Test** or **Test all**, install the separate Linux helper once. In the extracted bundle, run this as your regular user. It needs Python 3 and `/usr/bin/curl`. This leaves Companion permissions alone.

```bash
python3 -IB native/install.py --checks-only
```

**Test** sends a small HTTPS request to Google through the selected proxy. Smol asks first for multiple proxies, pay-per-GB proxies or checks that send credentials. Supplied logins can be used for a confirmed test even when session sign-in is off. Firefox asks for authentication permission before sending an HTTPS proxy login and omits HTTP logins. **Stop** ends an import batch after the current check. With mixed results, choose **Only save working proxies** to keep successful entries. A failed test can mean the proxy or the test endpoint was unavailable.

**Proxy IP → Check proxy IP** uses the same optional helper to contact Cloudflare through your first-choice proxy. This is a separate, explicit lookup. The result lasts only in the open popup. Click the IP to copy it. A rotating provider or a browser retry can give a website a different exit. Reinstall the checks helper from this build if an older version lacks IP checks.

To remove only this helper, run `python3 -IB native/install.py --checks-only --remove`.

## Troubleshooting and removal

- A country badge shows the connected companion exit. **ON** means routing is configured. **!** calls for a connection or permission check. **0** means listed-site mode has no included sites.
- If the bridge is unavailable, check the per-user app and browser installation. Confined browser packages may need native messaging support from the host system. Standalone needs no native host.
- If the Watchdog Desktop port changes, turn **Smol** off and on to pick it up. Another extension or an administrator can also control proxy settings. Smol reports a conflict instead of taking over.
- Turning **Smol** off releases Smol's settings. The underlying browser or system proxy may still point to Watchdog Desktop. No desktop service is stopped. This extension controls browser proxy settings only. It does not cover every network protocol, all DNS or WebRTC traffic, torrents or other applications.

To remove everything, turn off **Smol** in each profile, remove the browser extensions and run the relevant commands from the extracted bundle for any helpers you installed.

```bash
python3 -IB native/install.py --remove
python3 -IB native/install.py --checks-only --remove
```

The installer tracks its files and refuses to overwrite unrelated files or remove modified ones. This leaves Watchdog Desktop and its configuration in place. Read [Privacy and permissions](PRIVACY.md) for what the extension stores and shares.
