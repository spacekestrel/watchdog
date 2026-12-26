// SPDX-License-Identifier: MPL-2.0
'use strict';
const api = typeof browser !== 'undefined' && browser.runtime.getBrowserInfo ? browser : chrome;
const $ = (id) => document.getElementById(id);
const messages = {
  no_bridge: 'Smol can’t reach the Watchdog app. Check the link or use your own proxy list.',
  install_watchdog: 'Install Watchdog with the graphical dashboard first.',
  bridge_error: 'Couldn’t read Watchdog. Check the bridge installation.',
  read_only: 'Open the setup guide to allow shared controls.',
  need_private:
    'Firefox needs permission for private windows. Open about:addons → Watchdog Smol → Run in Private Windows → Allow. This affects both window types.',
  conflict: 'Another extension or browser policy controls proxy settings.',
  stopped: 'Connect to a working server in Watchdog first.',
  bad_host: 'Enter a website like example.org or paste a web link.',
  local: 'Addresses on this computer always skip the proxy.',
  bad_port: 'Enter a port between 1 and 65535.',
  busy: 'Watchdog is busy. Try again shortly.',
  rule_limit: 'You can save up to 200 rules.',
  confirm: 'Review the switch first.',
  no_eligible_alternative: 'No other servers match. Try another country or add a server.',
  no_passing_alternative: 'None of the other servers worked. Check Watchdog and try again.',
  blocked_country: 'That country is blocked in Watchdog.',
  switch_failed: 'Switch failed. Check Watchdog for the current route.',
  active: 'Turn Browser proxy off before changing modes.',
  in_use: 'Select another proxy or turn off routing before removing this one.',
  duplicate: 'This proxy appears twice or is already saved. Remove that line and retry.',
  credentials: 'Remove the username and password. HTTP and HTTPS can ask you to sign in later.',
  protocol: 'Use HTTP, HTTPS or SOCKS5. VLESS requires Companion mode.',
  format: 'Use an address and port like proxy.example.org:8080. Leave out paths and passwords.',
  label: 'Choose a name up to 64 characters.',
  proxy_limit: 'Save up to 100 proxies at a time.',
  no_proxy: 'Add a proxy first.',
  login_permission:
    'Session login needs site access. You can leave it off and use browser prompts.',
  gateway: 'Use just one login per host and port.',
  unavailable: 'Proxy settings are unavailable. Check your browser permissions.',
  storage: 'Could not save your settings. Your previous configuration was restored.',
  setting_error: 'Unable to apply this browser setting. Check extension permissions.',
};
let config,
  signedIn = [],
  live,
  level,
  working = false,
  polling = false,
  current = 'home',
  sequence = 0;
const countries = new Intl.DisplayNames(['en'], { type: 'region' });
const country = (cc) => (cc && /^[A-Z]{2}$/.test(cc) ? countries.of(cc) : 'Country unknown');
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
const sprites = {},
  lengths = { work: 125, busy: 125, idle: 125, success: 50, lost: 50, checking: 40, stopped: 1 };
let pose = 'stopped',
  lastSelection,
  changed = 0,
  painted = '';
const reduce = matchMedia('(prefers-reduced-motion: reduce)');
function animate() {
  if (current !== 'home' || document.hidden) return;
  const time = performance.now(),
    success =
      changed &&
      time - changed < 2000 &&
      !reduce.matches &&
      ['work', 'busy', 'idle'].includes(pose);
  const name = success ? 'success' : pose;
  if (!sprites[name]) {
    const im = new Image();
    im.src = name + '.png';
    sprites[name] = im;
  }
  const frame = reduce.matches
    ? 0
    : Math.floor((success ? time - changed : time) / 40) % lengths[name];
  const image = sprites[name];
  if (!image.naturalWidth || painted === name + frame) return;
  painted = name + frame;
  const ctx = $('scene').getContext('2d');
  ctx.clearRect(0, 0, 112, 31);
  ctx.drawImage(image, (frame % 10) * 112, Math.floor(frame / 10) * 31, 112, 31, 0, 0, 112, 31);
}
setInterval(animate, 40);
function graph(trend) {
  const c = $('graph'),
    g = c.getContext('2d');
  g.clearRect(0, 0, 112, 22);
  c.hidden = !trend?.length;
  if (c.hidden) return;
  const samples = trend.slice(-28),
    max = Math.max(1, ...samples);
  g.fillStyle = '#be9aff';
  samples.forEach((v, i) => {
    const h = 2 + Math.round((19 * v) / max);
    g.fillRect(112 - 4 * (samples.length - i), 22 - h, 3, h);
  });
}
function label(tag, text, cls = '') {
  const el = document.createElement(tag);
  el.className = cls;
  el.textContent = text;
  return el;
}
function toast(text) {
  $('notice').textContent = text;
  $('notice').hidden = !text;
  clearTimeout(toast.timer);
  if (text)
    toast.timer = setTimeout(() => {
      $('notice').hidden = true;
    }, 5600);
}
function ask(title, detail, accept, yes) {
  $('question').textContent = title;
  $('detail').textContent = detail;
  $('accept').textContent = accept;
  $('accept').onclick = () => {
    $('prompt').close();
    yes();
  };
  $('prompt').showModal();
  $('cancel').focus();
}
$('cancel').onclick = () => $('prompt').close();
let activeSite = '',
  setupFrom = 'choose',
  importFrom = 'home';
$('help').onclick = () => {
  const key =
    current === 'home'
      ? config.mode
      : current === 'pool' && config.mode === 'standalone'
        ? 'proxies'
        : current;
  const [title, entries] = Hints[key];
  $('guideTitle').textContent = title;
  $('tips').replaceChildren(
    ...entries.flatMap(([heading, body]) => [label('strong', heading), label('p', body)]),
  );
  $('guide').showModal();
  $('gotIt').focus();
};
$('gotIt').onclick = () => $('guide').close();
function page(name) {
  if (current === 'import' && name !== 'import') resetImport();
  if (name === 'import') {
    importFrom = current === 'pool' ? 'pool' : 'home';
    resetImport();
  }
  if (name === 'race') prepareRace();
  if (name === 'pool') $('search').value = '';
  current = name;
  document.querySelectorAll('main>section').forEach((el) => {
    el.hidden = el.id !== name;
  });
  $('back').hidden = name === 'home' || (name === 'choose' && !!live?.error && !config.enabled);
  $('mode').hidden = name !== 'home';
  $('notice').hidden = true;
  window.scrollTo(0, 0);
  render();
  const heading = document.querySelector('#' + name + ' h2');
  heading.tabIndex = -1;
  heading.focus({ preventScroll: true });
}
function show(data) {
  if (data.error) throw Error(data.error);
  ({ config, live, level } = data);
  signedIn = data.signedIn || [];
  $('help').disabled = false;
  $('mode').disabled = false;
  $('mainPanel').inert = false;
  render();
}
async function request(m) {
  return api.runtime.sendMessage(m);
}
async function send(m, next, success) {
  if (working) return;
  sequence++;
  working = true;
  $('mode').disabled = true;
  $('back').disabled = true;
  $('help').disabled = true;
  $('notice').hidden = true;
  if (m.cmd === 'desktop' && m.request.action === 'hop') {
    page('home');
    pose = 'checking';
    $('status').textContent = 'Checking alternatives…';
  }
  $('mainPanel').inert = true;
  try {
    show(await request(m));
    if (next) page(next);
    if (success) toast(success);
    return true;
  } catch (e) {
    render();
    toast(messages[e.message] || 'Action failed. Check your connection and permissions.');
    return false;
  } finally {
    working = false;
    $('back').disabled = false;
    $('help').disabled = false;
    $('mode').disabled = false;
    $('mainPanel').inert = false;
  }
}
async function refresh() {
  if (working || polling || document.hidden) return;
  const n = sequence;
  polling = true;
  try {
    const result = await request({ cmd: 'read' });
    if (n === sequence) show(result);
  } catch {
    if (n === sequence) toast('Unable to reach the extension. Reopen Watchdog Smol.');
  } finally {
    polling = false;
  }
}

function siteSummary() {
  const count = config.rules.filter((r) => r.proxy === (config.scope === 'listed')).length;
  if (config.scope === 'listed') return count ? 'Only listed sites' : 'No sites selected';
  return count ? 'All sites except those you skip' : 'All sites';
}
function hasNoSites() {
  return config.scope === 'listed' && !config.rules.some((r) => r.proxy);
}
function plan(host) {
  const through = Core.route({ ...config, enabled: true }, host);
  if (!config.enabled) return through ? 'Would use proxy' : 'Would skip proxy';
  if (level !== 'controlled_by_this_extension') return 'Check settings';
  return through ? 'Set to use proxy' : 'Set to skip proxy';
}
function render() {
  if (!config) return;
  const desktop = config.mode === 'companion',
    active = config.enabled;
  const owned = level === 'controlled_by_this_extension';
  const emptyList = hasNoSites(),
    p = Core.selected(config);
  const empty = !desktop && !p;
  const broken = desktop && !!live?.error;
  const readOnly = desktop && !broken && !live?.controls;
  const many = config.proxies.length > 1;
  $('mode').textContent = desktop ? 'Companion' : 'Standalone';
  $('mode').setAttribute(
    'aria-label',
    'Change connection mode. Current mode is ' + $('mode').textContent,
  );
  for (const name of ['companion', 'standalone']) {
    $(name).setAttribute('aria-pressed', String(!broken && config.mode === name));
    $(name).disabled = active && config.mode !== name;
  }
  $('modeHint').textContent = active
    ? 'Turn off Browser proxy on the main screen before switching modes.'
    : 'Your browser settings stay the same until you turn on Browser proxy.';
  $('returnHome').hidden = !active;
  $('routing').hidden = empty;
  $('enabled').checked = active;
  $('browserNote').textContent =
    active && !owned ? 'Smol can’t control these settings' : siteSummary();
  $('scopeNote').textContent = config.rules.length + ' saved';
  $('tabNote').hidden = !activeSite;
  if (activeSite) $('tabNote').textContent = plan(activeSite) + ' · ' + activeSite;
  $('scope').value = config.scope;
  $('ruleNote').textContent =
    (active
      ? 'Reload the page after changes. '
      : 'Browser proxy is off. Rules apply when you turn it on. ') +
    'Sites that skip the proxy may see your normal IP.';
  $('group').hidden = empty || broken;
  $('affects').textContent = desktop ? 'All Watchdog apps' : 'This browser only';
  $('launch').hidden = !desktop;
  $('add').hidden = desktop;
  $('setupLink').hidden = !readOnly && !broken;
  $('setupLink').textContent = broken ? 'Set up Companion' : 'How to enable shared controls';
  $('backups').hidden = empty || broken;
  $('servers').hidden = empty || broken;
  $('hop').hidden = readOnly || broken;
  $('hop').disabled = false;
  $('servers').textContent = desktop ? (readOnly ? 'View servers' : 'Servers') : 'My proxies';
  $('server').title = '';
  $('speeds').title = '';
  let warning =
    level === 'need_private'
      ? messages.need_private
      : level === 'unavailable'
        ? messages.unavailable
        : !owned && level !== 'controllable_by_this_extension'
          ? messages.conflict
          : '';
  let status = active ? 'Browser proxy on' : 'Browser proxy off',
    tone = active ? 'ok' : '';
  if (active && !owned) {
    status = 'Check browser settings';
    tone = 'bad';
  }
  if (desktop) {
    const sel = live?.selected,
      ok = ['verified', 'unverified'].includes(live?.state);
    const pending = ['pending', 'starting', 'waking'].includes(live?.state);
    const running = ok && active && owned && config.port === live.port && !emptyList;
    $('launch').disabled = broken;
    $('latency').textContent = ok && Number.isFinite(live.ms) ? 'Delay ' + ms(live.ms) : '';
    $('server').textContent = sel
      ? country(live.cc || sel.cc) + ' · ' + short(sel)
      : broken
        ? 'Link Watchdog'
        : 'No active server';
    $('protocol').textContent = sel?.protocol || '';
    if (sel && lastSelection && lastSelection !== sel.id) changed = performance.now();
    lastSelection = sel?.id;
    const speeds = $('speeds');
    if (ok && live.rates) {
      speeds.replaceChildren(
        document.createTextNode('All apps  '),
        label('span', '↓ ' + rate(live.rates[0])),
        label('span', '↑ ' + rate(live.rates[1])),
      );
      speeds.title = 'Downloads and uploads across all Watchdog apps';
    } else
      speeds.textContent = broken
        ? 'Waiting for the Watchdog app'
        : pending
          ? 'Watchdog is checking the connection…'
          : !ok
            ? 'Watchdog needs a connection'
            : live.total +
              (live.total === 1 ? ' server' : ' servers') +
              ' · ' +
              (live.standby === 1 ? '1 backup ready' : (live.standby || 'No') + ' backups ready');
    graph(ok ? live?.trend : []);
    pose = pending
      ? 'checking'
      : running
        ? live.rates?.some((x) => x > 65536)
          ? 'busy'
          : live.rates?.some(Boolean)
            ? 'work'
            : 'idle'
        : active && !ok
          ? 'lost'
          : 'stopped';
    if (broken) warning = messages[live.error] || messages.bridge_error;
    else if (active && config.port !== live.port)
      warning = 'Watchdog’s address changed. Turn Browser proxy off and back on to reconnect.';
    else if (!ok && !pending)
      warning = active
        ? 'Watchdog is offline. Sites using it may fail to load. Open Watchdog to reconnect.'
        : 'Open Watchdog and connect to a server first.';
    if (active && (!ok || config.port !== live.port)) {
      status = pending
        ? 'Checking Watchdog…'
        : broken
          ? 'Check Watchdog'
          : !ok
            ? 'Watchdog offline'
            : 'Reconnect browser';
      tone = pending ? 'wait' : 'bad';
    } else if (running && live.state === 'unverified') {
      status = 'On · Location unconfirmed';
      tone = 'wait';
    }
    $('enabled').disabled = !active && !ok;
    $('servers').disabled = broken;
    $('hop').disabled = !ok || !live?.controls;
    $('hop').textContent = 'Find & switch';
    $('autoText').textContent = 'Auto-switch';
    $('autoText').append(
      label(
        'small',
        readOnly ? 'Controlled in the Watchdog app' : 'Switch to a backup if this server fails',
      ),
    );
    $('auto').checked = !!live?.auto;
    $('auto').disabled = !live?.controls;
  } else {
    if (p && lastSelection && lastSelection !== p.id) changed = performance.now();
    lastSelection = p?.id;
    $('server').textContent = p?.name || 'Add your first proxy';
    $('server').title = p?.name || '';
    $('protocol').textContent = p?.scheme.toUpperCase() || '';
    $('latency').textContent = p ? 'Port ' + p.port : '';
    $('speeds').textContent = p
      ? config.proxies.length +
        ' saved · ' +
        (p.metered
          ? 'Pay per GB'
          : config.fallback && Core.backups(config).length
            ? 'Showing your first choice'
            : 'Backups off')
      : 'Use your own HTTP, HTTPS or SOCKS5 address';
    graph([]);
    pose = active ? (owned ? 'idle' : 'lost') : 'stopped';
    $('enabled').disabled = !p;
    $('hop').textContent = many ? 'Next proxy' : p ? '+ Add backup' : '+ Add proxy';
    $('servers').disabled = false;
    const eligible = Core.backups(config).length;
    $('autoText').textContent = 'Backup proxies';
    $('autoText').append(
      label(
        'small',
        eligible
          ? 'Try another if the first is unreachable'
          : many
            ? 'Pay-per-GB proxies are never backups'
            : 'Add another proxy to use backups',
      ),
    );
    $('auto').checked = config.fallback;
    $('auto').disabled = !eligible && !config.fallback;
  }
  if (emptyList && !warning && !empty) {
    warning = 'No sites use the proxy. Open Site rules to add one or change the default.';
    if (active) {
      status = 'No sites selected';
      tone = 'wait';
    }
  }
  if (!active && !owned && level !== 'controllable_by_this_extension') $('enabled').disabled = true;
  const ready = !active && !empty && !$('enabled').disabled && !emptyList;
  $('routing').classList.toggle('ready', ready);
  $('hop').classList.toggle('primary', !ready);
  if (!active) {
    $('browserNote').textContent = ready
      ? 'Turn on for ' + siteSummary().toLowerCase()
      : emptyList
        ? 'Choose sites in Site rules'
        : 'Using previous browser settings';
  }
  $('status').textContent = status;
  $('status').dataset.tone = tone;
  $('banner').textContent = warning;
  $('banner').hidden = !warning;
  if (current === 'pool') renderPool();
  if (current === 'rules') renderRules();
  animate();
}
function renderPool() {
  const q = $('search').value.toLowerCase().trim();
  const el = $('entries');
  el.replaceChildren();
  const solo = config.mode === 'standalone';
  $('poolTitle').textContent = solo ? 'My proxies' : 'Watchdog servers';
  $('search').placeholder = solo ? 'Search names or addresses' : 'Search countries or server IDs';
  $('poolDone').hidden = !solo;
  $('unlock').hidden = solo || !!live?.controls;
  if (config.mode === 'standalone') {
    $('total').textContent = String(config.proxies.length);
    $('poolNote').textContent = config.enabled
      ? 'Pick a proxy for this browser. You’ll confirm before it switches.'
      : 'Choose a proxy, then turn on Browser proxy on the main screen.';
    for (const p of config.proxies) {
      if (![p.name, p.id].join(' ').toLowerCase().includes(q)) continue;
      const row = label('div', '', 'row entry'),
        on = p.id === config.selected;
      const pick = label('button', '', 'flat pick');
      pick.append(label('strong', p.name + (on ? ' · Selected' : '')), label('small', p.id));
      row.setAttribute('aria-current', String(on));
      pick.onclick = () => selectProxy(p);
      const del = label('button', 'Remove', 'flat remove');
      del.setAttribute('aria-label', 'Remove ' + p.name);
      del.onclick = () =>
        on && config.enabled
          ? toast(messages.in_use)
          : ask('Remove proxy?', p.name + ' will be removed from this browser.', 'Remove', () =>
              send({ cmd: 'remove', id: p.id }),
            );
      if (p.metered) pick.append(label('small', 'Residential · Pay per GB'));
      row.append(pick);
      if (p.login) {
        const using = signedIn.includes(p.id);
        pick.append(label('small', using ? 'Session login on' : 'Browser sign-in'));
        const login = label('button', using ? 'Forget' : 'Sign in', 'flat signin');
        login.onclick = () => openLogin(p, using);
        row.append(login);
      }
      row.append(del);
      el.append(row);
    }
    if (!el.children.length)
      el.append(
        label(
          'p',
          config.proxies.length ? 'No matching proxies.' : 'Add a single proxy or paste a list.',
        ),
      );
    return;
  }
  const rows = live?.servers || [];
  $('total').textContent = String(live?.total || 0);
  $('poolNote').textContent =
    (live?.total > rows.length ? 'Showing the first 1,000. ' : '') +
    (live?.controls
      ? 'Pick a server for all apps using Watchdog. Higher scores are better. You’ll confirm before switching.'
      : 'You can view servers here. To switch, open Watchdog or enable shared controls.');
  for (const row of rows) {
    const title = country(row.cc) + ' · ' + short(row);
    if (![title, row.cc, row.protocol, row.id].join(' ').toLowerCase().includes(q)) continue;
    const item = label('button', '', 'row entry');
    const left = label('span', '');
    left.append(
      label('strong', title),
      label('small', row.protocol + ' · ' + ms(row.ms) + ' · score ' + Math.round(row.score || 0)),
    );
    const note = row.selected
      ? 'Current'
      : row.blocked
        ? 'Blocked'
        : row.metered
          ? 'Metered'
          : row.ready
            ? 'Standby'
            : live.controls
              ? 'Select'
              : '';
    item.append(left, label('span', note, 'sub'));
    item.setAttribute('aria-current', String(row.selected));
    item.disabled = row.blocked || row.metered || row.selected || !live.controls;
    item.onclick = () => shared({ action: 'hop', id: row.id }, 'Switch to ' + title + '?');
    el.append(item);
  }
  if (!el.children.length) el.append(label('p', 'No matching servers.'));
}
function selectProxy(p) {
  const go = () =>
    send(
      { cmd: 'pick', id: p.id },
      'home',
      config.enabled ? 'Primary proxy changed.' : 'Selected. Enable Browser proxy to connect.',
    );
  if (config.enabled && config.selected !== p.id)
    ask(
      'Switch browser proxy?',
      p.name +
        ' will handle new browser requests. ' +
        (p.metered ? 'Your provider may charge for each GB.' : 'Other apps stay unchanged.'),
      'Switch',
      go,
    );
  else go();
}
function shared(request, title, extra = '') {
  ask(
    title,
    'This affects every app using Watchdog.' +
      (extra ? ' ' + extra : '') +
      (config.enabled ? '' : ' Browser proxy will stay off.'),
    request.action === 'hop' ? 'Switch server' : request.enabled ? 'Turn on' : 'Turn off',
    () =>
      send(
        { cmd: 'desktop', request, confirmed: true },
        'home',
        request.action === 'hop' ? 'Watchdog switched servers.' : 'Auto-switch updated.',
      ),
  );
}

function website(text) {
  const name = text.trim();
  if (/^https?:\/\//i.test(name)) {
    const url = new URL(name);
    if (url.username || url.password) throw Error('bad_host');
    return Core.host(url.hostname);
  }
  return Core.host(name);
}
function previewRule() {
  const target = $('rulePreview'),
    input = $('domain').value;
  if (!input.trim()) {
    target.textContent = 'A rule includes subdomains like mail.example.org.';
    return;
  }
  try {
    const host = website(input);
    target.textContent = Core.loopback(host)
      ? messages.local
      : plan(host) + ' · ' + host + ' and its subdomains';
  } catch {
    target.textContent = messages.bad_host;
  }
}
function renderRules() {
  previewRule();
  const el = $('domains');
  el.replaceChildren();
  for (const r of config.rules) {
    const row = label('div', '', 'row entry'),
      remove = label('button', 'Remove', 'flat'),
      left = label('span', r.host);
    left.append(label('small', r.proxy ? 'Use proxy' : 'Skip proxy'));
    remove.setAttribute('aria-label', 'Remove rule for ' + r.host);
    remove.onclick = () => rule(r.host, 'reset');
    row.append(left, remove);
    el.append(row);
  }
}
function rule(name, how) {
  let host, next;
  try {
    host = website(name);
    next = Core.rule(config, host, how);
  } catch (e) {
    toast(messages[e.message] || messages.bad_host);
    return;
  }
  const go = () => {
    if (how !== 'reset') $('domain').value = host;
    return send(
      { cmd: 'rule', host, how },
      'rules',
      (how === 'reset' ? 'Rule removed. ' : 'Rule saved. ') +
        (config.enabled ? 'Reload the site to apply it.' : 'Turn on Browser proxy to apply it.'),
    );
  };
  if (how === 'only') {
    ask(
      'Use the proxy only here?',
      'Replace all saved rules. Only ' +
        host +
        ' and its subdomains will use the proxy. Other sites may see your normal IP.',
      'Replace rules',
      go,
    );
  } else if (config.enabled && Core.route(config, host) && !Core.route(next, host)) {
    ask(
      'Skip the proxy for ' + host + '?',
      'This site and matching subdomains may see your normal IP address.',
      how === 'reset' ? 'Remove rule' : 'Skip proxy',
      go,
    );
  } else go();
}
$('domain').oninput = previewRule;
$('back').onclick = () =>
  current === 'import' && !$('review').hidden
    ? editImport()
    : page(current === 'import' ? importFrom : current === 'setup' ? setupFrom : 'home');
$('mode').onclick = () => page('choose');
$('poolDone').onclick = $('returnHome').onclick = () => page('home');
$('servers').onclick = () => page('pool');
$('search').oninput = renderPool;
$('sites').onclick = () => {
  $('domain').value = activeSite;
  page('rules');
};
$('ruleForm').onsubmit = (e) => {
  e.preventDefault();
  rule($('domain').value, e.submitter?.value || 'always');
};
$('scope').onchange = (e) => {
  const value = e.target.value;
  $('scope').value = config.scope;
  const go = () => send({ cmd: 'scope', value }, 'rules');
  if (config.enabled && value === 'listed')
    ask(
      'Skip the proxy by default?',
      'Only sites with a Use proxy rule will use it. Other sites may see your normal IP.',
      'Change default',
      go,
    );
  else if (config.enabled)
    ask(
      'Use the proxy by default?',
      'All sites except those you excluded will use your proxy for new requests.',
      'Change default',
      go,
    );
  else go();
};

$('enabled').onchange = (e) => {
  const on = e.target.checked;
  e.target.checked = config.enabled;
  if (!on) return send({ cmd: 'enable', on: false });
  if (hasNoSites()) {
    $('domain').value = activeSite;
    page('rules');
    return toast('Choose a site or change the default before turning on the proxy.');
  }
  const who =
    config.mode === 'companion' ? 'Watchdog on this computer' : Core.selected(config).name;
  const scope = config.scope === 'all' ? siteSummary() : 'Only sites marked “Use proxy”';
  ask(
    'Turn on Browser proxy?',
    scope +
      ' will use ' +
      who +
      '. This can include private windows. Turning it off restores your previous browser settings.' +
      (config.mode === 'standalone' && Core.selected(config)?.metered
        ? ' Your provider may charge for each GB.'
        : ''),
    'Turn on',
    () => send({ cmd: 'enable', on: true }),
  );
};
$('auto').onchange = (e) => {
  const enabled = e.target.checked;
  e.target.checked = !enabled;
  if (config.mode === 'standalone') {
    if (enabled)
      ask(
        'Try backups automatically?',
        'The browser can try other proxies in order, including ones you add later. Proxies marked residential or pay per GB are skipped.',
        'Use backups',
        () => send({ cmd: 'fallback', on: true }),
      );
    else send({ cmd: 'fallback', on: false });
    return;
  }
  shared(
    { action: 'auto', enabled },
    enabled ? 'Turn on auto-switch?' : 'Turn off auto-switch?',
    enabled
      ? 'Watchdog will switch to a working backup if the server fails.'
      : 'Watchdog will stop switching automatically if the server fails.',
  );
};
$('hop').onclick = () => {
  if (config.mode === 'companion') return page('race');
  const list = config.proxies;
  if (list.length < 2) return page('import');
  selectProxy(list[(list.findIndex((p) => p.id === config.selected) + 1) % list.length]);
};
$('add').onclick = () => page('import');

function prepareRace() {
  const codes = new Set(
    (live?.servers || [])
      .filter((s) => !s.blocked && !s.metered && !s.selected && s.cc)
      .map((s) => s.cc),
  );
  const options = Array.from(codes, (cc) => new Option(country(cc), cc)).sort((a, b) =>
    a.text.localeCompare(b.text),
  );
  $('country').replaceChildren(
    new Option('Any country', ''),
    ...options,
    new Option('Enter a country code…', 'custom'),
  );
  $('country').onchange();
  updateCost();
}
$('country').onchange = () => {
  const custom = $('country').value === 'custom';
  $('customField').hidden = !custom;
  $('customCountry').disabled = !custom;
  $('customCountry').required = custom;
};
function updateCost() {
  const fast = $('strategy').value === 'fast',
    n = $('count').valueAsNumber;
  $('cost').dataset.tone = fast ? 'wait' : '';
  $('cost').textContent = fast
    ? $('count').validity.valid
      ? 'Speed tests can use up to ' + n * 64 + ' MiB in total.'
      : 'Speed tests can use up to 64 MiB per server.'
    : 'Stops as soon as one works. No speed test.';
}
$('count').oninput = $('strategy').onchange = updateCost;
$('hopForm').onsubmit = (e) => {
  e.preventDefault();
  const m = {
    action: 'hop',
    count: Number($('count').value),
    fastest: $('strategy').value === 'fast',
  };
  const cc = $('country').value;
  if (cc) m.country = cc === 'custom' ? $('customCountry').value.toUpperCase() : cc;
  const amount = m.count === 1 ? 'one server' : 'up to ' + m.count + ' servers';
  shared(
    m,
    'Try ' + amount + (m.country ? ' in ' + country(m.country) : '') + '?',
    m.fastest
      ? 'Speed tests can use up to ' + m.count * 64 + ' MiB.'
      : 'Watchdog picks the first one that works.',
  );
};
$('launch').onclick = () => send({ cmd: 'desktop', request: { action: 'open' } });
function showSetup() {
  setupFrom = current;
  const unlock = !!live?.ok && !live.controls;
  $('setupTitle').textContent = unlock ? 'Enable shared controls' : 'Link the Watchdog app';
  $('setupIntro').textContent = unlock
    ? 'Your connection is read-only. You can enable switching for every app using Watchdog.'
    : 'The bridge is a small helper that links Smol to the app. Install it once on this computer.';
  $('setupResult').hidden = true;
  $('allowControl').checked = unlock;
  updateCommand();
  page('setup');
}
function updateCommand() {
  $('command').textContent =
    'python3 -IB native/install.py' + ($('allowControl').checked ? ' --allow-control' : '');
  $('copy').textContent = 'Copy command';
}
$('allowControl').onchange = updateCommand;
$('unlock').onclick = $('setupLink').onclick = showSetup;
$('copy').onclick = async () => {
  const command = $('command').textContent;
  try {
    await navigator.clipboard.writeText(command);
    if (command === $('command').textContent) $('copy').textContent = 'Copied ✓';
  } catch {
    const selection = getSelection();
    selection.selectAllChildren($('command'));
    $('copy').textContent = 'Press Ctrl+C to copy';
  }
};
$('retry').onclick = async () => {
  const ok = await send({ cmd: 'read' });
  if (!ok) return;
  if (live?.error || ($('allowControl').checked && !live?.controls)) {
    $('setupResult').textContent = live?.error
      ? 'Still waiting for the app. Run the command, then reopen Smol. See ? for more help.'
      : 'The app is linked, but controls are still off. Run the command above to enable them.';
    $('setupResult').hidden = false;
  } else page('home');
};
$('companion').onclick = async () => {
  if (config.mode !== 'companion' && !(await send({ cmd: 'mode', value: 'companion' }))) return;
  if (live?.error && !config.enabled) showSetup();
  else page('home');
};
$('standalone').onclick = async () => {
  if (config.mode !== 'standalone' && !(await send({ cmd: 'mode', value: 'standalone' }))) return;
  page(config.proxies.length ? 'home' : 'import');
};
async function boot() {
  await refresh();
  if (!config) return;
  if (location.hash === '#import' && config.mode === 'standalone') return page('import');
  if (live?.error && !config.enabled) page('choose');
  try {
    const [tab] = await api.tabs.query({ currentWindow: true, active: true });
    activeSite = Core.site(tab?.url);
    if (!$('domain').value) $('domain').value = activeSite;
    if (!working) render();
  } catch {
    /* Browser settings pages may not expose an address. */
  }
  const { pending } = await api.storage.session.get('pending');
  if (pending) {
    await api.storage.session.remove('pending');
    if (Date.now() - pending.at < 60000) {
      $('domain').value = pending.host;
      page('rules');
      if (pending.how === 'only' || config.enabled) rule(pending.host, pending.how);
      else
        ask(
          'Save a site rule?',
          pending.host +
            ' · ' +
            { never: 'Skip proxy', always: 'Use proxy', reset: 'Remove rule' }[pending.how] +
            '. Browser proxy will stay off.',
          'Save',
          () => rule(pending.host, pending.how),
        );
    }
  }
  setInterval(() => {
    if (current === 'home' && config.mode === 'companion' && !$('prompt').open && !$('guide').open)
      refresh();
  }, 4000);
}
