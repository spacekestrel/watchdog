// SPDX-License-Identifier: MPL-2.0
'use strict';
// Use the label for assistive technology and keep the visible tip short.
const hints = {
  home: [
    'Hop',
    'Hop changes your proxy. The big switch pauses or resumes Smol across the browser.',
  ],
  first: ['Getting started', 'Add your own proxies or follow the Watchdog app on this computer.'],
  library: [
    'Proxies',
    'Use + Add to import browser proxies. Choose New group to create a backup list. Saved groups appear below your proxies.',
  ],
  groupSource: [
    'New group',
    'Choose Watchdog for all linked apps, or browser proxies for specific sites. Each group uses one list.',
  ],
  desktopEditor: [
    'Backup order',
    'Fastest first sorts by delay. Untested servers come last. Choose My order to move servers with the arrows. Saving won’t switch servers.',
  ],
  desktopGroup: [
    'Watchdog groups',
    'Click a name for details. Turn a group off to edit it. Turn on one group to limit backups to those servers for every app following Watchdog.',
  ],
  appServers: [
    'Watchdog servers',
    'Switching affects every app using Watchdog. You’ll confirm first. Refresh only updates the list.',
  ],
  servers: [
    'Browser proxies',
    'These proxies work only in this browser. Choose Use to pick which sites use one.',
  ],
  groups: [
    'Browser groups',
    'If a proxy can’t connect, the browser tries the next one in the group.',
  ],
  editor: [
    'Which order?',
    'Fastest first uses recent test times. Choose My order to move proxies with the arrows.',
  ],
  rules: [
    'Which rule wins?',
    'Temporary choices win. Next comes the most specific site rule, then the browser default.',
  ],
  pick: [
    'Choose a proxy',
    'Shared switches change every linked app. Choose a browser proxy, a group or the Watchdog app to set a browser rule.',
  ],
  applyTo: [
    'Where does it apply?',
    (firefox
      ? 'This tab only follows you as you browse the tab.'
      : 'A temporary choice covers this site in all tabs until you close the original tab.') +
      ' Saved sites include subdomains. All websites keeps saved exceptions.',
  ],
  backups: [
    'Automatic backups',
    'The browser tries another proxy if it can’t connect. Login or website errors may not trigger a retry.',
  ],
  pc: [
    'Follow or switch?',
    'Follow app uses Watchdog’s connection in this browser. Use Hop to switch servers for all linked apps.',
  ],
  auto: ['Auto-switch', 'If a server fails, Watchdog tries a backup for every app following it.'],
  inspect: [
    'Exit IP',
    'Check asks what IP a website sees through your first proxy. A backup or rotating proxy can change it.',
  ],
  add: [
    'Adding proxies',
    'Paste your list, drop a TXT or CSV file, or enter details manually. Review before saving.',
  ],
  type: [
    'Which proxy type?',
    'Use the type from your provider. Smol detects http://, https:// and socks5:// automatically. Add VLESS in Watchdog.',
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
    'Websites sets where proxies apply. Activity shows recent changes. Watchdog app controls the shared connection.',
  ],
  protect: [
    'If all proxies fail',
    'Blocks direct retries that could reveal your IP. Sites set to No proxy still connect directly.',
  ],
  rtc: [
    'What is WebRTC?',
    'Limits direct connections during calls, even when Smol is paused. If calls fail, try turning this off.',
  ],
  transferPage: [
    'Moving to another browser',
    'Move your proxies first, then your groups and rules. Passwords and Watchdog servers stay here.',
  ],
  details: [
    'Proxy details',
    'Changing the label or country helps you find the proxy. Its connection stays the same.',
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
  const topic = button?.dataset.id || (view === 'privacy' ? 'protect' : view);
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
