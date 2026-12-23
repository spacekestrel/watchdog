Watchdog Desktop brings automatic failover, live traffic charts and server comparisons to Linux. Bring your own HTTPS VLESS subscription. You can combine providers and choose which apps use the local proxy.

### Get started

1. Download **watchdog-desktop.zip** and its **.sig** file below.
2. Follow the [verification and installation guide](https://github.com/spacekestrel/watchdog#install). Install as a regular user with Python 3.11+, OpenSSL 3+ and util-linux.
3. Paste your subscription URL into the hidden prompt, then use the displayed proxy settings in your browser or desktop.

The installer downloads a checksum-pinned Xray build for your CPU. Signed updates are on by default while Watchdog runs. Use `watchdog update --auto off` to disable them.

Tested on Ubuntu x86-64 with Python 3.11 and 3.14. Other Linux platforms and provider-specific options may need further testing.
