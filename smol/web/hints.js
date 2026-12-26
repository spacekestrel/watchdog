// SPDX-License-Identifier: MPL-2.0
'use strict';
// Each screen explains the choices in front of the user. No navigation or tracking.
const Hints = {
  choose: [
    'Which one fits?',
    [
      [
        'I already use Watchdog',
        'Pick Companion. A small helper called the bridge links Smol to the app on your computer.',
      ],
      [
        'I have a proxy address',
        'Pick Standalone. Paste the address your provider gave you. Switching here only affects this browser.',
      ],
      [
        'I have neither',
        'You need your own proxy to get started. Smol does not supply servers or sell access.',
      ],
    ],
  ],
  setup: [
    'Linking the app',
    [
      [
        'What is the bridge?',
        'A local helper that lets the browser ask Watchdog for its status. Install it once, without sudo.',
      ],
      [
        'Do I need shared controls?',
        'Leave them off to follow Watchdog without changing its server. You can run the installer again to change this.',
      ],
      [
        'Still waiting?',
        'Reopen Smol after installing. Some packaged browsers restrict local helpers. Standalone works without one.',
      ],
    ],
  ],
  companion: [
    'Using Watchdog',
    [
      [
        'Browser proxy',
        'Turn it on to send matching sites through Watchdog. Off restores your browser settings, which might already use a proxy. Watchdog keeps running.',
      ],
      [
        'Find & switch or Servers?',
        'The first tests alternatives for you. Servers lets you pick one yourself. Either can change the connection for every app following Watchdog.',
      ],
      [
        'Reading the card',
        'The short ID distinguishes servers in the same country. A lower delay means a quicker reply. The arrows show downloads and uploads across all Watchdog apps.',
      ],
    ],
  ],
  standalone: [
    'Using your proxies',
    [
      [
        'How do I start?',
        'Add an address, choose a proxy, then turn on Browser proxy. The switch only affects this browser. Off restores your previous settings.',
      ],
      [
        'What does “on” mean?',
        'Your browser is set to use the proxy for matching sites. Smol cannot tell whether it answered. Reload the page to try it.',
      ],
      [
        'What if it stops working?',
        'Add a second proxy and turn on Backup proxies. The browser can retry the others in order. The card still shows your first choice.',
      ],
    ],
  ],
  pool: [
    'Choosing a server',
    [
      [
        'Which one should I pick?',
        'Choose a country you need, or look for a higher score. A lower delay in milliseconds means a quicker reply.',
      ],
      [
        'Why can’t I pick one?',
        'Watchdog skips blocked servers and those with limited data. If the list is read-only, allow shared controls or switch in the app.',
      ],
      [
        'What changes?',
        'A confirmed switch affects every app using Watchdog, even if Browser proxy is off.',
      ],
    ],
  ],
  proxies: [
    'Your proxy list',
    [
      [
        'Which one is used?',
        'The selected proxy is your first choice. If backups are on, the browser may retry the others in list order.',
      ],
      [
        'Can I change my mind?',
        'Select another proxy, or turn Browser proxy off. You can then remove an address from this list.',
      ],
    ],
  ],
  import: [
    'Adding proxies',
    [
      [
        'Where is the address?',
        'Look for a host and a port in your provider account. Join them like proxy.example.org:8080. Replace both parts with your own details.',
      ],
      [
        'Can I paste several?',
        'Yes. Paste one per line or drop a TXT or CSV file. For CSV, try host,port,username,password,type. If the file picker closes the popup, choose Open in tab first.',
      ],
      [
        'What about passwords?',
        'Paste host:port:user:pass or user:pass@host:port, or enter them under Manual. Use Companion for SOCKS5 logins or VLESS. HTTP sends proxy logins without encryption.',
      ],
      [
        'Is residential a proxy type?',
        'Choose the protocol your provider specifies. Tick Residential or pay per GB to keep these proxies out of bulk tests and automatic backups. Traffic still costs data when selected.',
      ],
      [
        'Do I need to test?',
        'No. The optional Linux helper makes one small request through each proxy you choose to test. Tests never switch your browser.',
      ],
    ],
  ],
  race: [
    'How switching works',
    [
      [
        'How many should I try?',
        'Three is a good start. Watchdog checks up to your limit and switches once. It skips servers marked as blocked or metered.',
      ],
      [
        'Which test?',
        'First working stops as soon as one passes. Fastest tests download speed and can use more data.',
      ],
      [
        'Will anything change now?',
        'Review shows you the plan. A switch starts only when you confirm. Calls or downloads may briefly reconnect.',
      ],
    ],
  ],
  rules: [
    'Picking websites',
    [
      [
        'Just a few sites',
        'Choose Skip the proxy as the default. Add each site with Use proxy. For one site only, the shortcut replaces your saved rules after you confirm.',
      ],
      [
        'Everything except one site',
        'Choose Use the proxy as the default. Enter the site and click Skip proxy. That site may see your normal IP address.',
      ],
      [
        'What does a rule cover?',
        'A rule for example.org includes mail.example.org. A more specific rule wins. Other domains loaded by the same page follow their own rules. Reload after changes.',
      ],
    ],
  ],
};
