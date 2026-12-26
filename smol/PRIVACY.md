# Watchdog Smol privacy and permissions

Smol runs in your browser profile. It has no analytics, advertising, external accounts, remote scripts or crash-reporting service.

## Data on this device

- Local extension storage holds your mode, enabled state, routing rules, last companion port and standalone proxy addresses, labels, selection and backup preference. This is ordinary browser storage. Avoid putting secrets in names or addresses.
- Saved rules are shared with private windows where the browser applies these settings. A rule saved from a private page persists in the profile. A pending right-click action holds its domain, command and time in session storage. The popup consumes it on opening and ignores requests older than a minute.
- Pasted text, the selected file and manual fields are parsed in the import screen. Smol retains only the proxy details, name, residential flag and whether a login was supplied in its persistent settings. Clear or close the form to discard the input. Your original file and clipboard are separate.
- **Use logins this session** and **Sign in** keep supplied proxy usernames and passwords in extension session storage. This is optional. Smol answers Basic login challenges only for proxy endpoints eligible for the requested site while Smol controls routing. It ignores website login prompts. **Forget** clears the Smol login. Your browser may cache successful logins or save passwords independently. HTTP proxy authentication is unencrypted.
- Smol reads the active tab URL when you open the popup to prefill the domain. Page menu actions use the clicked page's hostname. Smol keeps no browsing log and injects no scripts into websites.
- The **Copy command** button copies the bridge setup command to your clipboard when you click it. Smol never reads the clipboard.
- The browser receives a local proxy auto-configuration script with the routing rules and proxy destinations. It contains no credentials. It does not fetch another configuration from the web.

## Network and app access

Your selected proxy handles matching browser requests and can see connection metadata and unencrypted traffic. Use providers you trust. Direct exceptions bypass the selected proxy. Protected routes do not include an explicit direct fallback. Browser proxy policies, previous connections, protocols outside the proxy and disabling the extension can still affect where traffic goes.

Companion mode requests a local status report while the dashboard is open and periodically while enabled. The native host returns limited server metadata, opaque server IDs, connection state, port, latency, aggregate traffic and control availability. The browser does not receive provider credentials, raw profile labels, subscription URLs or configuration files. Site rules and standalone lists stay in the browser.

The bridge permits status and opening the GUI by default. An explicit installer flag enables shared Watchdog hops and automatic recovery changes. The extension prompts before those changes. The host accepts a fixed set of commands from the registered extension IDs. The installer writes its own files in `~/.local/lib/watchdog-smol` for new installations and reuses the existing directory on upgrades. It writes native messaging registrations under the selected browsers' per-user directories. It creates no service or network listener.

Watchdog manages its own connection tests, speed tests and provider traffic. Standalone uses browser-native retries. Smol adds no telemetry or third-party IP checks.

Import and preview are local. When you confirm **Test** or **Test all**, the separate Linux helper in `~/.local/lib/watchdog-smol-checks` receives only the chosen proxy endpoints and supplied logins, one at a time. It uses curl to request `https://www.gstatic.com/generate_204` through each proxy. Google sees the proxy exit address and request timing. The proxy receives any supplied login even if session sign-in is off. Only a result code returns to the extension. These checks use data and leave browser proxy settings and Watchdog untouched.

## Requested browser permissions

| Permission | Purpose |
| --- | --- |
| `proxy` | Read proxy control status, set routing rules and release them when disabled. |
| `storage` | Save preferences and user-supplied proxy entries locally. |
| `activeTab` | Offer the current page's domain when you invoke the popup. |
| `contextMenus` | Offer per-site actions on HTTP and HTTPS pages. |
| `nativeMessaging` | Talk to the optional Companion bridge and Standalone test helper. |
| `webRequest`, `webRequestAuthProvider` | Handle proxy login challenges. Smol does not record request URLs. |
| All sites (optional) | Requested for session login because any site can trigger a proxy challenge. You can decline and use browser prompts. The permission can outlast the session. Revoke it in your browser’s extension settings to disable automatic login. |
| `alarms` | Refresh the toolbar status while the popup is closed. |

Remove entries and rules in the popup or remove the extension to clear its local data. Remove the optional Linux bridge separately using the [setup guide](README.md).
