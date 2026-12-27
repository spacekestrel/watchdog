# Watchdog Smol privacy and permissions

Smol runs in your browser profile. It has no analytics, advertising, external accounts, remote scripts or crash-reporting service.

## Data on this device

Watchdog Desktop group names, member IDs and the order you pick stay in this browser profile. Browser exports omit these groups. When you turn on a group, Smol sends Watchdog Desktop the group ID, member IDs and ordering mode. Watchdog Desktop saves this active list with its current route so automatic recovery works while the browser is closed. Linked browsers can see the active IDs and order. The group name stays in the browser that saved it. Stop the group before removing the extension if you want to restore the usual backup pool.

- Local extension storage holds your mode, enabled state, routing rules, last companion port and standalone proxy addresses, labels, selection, groups, country labels, last check times, failures and backup preferences. This is ordinary browser storage. Avoid putting secrets in names or addresses.
- Saved rules are shared with private windows where the browser applies these settings. A rule saved from a private page persists in the profile. A pending right-click action holds its domain, command and time in session storage. The popup consumes it on opening and ignores requests older than a minute.
- Pasted text, the selected file and manual fields are parsed in the import screen. Smol retains only the proxy details, name, residential flag and whether a login was supplied in its persistent settings. Back from Review restores the draft from memory. Saving, leaving the import form or closing the popup clears the draft. Your original file and clipboard are separate.
- The optional sign-in controls keep supplied proxy usernames and passwords in extension session storage. Smol answers Basic login challenges only for proxy endpoints eligible for the requested site while Smol controls routing. It ignores website login prompts. **Forget** clears the Smol login. Your browser may cache successful logins or save passwords independently. In Smol 0.2.0 for Firefox, automatic sign-in requires authentication data permission and all-sites access. In Firefox, Smol sends credentials only to HTTPS proxies. Chrome also supports authenticated HTTP proxies. Browsers can prompt for credentials separately. HTTP proxy authentication is unencrypted.
- Smol reads the active tab URL when you open the popup to prefill the domain. Page menu actions use the clicked page's hostname. Smol keeps no browsing log and injects no scripts into websites.
- Copy actions write the selected command, IP, log, addresses or settings to your clipboard. Settings contain website and group names and SHA-256 references to endpoints. Treat them as private. Smol never reads the clipboard.
- The browser receives a local proxy auto-configuration script with the routing rules and proxy destinations. It contains no credentials. It does not fetch another configuration from the web.

- Session storage holds temporary choices with a tab ID and host, the previous routing configuration for undo, and up to 80 activity events. Events omit website names, proxy addresses and credentials. Chrome also puts temporary host choices into its browser-managed proxy script with a three-minute expiry renewed by an alarm. Firefox uses the tab ID on individual requests when a tab choice is active.
- **Limit WebRTC** changes a browser-wide privacy preference independently of the routing switch. It remains in effect until released or the extension is disabled.

## Network and app access

Your selected proxy handles matching browser requests and can see connection metadata and unencrypted traffic. Use providers you trust. Direct exceptions bypass the selected proxy. By default protected routes omit direct fallback. You can explicitly allow a direct retry in Privacy. Browser proxy policies, previous connections, protocols outside the proxy and disabling the extension can still affect where traffic goes.

Opening Smol checks for the local Watchdog Desktop bridge, even when a browser proxy is selected. This reads status without enabling routing. Smol refreshes linked status on Home and in Proxies and checks Watchdog Desktop periodically when routing through it. The native host returns limited server metadata, opaque server IDs, connection state, port, latency, aggregate traffic and control availability. The browser does not receive provider credentials, raw profile labels, subscription URLs or configuration files. Site rules and standalone lists stay in the browser.

The bridge permits status and opening the GUI by default. An explicit installer flag enables shared Watchdog Desktop hops and automatic recovery changes. Selecting a server or toggling a group or Auto-switch sends the change immediately. The host accepts a fixed set of commands from the registered extension IDs. The installer writes its own files in `~/.local/lib/watchdog-smol` for new installations and reuses the existing directory on upgrades. It writes native messaging registrations under the selected browsers' per-user directories. It creates no service or network listener.

Watchdog Desktop manages its own connection tests, speed tests and provider traffic. Standalone uses browser-native retries. Smol adds no telemetry. Selecting **Check proxy IP** sends a request to `https://www.cloudflare.com/cdn-cgi/trace` through the configured primary using the checks helper. Cloudflare sees the exit IP and request time. The helper returns the IP and country to the open popup. There is no direct retry.

Import and preview are local. When you choose **Test**, **Test all** or **Test proxies**, the separate Linux helper in `~/.local/lib/watchdog-smol-checks` receives only the chosen proxy endpoints and supplied logins, one at a time. It uses curl to request `https://www.gstatic.com/generate_204` through each proxy. Google sees the proxy exit address and request timing. Smol asks for confirmation before testing multiple proxies, testing a proxy marked pay-per-GB or sending a proxy login. A confirmed test can use an imported login even if session sign-in is off. Smol 0.2.0 for Firefox asks for authentication data permission before passing HTTPS proxy credentials to the helper. Smol skips HTTP passwords in Firefox. Connection tests return a status code. Smol times the response. Tests use data and can reorder a group set to **Lowest ping**. They do not change Watchdog Desktop.

## Data permissions in Firefox (Smol 0.2.0)

- **Browsing activity** covers the requests that Firefox routes through the provider you choose. Routing starts off. The developer runs no proxy and receives no browsing history.
- **Authentication information** is optional. Smol requests it if you choose to use an HTTPS proxy login for a test or automatic sign-in. Declining leaves the option to save just the addresses. Revoking this permission clears Smol’s session logins.

## Requested browser permissions

| Permission | Purpose |
| --- | --- |
| `proxy` | Read proxy control status, set routing rules and release them when disabled. |
| `storage` | Save preferences and user-supplied proxy entries locally. |
| `activeTab` | Offer the current page's domain when you invoke the popup. |
| `contextMenus` | Offer per-site actions on HTTP and HTTPS pages. |
| `nativeMessaging` | Talk to the optional Companion bridge and Standalone test helper. |
| `webRequest`, `webRequestAuthProvider` | Handle proxy login challenges. Smol does not record request URLs. |
| `privacy` (optional) | Limit WebRTC by restricting non-proxied UDP. |
| All sites (optional) | Firefox uses this for temporary tab routing. Both browsers request it for session login because any site can trigger a proxy challenge. You can decline and use browser prompts. The permission can outlast the session. Revoke it in your browser’s extension settings to disable automatic login. |
| `alarms` | Refresh the toolbar status while the popup is closed. |

Remove entries and rules in the popup or remove the extension to clear its local data. Remove the optional Linux bridge separately using the [setup guide](README.md).
