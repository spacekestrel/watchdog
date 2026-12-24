## Bring your own proxy

Watchdog Desktop 0.2.0 adds **HTTP CONNECT, HTTPS and SOCKS5** with optional username and password. Mix them with VLESS in one server list. Watchdog checks, ranks and benchmarks them together and can switch between protocols when a route fails. Your apps keep using the same local proxy address.

> 🐕 “Main proxy went bonk. Backup got dis.” — Cheems

### Already using the public beta?

Run the following when you can briefly interrupt your connection.

```sh
watchdog update
watchdog stop && watchdog start
```

Reopen Watchdog. Your existing subscriptions and settings stay in place. Go to **Settings → Manage providers → Add** to paste a proxy privately or import a TXT file. The [provider guide](https://github.com/spacekestrel/watchdog/blob/v0.2.0/README.md#providers) covers mixed lists, bare addresses and credentials.

### First installation

Download **watchdog-desktop.zip** and its detached signature below. Follow the [verification and installation guide](https://github.com/spacekestrel/watchdog/blob/v0.2.0/README.md#install). Install as a regular Linux user with Python 3.11+, OpenSSL 3+ and util-linux. The installer downloads a checksum-pinned Xray build for your CPU.

### Before connecting

- Subscriptions refresh hourly. TXT files import once, so replace a list when you edit it.
- Regular proxies carry TCP traffic only. HTTPS verifies the proxy certificate. Plain HTTP and SOCKS5 can expose passwords on the network. Watchdog keeps credentials in private files in plaintext.
- This beta was tested on Ubuntu x86-64 with Python 3.11 and 3.14 using local servers. Provider-specific options and other platforms may need further testing.
