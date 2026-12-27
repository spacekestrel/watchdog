// SPDX-License-Identifier: MPL-2.0
'use strict';
const api = typeof browser !== 'undefined' && browser.runtime.getBrowserInfo ? browser : chrome;
const firefox = !!api.runtime.getBrowserInfo;
const browserName = firefox ? 'Firefox' : 'Chrome';
const messages = {
  no_bridge:
    'Smol can’t reach Watchdog Desktop. Check that it’s running and linked to this browser.',
  install_watchdog: 'Install Watchdog Desktop on this computer first.',
  bridge_error: 'Smol can’t read Watchdog Desktop’s status. Check the browser connection.',
  read_only: 'Allow control in Settings → Watchdog Desktop.',
  need_private:
    'Firefox needs permission for private windows. Open about:addons → Watchdog Smol → Run in Private Windows → Allow. This affects both window types.',
  conflict: 'Another extension or browser policy controls proxy settings.',
  stopped: 'Connect to a working server in Watchdog Desktop first.',
  bad_host: 'Enter a website like example.org or paste a web link.',
  local: 'Addresses on this computer always skip the proxy.',
  bad_port: 'Enter a port between 1 and 65535.',
  busy: 'Watchdog Desktop is busy. Try again shortly.',
  rule_limit: 'You can save up to 200 rules.',
  confirm: 'Choose a server in Hop first.',
  no_eligible_alternative: 'No other servers match. Try another country or add a server.',
  no_passing_alternative: 'None of the other servers worked. Check Watchdog Desktop and try again.',
  blocked_country: 'That country is blocked in Watchdog Desktop.',
  switch_failed: 'Couldn’t switch servers. Open Watchdog Desktop to see which one is in use.',
  active: 'Pause Smol before changing modes.',
  in_use: 'Select another proxy or pause Smol before removing this one.',
  duplicate: 'This proxy appears twice or is already saved. Remove that line and retry.',
  credentials: 'Remove the username and password. HTTP and HTTPS can ask you to sign in later.',
  protocol: 'Add VLESS servers in Watchdog Desktop, then follow it in Smol.',
  format: 'Use an address and port like proxy.example.org:8080. Leave out paths and passwords.',
  label: 'Choose a name up to 64 characters.',
  proxy_limit: 'Save up to 100 proxies at a time.',
  no_proxy: 'Add a proxy first.',
  login_permission: 'Login permission is off. You can save the address without automatic sign-in.',
  gateway: 'Use just one login per host and port.',
  unavailable: 'Proxy settings are unavailable. Check your browser permissions.',
  storage: 'Could not save your settings. Your previous configuration was restored.',
  setting_error: 'Unable to apply this browser setting. Check extension permissions.',
};
const ms = (n) => (Number.isFinite(n) ? Math.round(n) + ' ms' : '—');
const short = (r) => r.id.slice(0, 5).toUpperCase();
function rate(v) {
  let i = 0;
  while (v >= 1024 && i < 3) {
    v /= 1024;
    i++;
  }
  return (
    (v >= 10 || i === 0 ? Math.round(v) : v.toFixed(1)) + ' ' + ['B', 'KiB', 'MiB', 'GiB'][i] + '/s'
  );
}
const shapes = {
  group: 'M12 3 2 8l10 5 10-5ZM2 12l10 5 10-5M2 16l10 5 10-5',
  left: 'M20 12H4m7-7-7 7 7 7',
  right: 'm9 6 6 6-6 6',
  arrow: 'M4 12h16m-7-7 7 7-7 7',
  paw: 'M5 14h2v-3h3V9h4v2h3v3h2v5h-2v1h-3v-1h-4v1H7v-1H5zM2 7h3v4H2zm5-5h4v5H7zm6 0h4v5h-4zm6 5h3v4h-3z',
  help: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4.5 2.6C12.2 12.3 12 13 12 14m0 3h.01',
  stack: 'M3 4h18v6H3zM3 14h18v6H3zM7 7h.01M7 17h.01',
  globe:
    'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M2 12h20M12 2c-5.8 5-5.8 15 0 20 5.8-5 5.8-15 0-20Z',
  backup: 'M12 2 3.5 5v6Q4 18 12 22q8-4 8.5-11V5zM8.5 12l2.5 2.5 5-5',
  desktop: 'M2 4h20v13H2zM12 17v4m-5 0h10',
  switch: 'M3 7h17m-4-4 4 4-4 4M21 17H4m4-4-4 4 4 4',
  search: 'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0M16 16l5 5',
  plus: 'M5 12h14M12 5v14',
  minus: 'M5 12h14',
  more: 'M5 12h.01M12 12h.01M19 12h.01',
  paste: 'M8 5H5v16h14V5h-3M8 3h8v4H8zM9 12h6m-6 4h4',
  edit: 'm4 16 12-12 4 4-12 12-5 1zM14 6l4 4',
  file: 'M5 3h9l5 5v13H5zM14 3v6h5M9 13h6m-6 4h4',
  upload: 'M4 15v5h16v-5M12 15V3m-6 6 6-6 6 6',
  trash: 'M3 6h18M9 6V3h6v3m-9 0 1 15h10l1-15m-8 4v7m4-7v7',
  check: 'm5 12 5 5 9-10',
};
// SPDX-License-Identifier: MPL-2.0
Object.assign(shapes, {
  gear: 'M9 2h6l.6 3.1 2.2 1.2 2.9-.9 2.1 4.1-2.3 2.1v1.1l2.2 2-2.3 4.1-3-.9-1.9 1.1-.6 3H9l-.6-3-2-1.1-3 .9-2.2-4.1 2.3-2v-1.1l-2.3-2.1 2.2-4.1 2.9.9 2.1-1.2zM15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0',
  history: 'M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v5l3 2',
  home: 'M2 12h5l3-8 4 16 3-8h5',
  tune: 'M3 6h7m4 0h7M3 18h3m4 0h11M3 12h11m4 0h3M10 4v4h4V4zM14 10v4h4v-4zM6 16v4h4v-4z',
  route:
    'M7 6a3 3 0 1 1-6 0 3 3 0 1 1 6 0m10 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0M7 6h9a3 3 0 0 1 0 6H8a3 3 0 0 0 0 6h9',
  rules: 'M4 3v12a3 3 0 0 0 3 3h8M4 6h11M12 3l3 3-3 3M12 15l3 3-3 3M20 6h1m-1 12h1',
  tab: 'M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2zM3 9h18M10 4v5',
  close: 'M6 6l12 12M6 18 18 6',
  pause: 'M9 5v14m6-14v14',
  refresh: 'M20 10a8.5 8.5 0 1 0-.8 7M20 4v6h-6',
  bolt: 'M13 2 4 14h7l-1 8 10-13h-7z',
  up: 'm6 15 6-6 6 6',
  down: 'm6 9 6 6 6-6',
  skip: 'M3 3l18 18M6 6a9 9 0 0 0 12 12M10 3a9 9 0 0 1 11 11',
  copy: 'M9 9h12v12H9zM5 15H3V3h12v2',
  lock: 'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3M12 14v3',
});
const $ = (id) => document.getElementById(id);
// All dynamic fields are escaped at interpolation. Check the resulting tree too:
// no links, executable elements, styles, remote resources or event attributes.
function render(target, markup) {
  const tree = new DOMParser().parseFromString(markup, 'text/html').body;
  for (const el of tree.querySelectorAll('*')) {
    if (
      !/^(button|span|div|section|h[123]|sup|p|label|strong|small|b|br|input|textarea|select|option|canvas|svg|path|rect|g|details|summary)$/.test(
        el.localName,
      )
    )
      throw Error('invalid');
    for (const a of el.attributes) {
      if (/^(on|style$|src|href$|xlink|form|action|is$)/i.test(a.name)) throw Error('invalid');
    }
  }
  target.replaceChildren(...tree.childNodes);
}
const esc = (value) =>
  String(value ?? '').replace(
    /[<>"'&]/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const ico = (name, size = 18) =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true" class="i-${name}"><path d="${shapes[name]}"/></svg>`;
const tag = (text, theme = '') => `<span class="pill ${theme}">${esc(text)}</span>`;
const attr = (action, id = '') => `data-action="${action}" data-id="${esc(id)}"`;
const btn = (a, caption, icon = '', cls = '', id = '', disabled = false) =>
  `<button type="button" class="${cls}" ${attr(a, id)} ${disabled ? 'disabled' : ''}>${icon ? ico(icon, 17) : ''}${esc(caption)}</button>`;
const ib = (a, title, name, id = '') =>
  `<button type="button" class="icon" aria-label="${esc(title)}" title="${esc(title)}" ${attr(a, id)}>${ico(name)}</button>`;
const flag = (cc) =>
  cc && cc !== 'XX'
    ? `<span class="flag ${esc(cc)}" role="img" aria-label="${esc(Routes.regions[cc])}">${['DE', 'PL', 'FR', 'JP', 'US', 'GB', 'NL'].includes(cc) ? '' : esc(cc)}</span>`
    : `<span class="flag globe">${ico('globe')}</span>`;
const line = (name, sub = '') =>
  `<span class="label"><strong>${esc(name)}</strong>${sub ? `<small>${esc(sub)}</small>` : ''}</span>`;
// Only the host may truncate. Keep the port readable at every width.
function endpoint(p) {
  return `<span class="endpoint" title="${esc(address(p))}"><span>${esc(p.host)}</span><span>:${esc(p.port)}</span></span>`;
}
function proxyLine(p, sub) {
  const title = hasLabel(p) ? esc(p.name) : endpoint(p);
  return `<span class="label proxyLabel"><strong>${title}</strong>${hasLabel(p) ? '<small>' + endpoint(p) + '</small>' : ''}<small>${esc(sub)}</small></span>`;
}
const row = (a, i, title, hint, tail = '', id = '', cls = '') =>
  `<button type="button" class="cell ${cls}" ${attr(a, id)}>${i ? `<span class="tile">${ico(i, 19)}</span>` : ''}${line(title, hint)}${tail}${ico('right', 16)}</button>`;
const toggle = (a, enabled, title, hint) =>
  `<button class="cell" type="button" role="switch" aria-checked="${enabled}" ${attr(a)}>${line(title, hint)}<span class="lever"></span></button>`;
const search = (placeholder) =>
  `<label class="search">${ico('search')}<input id="query" type="search" autocomplete="off" placeholder="${esc(placeholder)}" aria-label="${esc(placeholder)}"></label>`;
const section = (text, extra = '', hint = '') =>
  `<div class="between section"><div class="withHint"><h3>${esc(text)}</h3>${hint ? hintButton(hint) : ''}</div>${extra}</div>`;
const seg = (a, items, selected) =>
  `<div class="segment">${items.map(([id, text]) => `<button type="button" ${attr(a, id)} aria-pressed="${id === selected}">${esc(text)}</button>`).join('')}</div>`;
const field = (label, id, placeholder = '', value = '', attrs = '') =>
  `<label>${esc(label)}<input id="${id}" placeholder="${esc(placeholder)}" value="${esc(value)}" autocomplete="off" spellcheck="false" ${attrs}></label>`;
const note = (text, cls = '') => `<p class="note ${cls}">${esc(text)}</p>`;
let s,
  config,
  live,
  signedIn,
  level,
  active = { id: -1, host: '' },
  pending = false;
const exits = new Map();
const tab = () => s.activeTab;
const route = () => Routes.resolve(s, tab());
const info = (id) => Routes.describe(s, id);
const scopeNames = {
  tab: firefox ? 'This tab only' : 'Temporary site',
  site: 'Website rule',
  all: 'Default connection',
};
const actions = {};
let view = 'home',
  picked = '',
  destination = null,
  selection = '';
let stack = [];
let sceneName = '',
  yay = 0;
const images = {},
  lengths = { work: 125, success: 50, lost: 50, checking: 40, stopped: 1 };
const still = matchMedia('(prefers-reduced-motion: reduce)');
let lastFrame = '',
  lastCanvas;
function animate() {
  const canvas = $('scene');
  if (!canvas || document.hidden) return;
  const time = performance.now(),
    success = yay > time && !still.matches && sceneName === 'work';
  const name = success ? 'success' : sceneName;
  if (!images[name]) {
    images[name] = new Image();
    images[name].src = name + '.png';
  }
  const n = still.matches
    ? 0
    : Math.floor((success ? 2000 + time - yay : time) / 40) % lengths[name];
  if (!images[name].naturalWidth || (canvas === lastCanvas && name + n === lastFrame)) return;
  lastCanvas = canvas;
  lastFrame = name + n;
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, 112, 31);
  ctx.drawImage(images[name], (n % 10) * 112, Math.floor(n / 10) * 31, 112, 31, 0, 0, 112, 31);
}
function sky(name) {
  sceneName = name;
  return '<div class="sky"><canvas id="scene" width="112" height="31" aria-hidden="true"></canvas></div>';
}
let undoAction;
function toast(text, undo) {
  const n = $('notice');
  clearTimeout(toast.timer);
  undoAction = undo;
  render(n, `<span>${esc(text)}</span>${undo ? btn('undo', 'Undo', '', 'link') : ''}`);
  n.hidden = false;
  toast.timer = setTimeout(
    () => {
      n.hidden = true;
      undoAction = null;
    },
    undo ? 5000 : 3000,
  );
}
function modal(title, content, confirm = '', go = null) {
  hideHint();
  const d = $('dialog');
  render(
    d,
    `<div class="between"><h2 id="modalHeading">${esc(title)}</h2>${ib('close', 'Close', 'close')}</div>${content}<p role="alert" id="problem" hidden></p>${confirm ? `<div class="split">${btn('close', 'Cancel')}${btn('confirm', confirm, '', 'primary')}</div>` : ''}`,
  );
  modal.go = go;
  if (!d.open) d.showModal();
  d.scrollTop = 0;
}
function warn(text) {
  if (!$('dialog').open) return toast(text);
  $('problem').hidden = false;
  $('problem').textContent = text;
}
function domain(raw) {
  const str = raw.trim().replace(/^\*\./, '');
  const h = Core.site(/^https?:\/\//i.test(str) ? str : 'https://' + str);
  if (!h || !h.includes('.') || str.includes('@'))
    throw Error('Use a website such as video.example.');
  return h;
}
function header() {
  const local = {
    library: 'Proxies',
    settings: 'Settings',
    groupSource: 'New group',
    editor: edit?.id ? 'Edit group' : 'New group',
    desktopEditor: !deskEdit?.id
      ? 'New group'
      : !live?.ok || sameGroup(deskEdit)
        ? 'Group details'
        : 'Edit group',
  }[view];
  if (local) {
    const right =
      view === 'library'
        ? btn('groups', 'New group', 'group', 'small') + btn('add', 'Add', 'plus', 'primary small')
        : view === 'settings'
          ? ib('home', 'Return home', 'close')
          : groupMenu();
    render($('head'), ib('back', 'Back', 'left') + '<h1>' + local + '</h1>' + right);
    return;
  }
  const home = view === 'home',
    root = home || view === 'first';
  render(
    $('head'),
    `${root ? ico('paw', 24) : ib('back', 'Back', 'left')}<h1>Watchdog <sup>smol</sup></h1>
   ${home ? btn('library', 'Proxies', 'stack', 'libraryLink') + ib('settings', 'Settings', 'gear') : root ? '' : ib('home', 'Return home', 'close')}`,
  );
}
const focused = () => document.activeElement?.closest('button[data-action]');
function draw(keep = false) {
  hideHint();
  const here = $('screen'),
    pos = here.scrollTop;
  here.dataset.view = view;
  $('notice').hidden = true;
  undoAction = null;
  header();

  render(
    here,
    {
      home,
      pick,
      applyTo,
      backups,
      library,
      groupSource,
      desktopEditor,
      rules,
      settings,
      connections,
      activity,
      inspect,
      editor,
      add,
      review,
      first,
      details,
      pc: companion,
      privacy,
      transferPage,
    }[view](),
  );
  if (view === 'add') restoreImport();
  drawGroupBar();
  here.scrollTop = keep ? pos : 0;
  bindHopHover(document.querySelector('#popup .mainAction'));
  animate();
}
function go(next, options = {}) {
  const here = $('screen');
  if ((view === 'review' && next !== 'add') || (view === 'add' && next !== 'review')) clearDraft();
  if (next !== view) stopTests = true;
  if (view === 'review' && next === 'add') {
    draft = [];
    passedOnly = false;
    autoLogin = false;
  }
  let restore;
  if (options.back) restore = stack.pop();
  else if (next === 'home' || next === 'first' || options.root) stack = [];
  else if (!options.replace) {
    const focus = focused();
    stack.push({
      view,
      selection,
      destination,
      pos: here.scrollTop,
      search: $('query')?.value,
      action: focus?.dataset.action,
      id: focus?.dataset.id,
    });
  }
  if (restore) {
    selection = restore.selection;
    destination = restore.destination;
  }
  if (view === 'pick' && next !== 'add') recentImports = [];
  if (view === 'pick' && options.back) destination = null;
  view = next;
  if (next === 'home' || options.root) {
    destination = null;
    selection = '';
  }
  draw();
  if (restore?.search && $('query')) {
    $('query').value = restore.search;
    $('query').dispatchEvent(new Event('input', { bubbles: true }));
  }
  if (restore) here.scrollTop = restore.pos;
  const previous =
    restore?.action &&
    Array.from(here.querySelectorAll('button[data-action]')).find(
      (el) => el.dataset.action === restore.action && el.dataset.id === restore.id,
    );
  (previous || here).focus({ preventScroll: true });
  if (!still.matches) {
    here.getAnimations().forEach((a) => a.cancel());
    here.animate(
      [
        {
          opacity: 0.35,
          transform: 'translateX(' + (options.back || next === 'home' ? -18 : 18) + 'px)',
        },
        { opacity: 1, transform: 'translateX(0)' },
      ],
      { duration: 185, easing: 'cubic-bezier(.15,.7,.25,1)' },
    );
  }
}
function back() {
  const prev = stack.at(-1);
  if (prev) go(prev.view, { back: true });
  else if (view !== 'home' && view !== 'first') go('home');
}
function leaveScreen() {
  if ($('groupBar').hidden) return back();
  modal('Discard edits?', note('Your changes to this group won’t be saved.'), 'Discard', back);
}
function rules() {
  const entries = [...s.rules.entries()];
  const overrides = s.tabs.filter((t) => t.override);
  const policy = (name, id, which, key) => {
    const a = info(id);
    return `<div class="ruleBox"><button class="cell" ${attr(which, key)}>${a.id === 'direct' ? ico('skip') : flag(a.cc)}${line(name, a.name)}${ico('edit', 16)}</button>${which !== 'default-rule' ? ib(which === 'site-rule' ? 'remove-site' : 'remove-tab', 'Clear ' + name, 'trash', key) : ''}</div>`;
  };
  return `<div class="between">${headingHelp('Website rules', 'rules')}${btn('site-new', 'Add rule', 'plus', 'small primary')}</div>
    ${note('Choose how ' + browserName + ' connects to each website.')}
    ${firefox && tab().host && !tab().override ? '<div class="panel">' + row('tab-rule', 'tab', 'Just this tab', 'Choose a connection until you close this tab.', '', tab().id) + '</div>' : ''}
    ${overrides.length ? section(firefox ? 'Until these tabs close' : 'Temporary rules · All tabs') + '<div class="panel">' + overrides.map((t) => policy(t.title, t.override, 'tab-rule', t.id)).join('') + '</div>' : ''}
    ${section('Saved rules')}<div class="panel">${entries.length ? entries.map(([host, id]) => policy(host, id, 'site-rule', host)).join('') : note('No site rules yet.')}</div>
    ${section('Everything else')}<div class="panel">${policy('Default connection', s.defaultId, 'default-rule', '')}</div>
    ${section('Check a website')}<input id="tester" type="text" placeholder="Enter a domain or link" aria-label="Check saved rules for a site"><div id="testSummary" role="status"></div>${note('Checks saved rules only. Smol won’t visit the site.')}`;
}
function chooseFor(type, host = '', whichTab = tab().id) {
  const savedOnly = type === 'all' && view === 'connections';
  showEveryServer = false;
  recentImports = [];
  destination = type ? { type, host, whichTab, savedOnly } : null;
  go('pick');
}
function first() {
  return `<h2>How would you like to connect?</h2>${sky('work')}
  <div class="panel">${row('add', 'stack', 'Add my own proxies', 'Paste text, drop a file or enter an address.')}
  ${row('onboard-pc', 'desktop', 'Use Watchdog Desktop', 'Use the same server as your computer, including VLESS.')}</div>
  ${note('Smol starts paused. You’ll need your own proxies.')}`;
}
Object.assign(actions, {
  close: () => $('dialog').close(),
  confirm: () => {
    const go = modal.go;
    $('dialog').close();
    return go?.();
  },
  back: leaveScreen,
  home: () => go(!s.enabled && !s.servers.length && s.defaultId === 'direct' ? 'first' : 'home'),
  undo: () => undoAction?.(),
  library: () => {
    showEveryServer = false;
    if (live?.ok) folded.delete('app');
    go('library');
  },
  websites: () => go('rules'),
  activity: () => go('activity'),
  privacy: () => go('privacy'),
  backups: () => go('backups'),
  transferPage: () => go('transferPage'),
  change: () => chooseFor(),
  choose: (id) => chooseProxy(id),
  apply: (which) => applyChoice(which),
  inherit: () => inheritChoice(),
  'site-rule': (host) => chooseFor('site', host),
  'tab-rule': (id) => chooseFor('tab', '', Number(id)),
  'default-rule': () => chooseFor('all'),
  'remove-tab': (id) => clearRoute('tab', Number(id)),
  'remove-site': (host) => clearRoute('site', null, host),
  'site-new': () =>
    modal(
      'New website rule',
      field('Website', 'newSite', 'example.org') +
        note('A rule for example.org also covers shop.example.org.'),
      'Choose connection',
      () => {
        try {
          chooseFor('site', domain($('newSite').value));
        } catch {
          toast('Enter a website like example.org.');
        }
      },
    ),
  power: powerSwitch,
  'onboard-pc': () => actions.pc(),
});
function start() {
  document.addEventListener('click', async (e) => {
    const button = e.target.closest('button[data-action]');
    if (!button || button.disabled) return;
    const fn = actions[button.dataset.action];
    if (!fn || pending) return;
    const toggle = button.matches('[role=switch]');
    if (toggle) button.setAttribute('aria-busy', 'true');
    try {
      await fn(button.dataset.id, button);
    } catch (e) {
      problem(e);
    } finally {
      if (toggle) button.removeAttribute('aria-busy');
    }
  });
  document.addEventListener('input', (e) => {
    if (e.target.id === 'deskName' || e.target.id === 'groupName') updateGroupBar();
    if (e.target.id === 'query') {
      const q = e.target.value.trim();
      if (view === 'pick') render($('options'), choices(q));
      if (view === 'library') updateLibrary();
      if (view === 'desktopEditor') filterDesktop(q);
    }
    if (e.target.id === 'tester') {
      try {
        const h = domain(e.target.value),
          rule = Routes.siteRule(s, h),
          a = info(rule.id);
        const description = a.id === 'direct' ? 'connect directly' : 'use ' + a.name;
        const reason =
          rule.scope === 'all'
            ? ' (default connection)'
            : rule.host !== h
              ? ' (rule for ' + rule.host + ')'
              : '';
        $('testSummary').textContent =
          h + ' would ' + description + reason + (s.enabled ? '.' : ' when Smol resumes.');
      } catch {
        $('testSummary').textContent = e.target.value ? 'Enter a valid website.' : '';
      }
    }
  });
  document.addEventListener('keydown', (e) => {
    if ($('dialog').open) {
      if (e.key === 'Enter' && e.target.tagName === 'INPUT')
        $('dialog').querySelector('[data-action="confirm"]')?.click();
      return;
    }
    if (e.key === '?' && !e.target.matches?.('input,textarea,select')) {
      e.preventDefault();
      if (!e.repeat) screenHint();
      return;
    }
    if (e.key === 'Escape') {
      if ($('groupMenu')?.matches(':popover-open')) return;
      if (hideHint()) {
        e.preventDefault();
        return;
      }
      if (e.target.type === 'search' && e.target.value) return;
      if (view !== 'home' && view !== 'first') e.preventDefault();
      leaveScreen();
      return;
    }
    if (
      view !== 'home' ||
      e.ctrlKey ||
      e.altKey ||
      e.metaKey ||
      !s.keys ||
      ['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)
    )
      return;
    const shortcuts = {
      1: actions.home,
      2: actions.library,
      3: actions.websites,
      4: actions.activity,
      r: actions.change,
    };
    shortcuts[e.key]?.();
  });
  $('dialog').addEventListener('close', () => {
    if (!$('dialog').open) {
      $('dialog').replaceChildren();
      modal.go = null;
    }
  });
  boot().catch(problem);
  setInterval(animate, 40);
  setInterval(poll, 3500);
}
window.addEventListener('DOMContentLoaded', start);

Object.assign(messages, {
  group_active: 'Stop using the group before editing or removing it.',
  group_changed: 'The group changed elsewhere. Refresh Watchdog Desktop and try again.',
  group_failed: 'Couldn’t activate this group. Refresh the list and check the selected servers.',
  group_upgrade: 'Update Watchdog Desktop and reinstall its browser connector to use groups.',
  auto_paused: 'Enable Auto-switch in Watchdog Desktop first.',
  bad_group: 'Choose a new name and at least two proxies that don’t charge by data usage.',
  no_tab: 'Open a normal website, then click the Smol icon there.',
  rtc_unavailable: 'Your browser or another extension controls this WebRTC setting.',
  expired: 'The settings changed. Open Website rules to see what changed.',
  pause_first: 'Pause Smol and clear temporary choices before restoring settings.',
  in_use: 'Change the default, group or website that uses this item first.',
  tab_permission: 'Allow website access to use a Firefox tab choice.',
  invalid: 'Check the settings and make sure this is the same proxy library.',
  no_checks: 'Install Smol’s optional testing tool to check your proxies.',
  invalid_request: 'Reinstall the testing tool from the latest Smol download.',
});
function problem(e) {
  const text = messages[e.message] || messages.setting_error;
  if (e.message === 'need_private' || e.message === 'no_checks' || e.message === 'invalid_request')
    modal('Setup required', note(text) + (e.message === 'need_private' ? '' : setupGuide(true)));
  else warn(text);
}
async function request(m) {
  const data = await api.runtime.sendMessage(m);
  if (!data || data.error) throw Error(data?.error || 'setting_error');
  return data;
}
function setData(data) {
  ({ config, signedIn, level } = data);
  // A standalone operation omits the app snapshot. An explicit error replaces it.
  if (data.live !== undefined) live = data.live;
  s = Routes.model({ ...data, live }, active);
}
let sequence = 0;
async function send(m, minimumMs = 0) {
  if (pending) throw Error('busy');
  pending = true;
  sequence++;
  $('popup').setAttribute('aria-busy', 'true');
  try {
    const [data] = await Promise.all([
      request(m),
      minimumMs ? new Promise((resolve) => setTimeout(resolve, minimumMs)) : null,
    ]);
    setData(data);
  } finally {
    pending = false;
    $('popup').removeAttribute('aria-busy');
  }
}
async function powerSwitch() {
  const keyboard = $('power').matches(':focus-visible');
  const on = !s.enabled;
  if (on) {
    // A fresh profile still needs a connection before Smol can take control.
    if (
      s.defaultId === 'direct' &&
      ![...s.rules.values(), ...s.tabs.map((t) => t.override)].some((v) => v !== 'direct')
    )
      return chooseFor('all');
    if (s.defaultId === 'app' && !live?.ok) return actions.pc();
  }
  await send({ cmd: 'enable', on });
  go('home');
  if (keyboard) $('power').focus({ preventScroll: true });
}
async function boot() {
  const [a] = await api.tabs.query({ active: true, currentWindow: true });
  if (a) active = { id: a.id, host: Core.site(a.url) };
  await send({ cmd: 'appStatus' });
  const fresh =
    !s.enabled && !s.servers.length && !s.rules.size && !s.tabs.length && !live?.ok && !config.port;
  go(location.hash === '#import' ? 'add' : fresh ? 'first' : 'home', { root: true });
  const { pending: menu } = await api.storage.session.get('pending');
  if (menu) {
    await api.storage.session.remove('pending');
    if (Date.now() - menu.at < 60000) {
      const how = menu.how;
      modal(
        menu.host,
        note(
          {
            only: 'Replace all website rules. All other sites will connect directly.',
            never: 'This site and its subdomains may see your usual IP address.',
            always: 'Use the chosen proxy on this site and subdomains.',
            reset: 'Remove this rule and use the next matching rule or your default connection.',
          }[how] + (s.enabled ? '' : ' Smol will stay paused.'),
        ),
        how === 'only' ? 'Replace rules' : how === 'reset' ? 'Remove rule' : 'Save rule',
        async () => {
          if (!Core.primary(config) && ['always', 'only'].includes(how))
            return chooseFor('site', menu.host);
          await send({ cmd: 'rule', host: menu.host, how });
          go('rules');
        },
      );
    }
  }
}
let polling = false;
async function poll() {
  if (
    !s ||
    polling ||
    pending ||
    !['home', 'library'].includes(view) ||
    document.hidden ||
    $('dialog').open ||
    undoAction ||
    testing ||
    !$('notice').hidden
  )
    return;
  const before = sequence;
  const screen = view;
  if (screen !== 'home' && !live?.ok) return;
  polling = true;
  try {
    const data = await request({ cmd: live?.ok ? 'appStatus' : 'read' });
    if (before !== sequence || view !== screen || $('dialog').open || undoAction || pending) return;
    if (screen !== 'home') {
      const signature = (x) =>
        JSON.stringify([
          x?.ok,
          x?.activeGroup,
          x?.selected?.id,
          x?.controls,
          x?.auto,
          x?.groupSupport,
        ]);
      if (
        signature(live) !== signature(data.live) ||
        JSON.stringify(s.desktopGroups) !== JSON.stringify(data.desktopGroups)
      ) {
        const search = document.activeElement === $('query');
        setData(data);
        redrawServers();
        if (search) $('query')?.focus({ preventScroll: true });
      }
      return;
    }
    const old = route(),
      oldAuto = s.pcAuto,
      oldGroup = s.activeGroup?.id,
      prev = live?.state;
    setData(data);
    const r = route();
    if (
      r.id !== old.id ||
      r.status !== old.status ||
      old.server?.id !== r.server?.id ||
      prev !== live?.state ||
      oldAuto !== s.pcAuto ||
      oldGroup !== s.activeGroup?.id ||
      old.policy.host !== r.policy.host ||
      old.name !== r.name ||
      old.policy.scope !== r.policy.scope ||
      old.list.length !== r.list.length ||
      old.server?.name !== r.server?.name
    )
      draw();
    else if (r.id === 'app' && r.server && $('flow')) {
      document.querySelector('.foot .source').textContent = live?.rates ? 'All apps' : '';
      render($('flow'), traffic());
      document.querySelector('.latency').textContent = 'Ping ' + ms(r.server.ms);
    }
  } catch {
    /* Retry when the background wakes up. */
  } finally {
    polling = false;
  }
}
