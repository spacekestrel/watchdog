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
  const value =
    grouped && !s.pcAuto
      ? 'Auto-switch paused'
      : count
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
  const state = s.enabled ? 'Smol enabled' : 'Smol paused';
  const scope =
    r.policy.scope === 'site' ? 'Saved for ' + r.policy.host : scopeNames[r.policy.scope];
  const source = pc ? 'Watchdog' : r.group || (p && hasLabel(p)) ? r.name : 'a browser proxy';
  const noteText = {
    paused: 'Paused on all websites',
    direct: t.host ? 'This site connects directly' : 'Sites connect directly',
    blocked:
      level !== 'controlled_by_this_extension'
        ? 'Proxy settings unavailable'
        : 'Check the Watchdog app',
    on: t.host
      ? 'This site uses ' + source
      : pc
        ? 'Following Watchdog'
        : r.group
          ? 'Group · ' + r.name
          : 'Using ' + source,
  }[r.status];
  const server = p || r.first;
  const title =
    r.status === 'direct'
      ? 'No proxy'
      : r.status === 'blocked'
        ? 'Check connection'
        : server
          ? (pc ? Routes.regions[server.cc] + ' · ' : '') + proxyName(server)
          : r.name;
  const details = {
    paused: 'Resume with the switch above',
    blocked: 'Open Exit IP for details',
    direct:
      r.policy.scope === 'all'
        ? s.rules.size
          ? 'Saved website rules still apply'
          : 'Hop to choose a proxy'
        : 'Other websites keep their own rules',
  }[r.status];
  const showAddress = server?.host && (!hasLabel(server) || (p && !r.group));
  return `<section class="hero ${r.status}" aria-label="Browser proxy">
      <button id="power" class="cap" role="switch" aria-label="Enable Smol across the browser" aria-checked="${s.enabled}" title="${s.enabled ? 'Pause Smol everywhere' : 'Resume Smol'}" ${attr('power')}>
        <span class="label"><strong class="status">${esc(state)}</strong></span><span class="lever"></span>
      </button>
      <div class="routeContext"><span title="${esc(noteText)}">${esc(noteText)}</span>${s.enabled ? `<small title="${esc(scope)}">${esc(scope)}</small>` : ''}</div>
      ${sky(p ? 'work' : ['blocked', 'bypass'].includes(r.status) ? 'lost' : 'stopped')}
      <div class="row single routeName">
        ${p ? flag(p.cc) : ico(r.status === 'paused' ? 'pause' : r.status === 'blocked' ? 'lock' : 'skip', 20)}
        <strong title="${esc(title + (p ? ' · ' + p.protocol : ''))}">${showAddress && r.status !== 'blocked' ? endpoint(server) : esc(title)}</strong>
        ${hopButton()}
      </div>
      <div class="foot">${p ? `<span class="source">${pc ? 'All apps' : 'Browser'}</span><span id="flow">${pc ? traffic() : esc(p.protocol + (p.metered ? ' · Metered' : ''))}</span><span class="latency">${pc ? 'Delay ' + ms(p.ms) : p.ms ? 'Last test · ' + ms(p.ms) : latency(p)}</span>` : esc(details)}</div>
      ${summary(r)}
    </section>`;
}
function groupBackups() {
  const name = allDesktopGroups().find(sameGroup).name;
  const members = Routes.desktopMembers(s, s.activeGroup);
  const current = s.pc.find((p) => p.selected);
  let index = 0;
  const rows = members
    .filter((p) => !p.selected)
    .map(
      (p) =>
        `<div class="cell deskRow">${desktopLabel(p)}${deskEligible(p) ? desktopDelay(p.delay) + tag('Backup ' + ++index) : tag('Unavailable', 'rose')}</div>`,
    )
    .join('');
  return (
    section(name + (s.pcAuto ? '' : ' selected · Auto-switch paused')) +
    '<div class="panel">' +
    (current
      ? `<div class="cell deskRow">${desktopLabel(current)}${desktopDelay(current.ms)}${tag('In use', 'green')}</div>`
      : note('No server in use.')) +
    rows +
    '</div>' +
    note(
      s.pcAuto
        ? 'Watchdog tries these backups for all linked apps. Recently failed servers wait until later.'
        : 'Watchdog will stay on the current server until you resume automatic switching.',
    ) +
    (!s.pcAuto
      ? live.controls
        ? btn('pc-auto', 'Resume auto-switch', 'refresh', 'wide primary')
        : btn('unlock', 'Enable controls to resume', 'lock', 'wide')
      : '')
  );
}
function browserBackups(r) {
  if (r.group) return btn('edit', 'Edit group', 'edit', 'wide', r.id);
  const groups = s.groups.map((g) => libraryRow(g, true)).join('');
  return (
    (config.fallback ? btn('no-fallback', 'Turn off list backups', 'pause', 'wide') : '') +
    (groups ? section('Browser groups') + '<div class="panel">' + groups + '</div>' : '') +
    (canGroupBrowser()
      ? btn('make-group', 'Create group', 'plus', groups ? 'wide' : 'primary wide')
      : note('A group needs at least two unmetered browser proxies.') +
        btn('add', 'Add proxies', 'plus', 'wide primary'))
  );
}
function backups() {
  const r = route();
  const pc = r.id === 'app';
  const heading = headingHelp('Automatic backups', pc ? 'auto' : 'backups');
  if (pc && s.activeGroup) return heading + groupBackups();
  const content = r.list
    .map(
      (p, i) =>
        `<div class="cell">${pc ? desktopLabel(p) + desktopDelay(p.ms) : flag(p.cc) + proxyLine(p, p.protocol + ' · ' + latency(p))}${tag(i ? (pc ? 'Standby' : 'Backup ' + i) : pc ? 'In use' : 'Primary', i ? '' : 'green')}</div>`,
    )
    .join('');
  return (
    heading +
    note(
      pc
        ? s.pcAuto
          ? 'Watchdog manages backups for all linked apps.'
          : 'Auto-switch is paused in the Watchdog app.'
        : r.list.length > 1
          ? 'The browser tries the next proxy on connection failure. A website error or rejected login may not trigger a retry.'
          : s.groups.length
            ? 'Choose a browser group to use its backups.'
            : 'Group proxies together so the browser can try the next one if a connection fails.',
    ) +
    (content ? (r.group ? section(r.name) : '') + '<div class="panel">' + content + '</div>' : '') +
    (pc ? btn('pc', 'Watchdog app settings', 'desktop', 'wide') : browserBackups(r)) +
    `<div class="panel">${row('privacy', 'lock', 'If all proxies fail', s.protected ? 'No direct fallback' : 'Sites may see your regular IP')}</div>`
  );
}
function targetTab() {
  return (
    (destination?.type === 'tab' && s.tabs.find((t) => t.id === destination.whichTab)) || tab()
  );
}
function pickerTarget() {
  return (
    destination &&
    { tab: targetTab().title, site: destination.host, all: 'All other websites' }[destination.type]
  );
}
function pick() {
  const target = pickerTarget();
  return `<div class="between">${headingHelp('Choose a proxy', 'pick')}${btn('add', 'Add', 'plus', 'link')}</div>
    ${target ? note('For ' + target) : ''}
    ${search('Search country, name, port or ID')}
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
      ...a.list.map((p) =>
        [p.host, p.port, p.name, p.protocol, p.cc, Routes.regions[p.cc]].join(' '),
      ),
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
          ? proxyName(p) +
            ' · ' +
            (bk ? bk + ' backup' + (bk === 1 ? '' : 's') : 'No backups ready')
          : 'No servers online'
        : [a.cc === 'XX' ? '' : Routes.regions[a.cc], p.protocol, p.metered ? 'Metered' : '']
            .filter(Boolean)
            .join(' · ');
    const added = recentImports.includes(a.id);
    const label = added
      ? line(
          'Use ' + a.name + ' for ' + pickerTarget(),
          (hasLabel(p) ? address(p) + ' · ' : '') + p.protocol,
        )
      : pc || a.group
        ? line(a.name, desc)
        : proxyLine(p, desc);
    return `<button type="button" class="cell choice ${added ? 'newChoice' : ''} ${active ? 'selected' : ''}" ${attr('choose', a.id)} aria-current="${active}" title="${esc(a.name)}">
      ${pc ? ico('desktop', 24) : flag(a.cc)}${label}
      ${!a.first ? tag('Setup') : a.first.ms ? `<span class="delay">${esc(ms(a.first.ms))}</span>` : ''}
      ${active ? ico('check') : ico('right', 16)}</button>`;
  };
  const block = (title, items) =>
    items.length
      ? section(title) + '<div class="panel">' + items.map(choice).join('') + '</div>'
      : '';
  const groups = s.groups.map((g) => info(g.id)).filter(matches),
    servers = s.servers.map((p) => info(p.id)).filter(matches);
  const app = info('app');
  const added = block(
    'Just added',
    servers.filter((a) => recentImports.includes(a.id)),
  );
  const normal =
    block('Browser groups', groups) +
    block(
      'Browser proxies',
      servers.filter((a) => !recentImports.includes(a.id)),
    );
  // A rule can follow the app, but it can never switch the shared server.
  const linked = !destination && live?.ok ? matchingServers(q) : [];
  const sharedList = linked.length
    ? section(
        'All linked apps',
        live.controls
          ? btn('pc-fast', 'Find fastest', 'bolt', 'link')
          : btn('unlock', 'Enable controls', 'lock', 'link'),
        'appServers',
      ) + serverList(linked, q)
    : '';
  const pc =
    !q || 'watchdog app'.includes(q.toLowerCase())
      ? app.first
        ? choice(app)
        : row(
            'pc',
            'desktop',
            'Watchdog app',
            live?.ok ? 'Connect a server in Watchdog' : 'Link this computer',
          )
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
      added +
      sharedList +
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
        ? [
            p.host ? (hasLabel(p) ? address(p) : '') : Routes.regions[p.cc] + ' · ' + p.name,
            a.group ? proxyName(p) : '',
            p.protocol,
            ms(p.ms),
          ]
            .filter(Boolean)
            .join(' · ')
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
