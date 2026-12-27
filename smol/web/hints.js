// SPDX-License-Identifier: MPL-2.0
'use strict';
// Use the label for assistive technology and keep the visible tip short.
const hints = {
  home: ['Hop', 'Use Hop to switch servers. Use Settings to choose how this browser connects.'],
  first: ['Getting started', 'Add your own proxies or follow Watchdog Desktop on this computer.'],
  library: [
    'Proxies',
    'Choose Add to save proxies in this browser. Choose New group to set up backups.',
  ],
  groupSource: [
    'New group',
    'Watchdog Desktop groups apply to all linked apps. Browser groups can apply to one website.',
  ],
  desktopEditor: [
    'Backup order',
    'Lowest ping starts with the quickest response. Untested servers come last. My order lets you move servers with the arrows. Saving won’t switch servers.',
  ],
  desktopGroup: [
    'Watchdog Desktop groups',
    'All apps using Watchdog Desktop share one active group. Turn it off to edit it.',
  ],
  appServers: [
    'Watchdog Desktop servers',
    'Click a server to switch every app using Watchdog Desktop. Refresh only updates the list.',
  ],
  servers: [
    'Browser proxies',
    'Select a proxy, then pick the sites that should use it. Other apps won’t change.',
  ],
  groups: [
    'Browser groups',
    'Group three German proxies together and give the group to one site. If one proxy fails, the browser tries the next.',
  ],
  editor: [
    'Which order?',
    'Lowest ping tries the quickest response first. My order lets you move proxies with the arrows.',
  ],
  rules: [
    'Which rule wins?',
    'Temporary rules come first. A rule for shop.example.org takes priority over example.org. Everything else uses your default connection.',
  ],
  hop: [
    'Hop',
    'Pick a server here. To add one, open Proxies → Add. To change how the browser connects, open Settings.',
  ],
  pick: [
    'Choose a proxy',
    'Follow Watchdog Desktop to use the same server as your computer. Connect directly to skip the proxy.',
  ],
  applyTo: [
    'Where does it apply?',
    (firefox
      ? 'Just this tab applies even when you visit another site.'
      : 'A temporary choice covers this site in all tabs until you close the original tab.') +
      ' Saved rules include subdomains. Changing your default keeps those rules.',
  ],
  backups: [
    'Backup servers',
    'The browser tries another proxy if it can’t connect. Login or website errors may not trigger a retry.',
  ],
  pc: [
    'Follow or switch?',
    'Follow Watchdog Desktop to use its current server in this browser. Hop can change the server for all linked apps.',
  ],
  auto: [
    'Auto-switch',
    'If a server fails, Watchdog Desktop tries a backup for every app following it.',
  ],
  inspect: [
    'Proxy IP',
    'This is the IP a website sees through your first-choice proxy. A backup or rotating proxy can give you a different IP.',
  ],
  add: [
    'Adding proxies',
    'Paste your list, drop a TXT or CSV file, or enter details manually. Review before saving.',
  ],
  type: [
    'Which proxy type?',
    'Smol uses this type when your provider leaves it out. It recognizes http://, https:// and socks5://. Add VLESS in Watchdog Desktop.',
  ],
  meter: [
    'Do I pay by the GB?',
    'Turn this on if your provider charges for data. Smol skips this proxy in groups and bulk tests.',
  ],
  review: [
    'Testing proxies',
    'Tests use data. A pass means the proxy reached the test site. You can save just the ones that passed.',
  ],
  settings: [
    'Settings',
    'Choose your default connection or set a different one for individual websites.',
  ],
  connections: [
    'Browser connection',
    'This is the default for sites without a rule. For example, you can follow Watchdog Desktop everywhere except one site you set to Connect directly.',
  ],
  protect: [
    'If all proxies fail',
    'If all backups fail, this stops the browser from trying your usual connection. Sites set to Connect directly are exempt.',
  ],
  rtc: [
    'What is WebRTC?',
    'Limits direct connections during calls, even when Smol is paused. If calls fail, try turning this off.',
  ],
  transferPage: [
    'Moving to another browser',
    'Move your proxies first, then your groups and rules. Passwords and Watchdog Desktop servers stay here.',
  ],
  details: [
    'Proxy details',
    'Changing a proxy’s name or country helps you find it. The server stays the same.',
  ],
  activity: ['Activity', 'Clearing this session’s history keeps your proxies and site rules.'],
};
function hintButton(key) {
  const title = 'Help · ' + hints[key][0];
  return `<button type="button" class="hint" ${attr('help', key)} aria-label="${esc(title)}">${ico('help', 17)}</button>`;
}
const headingHelp = (title, key) =>
  `<div class="withHint"><h2>${esc(title)}</h2>${hintButton(key)}</div>`;
const explainControl = (control, key) =>
  `<div class="withHint explained">${control}${hintButton(key)}</div>`;
// Render outside the scrolling list so cards and sticky buttons cannot clip a tip.
const tooltip = $('tooltip');
let hintAnchor, hintTimer;
function hideHint() {
  clearTimeout(hintTimer);
  const visible = !tooltip.hidden;
  if (visible) tooltip.hidden = true;
  hintAnchor?.removeAttribute('aria-describedby');
  hintAnchor = null;
  return visible;
}
function showHint(key, anchor) {
  if (!anchor?.isConnected || $('dialog').open || !hints[key]) return;
  hideHint();
  hintAnchor = anchor;
  tooltip.textContent = hints[key][1];
  tooltip.hidden = false;
  anchor.setAttribute('aria-describedby', tooltip.id);
  positionHint();
}
function positionHint() {
  if (!hintAnchor) return;
  if (!hintAnchor.isConnected) return hideHint();
  const box = popupRoot.getBoundingClientRect();
  const rect = hintAnchor.getBoundingClientRect();
  const center = rect.left + rect.width / 2 - box.left - popupRoot.clientLeft;
  const top = rect.top - box.top - popupRoot.clientTop;
  const width = tooltip.offsetWidth;
  const height = tooltip.offsetHeight;
  const left = Math.max(12, Math.min(center - width / 2, popupRoot.clientWidth - width - 12));
  const above = top >= height + 18;
  tooltip.classList.toggle('above', above);
  tooltip.style.left = left + 'px';
  tooltip.style.top = (above ? top - height - 7 : top + rect.height + 7) + 'px';
  tooltip.style.setProperty(
    '--arrow',
    Math.max(12, Math.min(center - left - 1, width - 14)) + 'px',
  );
}
function screenHint() {
  const button = document.activeElement?.closest('.withHint, .shelfTitle')?.querySelector('.hint');
  const topic =
    button?.dataset.id ||
    (view === 'privacy' ? 'protect' : view === 'pick' && !destination ? 'hop' : view);
  const anchor =
    button ||
    document.querySelector('.hint[data-id="' + topic + '"]') ||
    $('head').querySelector('h1');
  if (hintAnchor !== anchor) showHint(topic, anchor);
  else hideHint();
}
actions.help = showHint;

const popupRoot = $('popup');
popupRoot.addEventListener(
  'pointerenter',
  (e) => {
    const button = e.target;
    if (e.pointerType === 'touch' || !button.matches('.hint') || hintAnchor === button) return;
    hideHint();
    hintTimer = setTimeout(() => showHint(button.dataset.id, button), 150);
  },
  true,
);
popupRoot.addEventListener(
  'pointerleave',
  (e) => {
    if (e.pointerType !== 'touch' && e.target.matches('.hint')) hideHint();
  },
  true,
);
popupRoot.addEventListener('focusin', (e) => {
  if (e.target.matches('.hint:focus-visible')) showHint(e.target.dataset.id, e.target);
  else if (e.target !== hintAnchor) hideHint();
});
popupRoot.addEventListener('focusout', hideHint);
document.addEventListener('pointerdown', (e) => {
  if (!e.target.closest('.hint')) hideHint();
});
document.addEventListener('scroll', hideHint, true);
// Firefox can fire window resize on every toolbar popup mutation, including
// showing the tip itself. Only reposition when the panel actually changes size.
new ResizeObserver(positionHint).observe(popupRoot);
window.addEventListener('blur', hideHint);
