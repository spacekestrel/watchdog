// SPDX-License-Identifier: MPL-2.0
'use strict';
function traffic() {
  const points = (live?.trend || []).slice(-28),
    peak = Math.max(1, ...points);
  const bars = points
    .map((v, i) => {
      const h = Math.max(1, Math.round((v * 23) / peak));
      return `<rect x="${4 * i}" y="${24 - h}" width="3" height="${h}"/>`;
    })
    .join('');
  return live?.rates
    ? `<span class="download">↓ ${rate(live.rates[0])}</span>
    <span class="upload">↑ ${rate(live.rates[1])}</span>
    <svg viewBox="0 0 112 24" preserveAspectRatio="none" aria-hidden="true">${bars}</svg>`
    : 'Watchdog app';
}
const exitFor = (p) => p && exits.get(p.id);
const latency = (p) => (p.failed ? 'Failed' : p.ms ? ms(p.ms) : 'Untested');
function summary(r) {
  const p = r.server,
    ip = exitFor(p)?.ip;
  const grouped = r.id === 'app' && s.activeGroup;
  const count =
    r.id === 'app' && !grouped ? (s.pcAuto ? live?.standby : 0) : Math.max(0, r.list.length - 1);
  const value = count
    ? count + (grouped ? ' in group' : r.id === 'app' ? ' ready' : ' configured')
    : r.id === 'app'
      ? s.pcAuto
        ? 'None ready'
        : 'Off'
      : r.id === 'direct'
        ? 'Inactive'
        : 'Set up';
  const action = p
    ? 'Check'
    : r.status === 'paused'
      ? 'Paused'
      : r.status === 'direct'
        ? 'No proxy'
        : 'Details';
  return `<div class="summary">
    <button class="strip backupCard" type="button" ${attr('backups')}>
      ${badge(backupBadge)}<b>Backups</b><span class="push ${count ? 'ok' : ''}">${esc(value)}</span>${ico('right', 16)}
    </button>
    <div class="strip ipCard">
      <button class="check" type="button" ${attr('inspect')} title="View connection details">${badge(worldBadge)}<b>Exit IP</b>
      ${ip ? '' : `<span class="push">${action}</span>${ico('right', 16)}`}</button>
      ${ip ? `<button class="ip" type="button" ${attr('copy-ip')} title="Copy last checked IP"><span>${esc(ip)}</span>${ico('copy', 15)}</button>` : ''}
    </div>
  </div>`;
}
function home() {
  const t = tab(),
    r = route(),
    p = r.server,
    pc = r.id === 'app';
  const state = {
    on: 'Browser proxy on',
    direct: 'No proxy for this site',
    blocked: 'Check connection',
    paused: 'Browser proxy off',
    bypass: 'Direct connection',
  }[r.status];
  const scope = {
    tab: firefox ? 'This tab only' : 'Temporary · ' + t.host,
    site: 'Always on ' + r.policy.host,
    all: s.rules.size ? (t.host ? t.host + ' · ' : '') + 'Browser default' : 'All websites',
  }[r.policy.scope];
  const noteText =
    {
      paused: 'Paused on all websites',
      direct: t.host || 'Browser default',
      blocked:
        level !== 'controlled_by_this_extension'
          ? 'Proxy settings unavailable'
          : 'Check the Watchdog app',
      bypass: t.host + ' sees your regular IP',
    }[r.status] || scope;
  const title = p
    ? r.group
      ? r.name + ' · ' + p.name
      : p.cc !== 'XX'
        ? Routes.regions[p.cc] + ' · ' + p.name
        : p.name
    : {
        blocked: r.name,
        paused: pc && r.first ? Routes.regions[r.first.cc] + ' · ' + r.first.name : r.name,
        direct: 'No proxy',
        bypass: 'No proxy',
      }[r.status];
  const details = {
    paused: 'Resume with the switch above',
    blocked: 'Open Exit IP for details',
    direct: 'Using your regular connection',
    bypass: 'All servers offline · Using your regular connection',
  }[r.status];
  return `<section class="hero ${r.status}" aria-label="Browser proxy">
      <button id="power" class="cap" role="switch" aria-label="Browser proxy" aria-checked="${s.enabled}" title="${s.enabled ? 'Pause Smol everywhere' : 'Resume Smol'}" ${attr('power')}>
        <span class="label"><strong class="status">${esc(state)}</strong><small title="${esc(noteText)}">${esc(noteText)}</small></span><span class="lever"></span>
      </button>
      ${sky(p ? 'work' : ['blocked', 'bypass'].includes(r.status) ? 'lost' : 'stopped')}
      <div class="row single routeName">
        ${p ? flag(p.cc) : ico(r.status === 'paused' ? 'pause' : r.status === 'blocked' ? 'lock' : 'skip', 20)}
        <strong title="${esc(title + (p ? ' · ' + p.protocol : ''))}">${esc(title)}</strong>
        ${hopButton()}
      </div>
      <div class="foot">${p ? `<span class="source">${pc ? 'All apps' : 'Browser'}</span><span id="flow">${pc ? traffic() : esc(p.protocol + (p.metered ? ' · Metered' : ''))}</span><span class="latency">${pc ? 'Delay ' + ms(p.ms) : p.ms ? 'Last test · ' + ms(p.ms) : latency(p)}</span>` : esc(details)}</div>
      ${summary(r)}
    </section>`;
}
function backups() {
  const r = route();
  const heading = headingHelp('Automatic backups', 'backups');

  const pc = r.id === 'app';
  if (pc && s.activeGroup)
    return (
      heading +
      note(s.pcAuto ? 'Watchdog can only switch inside this group.' : 'Group backups are paused.') +
      '<div class="panel">' +
      desktopGroupRow(allDesktopGroups().find(sameGroup)) +
      '</div>' +
      btn('pc', 'Watchdog app settings', 'desktop', 'wide')
    );
  const content = r.list
    .map(
      (p, i) =>
        `<div class="cell">${flag(p.cc)}${line(p.name, p.protocol + ' · ' + (pc ? ms(p.ms) : latency(p)))}${tag(i ? (pc ? 'Standby' : i === 1 ? 'Next up' : 'Backup') : 'Primary', i ? '' : 'green')}</div>`,
    )
    .join('');
  return (
    heading +
    note(
      pc
        ? 'Watchdog manages backups for all linked apps.'
        : r.list.length > 1
          ? 'The browser tries the next proxy on connection failure. A website error or rejected login may not trigger a retry.'
          : 'Choose a group of at least two unmetered proxies for automatic backups.',
    ) +
    (content ? section(r.name) + '<div class="panel">' + content + '</div>' : '') +
    (pc
      ? btn('pc', 'Watchdog app settings', 'desktop', 'wide')
      : r.group
        ? btn('edit', 'Edit group', 'edit', 'wide', r.id)
        : `<div class="panel">${config.fallback ? row('no-fallback', 'pause', 'Turn off list backups', 'Use just the selected proxy') : ''}${row('change', 'switch', 'Choose a group', 'Use your existing backups')}${row('make-group', 'plus', 'New smart group', 'Pick the proxies to try together')}</div>`) +
    `<div class="panel">${row('privacy', 'lock', 'If all proxies fail', s.protected ? 'No direct fallback' : 'Sites may see your regular IP')}</div>`
  );
}
function targetTab() {
  return (
    (destination?.type === 'tab' && s.tabs.find((t) => t.id === destination.whichTab)) || tab()
  );
}
function pick() {
  const target =
    destination &&
    { tab: targetTab().title, site: destination.host, all: 'All other websites' }[destination.type];
  return `<div class="between">${headingHelp('Choose a proxy', 'pick')}${btn('add', 'Add', 'plus', 'link')}</div>
    ${target ? note('For ' + target) : ''}
    ${search('Search by country, city or name')}
    <div id="options">${choices('')}</div>`;
}
function choices(q) {
  const t = targetTab(),
    rule = Routes.source(s, t);
  const current = destination
    ? { tab: t.override, site: s.rules.get(destination.host), all: s.defaultId }[destination.type]
    : rule.id;
  const matches = (a) =>
    [
      a.name,
      a.cc,
      Routes.regions[a.cc],
      ...a.list.map((p) => [p.host, p.name, p.protocol].join(' ')),
    ]
      .join(' ')
      .toLowerCase()
      .includes(q.toLowerCase());
  const choice = (a) => {
    const p = a.first || a.list[0],
      pc = a.id === 'app',
      active = a.id === current,
      bk = a.ready.length - 1;
    const desc = pc
      ? 'Use the server on this computer'
      : a.group
        ? a.first
          ? p.name + ' · ' + (bk ? bk + ' backup' + (bk === 1 ? '' : 's') : 'No backups ready')
          : 'No servers online'
        : [Routes.regions[a.cc], p.protocol, p.metered ? 'Metered' : '']
            .filter(Boolean)
            .join(' · ');
    return `<button type="button" class="cell choice ${active ? 'selected' : ''}" ${attr('choose', a.id)} aria-current="${active}" title="${esc(a.name)}">
      ${pc ? ico('desktop', 24) : flag(a.cc)}${line(a.name, desc)}
      ${a.first ? `<span class="delay">${esc(ms(a.first.ms))}</span>` : tag('Setup')}
      ${active ? ico('check') : ico('right', 16)}</button>`;
  };
  const block = (title, items) =>
    items.length
      ? section(title) + '<div class="panel">' + items.map(choice).join('') + '</div>'
      : '';
  const groups = s.groups.map((g) => info(g.id)).filter(matches),
    servers = s.servers.map((p) => info(p.id)).filter(matches);
  const app = info('app');
  const normal =
    block('Groups with automatic backups', groups) + block('Individual proxies', servers);
  const pc = matches(app)
    ? app.first
      ? choice(app)
      : row('pc', 'desktop', 'Watchdog app', 'Link this computer')
    : '';
  const direct =
    !q || 'no proxy direct'.includes(q.toLowerCase())
      ? row('choose', 'skip', 'No proxy', 'Use your regular connection', '', 'direct')
      : '';
  const clear =
    !destination && !q && rule.scope !== 'all'
      ? btn(
          'inherit',
          rule.scope === 'tab'
            ? firefox
              ? 'Clear this tab’s choice'
              : 'Clear temporary site choice'
            : 'Remove saved choice for ' + rule.host,
          'refresh',
          'link wide',
        )
      : '';
  return (
    (rule.scope === 'tab' ? clear : '') +
      normal +
      (pc || direct
        ? section('Other options') + '<div class="panel">' + pc + direct + '</div>'
        : '') +
      (rule.scope === 'site' ? clear : '') || note('No matches. Try another name or add a proxy.')
  );
}
function chooseProxy(id) {
  selection = id;
  if (destination) return applyChoice(destination.type);
  go('applyTo');
}
function applyTo() {
  const a = info(selection),
    t = tab(),
    policy = Routes.source(s, t),
    p = a.first;
  const desc =
    a.id === 'direct'
      ? 'Sites will see your regular IP.'
      : p
        ? [p.name, p.protocol, ms(p.ms)].join(' · ')
        : 'Offline';
  const keep = policy.scope !== 'all' && policy.id !== selection;
  const help = keep
    ? (policy.scope === 'site' ? policy.host : 'This tab') +
      ' will still use ' +
      info(policy.id).name +
      '.'
    : '';
  return `<div class="picked">
    ${a.id === 'direct' ? ico('skip', 22) : a.id === 'app' ? ico('desktop', 26) : flag(a.cc)}
    <h2>${a.id === 'direct' ? 'Skip the proxy for…' : 'Use ' + esc(a.name) + ' for…'}</h2><p>${esc(desc)}</p>
    </div>
    <div class="panel destinations">
      ${t.host && (firefox || selection !== 'direct') ? row('apply', 'tab', firefox ? 'This tab only' : 'Until this tab closes', firefox ? 'Follows this tab across websites · Requires site access' : t.host + ' in every tab', '', 'tab') : ''}
      ${t.host ? row('apply', 'globe', 'Always on ' + t.host, 'Also covers its subdomains', '', 'site') : ''}
      ${row('apply', 'stack', 'All websites', 'Keep existing exceptions', '', 'all')}
    </div>
    ${!t.host ? note('Open Smol on a website for tab and site choices. You can also add a site in Settings → Websites.') : ''}
    ${help ? `<div class="exception">${ico('rules', 18)}<p><b>If you choose all websites</b><br>${esc(help)} ${btn('websites', 'Manage exceptions', '', 'link')}</p></div>` : ''}`;
}

function inheritChoice() {
  const policy = Routes.source(s, tab());
  if (policy.scope === 'all') return;
  return applyChoice(policy.scope, null);
}

function clearRoute(scope, whichTab, host = '') {
  destination = { type: scope, whichTab, host };
  return applyChoice(scope, null);
}
function applyChoice(scope, id = selection) {
  const host = destination?.host || tab().host;
  const tabId = destination?.whichTab ?? (id ? tab().id : tab().owner);
  const fromSettings = !!destination;
  const apply = async () => {
    if (
      scope === 'tab' &&
      id &&
      firefox &&
      !(await api.permissions.request({ origins: ['<all_urls>'] }))
    )
      throw Error('tab_permission');
    await send({
      cmd: 'route',
      scope,
      id,
      host,
      tabId,
      confirmed: true,
      enable: !fromSettings || scope === 'tab',
    });
    yay = performance.now() + 2000;
    go(fromSettings ? 'rules' : 'home', { root: true });
    const text = !s.enabled
      ? 'Rule saved. Routing stays paused.'
      : id
        ? 'Choice applied. Reload open sites.'
        : 'Choice cleared.';
    toast(text, async () => {
      await send({ cmd: 'undo' });
      draw();
      toast('Change undone.');
    });
  };
  if (!id)
    return modal(
      'Clear this choice?',
      note(
        'The next matching rule or browser default will take over. Sites may see your regular IP.',
      ),
      'Clear choice',
      apply,
    );
  if (id === 'direct')
    return modal(
      'Use your regular connection?',
      note(
        'Sites will see your regular IP. ' +
          (scope === 'all' ? 'Saved exceptions stay in place.' : ''),
      ),
      'Use no proxy',
      apply,
    );
  const cost = info(id).first?.metered ? ' Your provider may charge for data.' : '';
  if (!s.enabled && (!fromSettings || scope === 'tab'))
    return modal(
      'Turn routing on?',
      note(
        'Apply this choice and resume saved routes. ' +
          (scope === 'all'
            ? 'Existing site exceptions stay in place.'
            : 'Other websites follow your current default · ' + info(s.defaultId).name + '.') +
          (firefox ? ' Includes private windows.' : '') +
          cost,
      ),
      'Turn on',
      apply,
    );
  if (cost) return modal('Use a metered proxy?', note(cost), 'Use proxy', apply);
  return apply();
}
actions['no-fallback'] = async () => {
  await send({ cmd: 'fallback', on: false });
  draw();
};
