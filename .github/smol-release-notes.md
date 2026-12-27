**Use your own proxies in Chrome or Firefox.** Choose which sites go through a proxy, switch servers from the toolbar, or follow Watchdog Desktop on Linux. Browser routing starts off.

### Pick a download

| What you want | Download | How to start |
| --- | --- | --- |
| Chrome only | [Chrome ZIP](https://github.com/spacekestrel/watchdog/releases/download/smol-v0.1.0/watchdog-smol-chrome.zip) | Extract the ZIP. Open `chrome://extensions`, enable **Developer mode** and choose **Load unpacked**. Select the folder containing `manifest.json`. |
| Firefox only | [Firefox ZIP](https://github.com/spacekestrel/watchdog/releases/download/smol-v0.1.0/watchdog-smol-firefox.zip) | Keep the ZIP intact. Open `about:debugging#/runtime/this-firefox` and choose **Load Temporary Add-on**. Allow private windows in `about:addons`. Repeat the temporary installation after a restart. |
| Both browsers, Companion or proxy tests | [Complete bundle](https://github.com/spacekestrel/watchdog/releases/download/smol-v0.1.0/Watchdog-Smol-0.1.0.zip) | Extract once. Use the `chrome` folder or the Firefox ZIP inside. See the included README for the optional Linux helpers. |

### Choose how to connect

- **Standalone** works without Watchdog Desktop. Paste your provider’s details, drop a TXT or CSV file, or enter them manually. Review the addresses before saving. Mark residential or pay-per-GB proxies to skip bulk tests and automatic backup use.
- **Companion** follows a connected Watchdog Desktop installation, including VLESS and subscription profiles. The optional Linux bridge starts with shared controls disabled. If you enable those controls, a confirmed switch affects all apps following Watchdog Desktop.

This beta uses manual installation. Smol has its own release cycle and leaves the Watchdog Desktop version unchanged.

[Setup guide](https://github.com/spacekestrel/watchdog/blob/smol-v0.1.0/smol/README.md) · [Privacy and permissions](https://github.com/spacekestrel/watchdog/blob/smol-v0.1.0/smol/PRIVACY.md) · [Testing](https://github.com/spacekestrel/watchdog/blob/smol-v0.1.0/smol/TESTING.md)
