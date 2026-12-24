## Set up your proxy, field by field

Give Watchdog an HTTP, HTTPS or SOCKS5 proxy using `watchdog setup --manual`. Follow the [manual setup guide](https://github.com/spacekestrel/watchdog/blob/main/docs/manual-setup.md) to connect your apps. The same fields are available under **M** at first launch or with `watchdog providers add NAME --manual`. Choose Residential mode for pay-per-GB proxies. Watchdog still accepts TXT lists, full proxy addresses and VLESS subscriptions.

## Ask Watchdog what happened

> 🐕 “Finally. Another intelligent being on this computer.” — Cheems

Run `watchdog ai setup` to connect an assistant or install the Watchdog skill. Assistant access stays off by default. Existing installations and the dashboard work without AI.

- Ask for yesterday’s failed checks, compare servers or diagnose the current connection. Scripts can use `--json` on `status`, `rank`, `history` and `doctor`.
- Choose separate permissions for statistics, diagnosis, tests, switching and imports. MCP clients share your grants. Use `watchdog ai disable` to revoke access.
- Drop a list in `~/Downloads/Watchdog/proxies.txt` after enabling imports. Watchdog checks it locally and returns counts. Mark residential plans as metered to skip automatic races.
- Use `watchdog ai ask --preview "Connect to the fastest of three German alternatives"` with a configured local Ollama model to review a proposed command.

See [assistant setup and privacy](https://github.com/spacekestrel/watchdog#ask-watchdog). Keep credentials out of prompts and use client confirmation for actions. The tool permissions do not limit separate shell access.

### Also included since 0.2.0

Press **2 → A**, paste one proxy or a list, then press **Enter** to test. Watchdog checks the routes while your existing connection stays active. Press **S** to save only the working entries or **Enter** to save them and connect to the highlighted one.

- **Ctrl+F** opens separate host, port and login fields. Full URLs select their own protocol. Choose one with **← →** for bare addresses.
- **Ctrl+R** enables Residential mode before import. This skips speed downloads, routine standby checks and bulk scans on those entries. Active checks and failover still use data.
- Watchdog skips duplicate accounts, masks credentials and generates names when needed. It saves dashboard additions in a shared group. Removing the group removes all its entries.

### Upgrading

Run `watchdog update` followed by `watchdog stop && watchdog start` when a short interruption is convenient. Reopen Watchdog before adding proxies. Subscriptions, TXT imports and existing settings stay in place.

### New to Watchdog?

See the [installation guide](https://github.com/spacekestrel/watchdog#install) and [proxy instructions](https://github.com/spacekestrel/watchdog#add-a-proxy-in-the-dashboard). Linux users need Python 3.11+, OpenSSL 3+ and util-linux. Credentials are stored in private files in plaintext. HTTP and SOCKS5 can expose logins on the network. Use a trusted provider and verified HTTPS where available.
