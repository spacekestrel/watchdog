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
    : 'Watchdog Desktop';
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
        ? count + (grouped ? ' in group' : r.id === 'app' ? ' ready' : ' saved')
        : r.id === 'app'
          ? s.pcAuto
            ? 'None ready'
            : 'Off'
          : r.id === 'direct'
            ? 'Not in use'
            : 'Add backups';
  const action = r.status === 'paused' ? 'Paused' : 'Details';
  return `<div class="summary">
    <button class="strip backupCard" type="button" ${attr('backups')}>
      ${badge(backupBadge)}<b>Backup servers</b><span class="push ${count ? 'ok' : ''}">${esc(value)}</span>${ico('right', 16)}
    </button>
    <div class="strip ipCard">
      <button class="check" type="button" ${attr('inspect')} title="View connection details">${badge(worldBadge)}<b>Proxy IP</b>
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
  const state = s.enabled ? 'Smol is on' : 'Smol is paused';
  const scope =
    r.policy.scope === 'site' ? 'Rule for ' + r.policy.host : scopeNames[r.policy.scope];
  const source = pc
    ? 'Watchdog Desktop'
    : r.group || (p && hasLabel(p))
      ? r.name
      : 'a browser proxy';
  const noteText = {
    paused: browserName + ' is using its usual settings',
    direct: t.host ? 'This site skips the proxy' : 'Sites skip the proxy',
    blocked:
      level !== 'controlled_by_this_extension'
        ? 'Proxy settings unavailable'
        : 'Check Watchdog Desktop',
    on: t.host
      ? 'This site uses ' + source
      : pc
        ? 'Following Watchdog Desktop'
        : r.group
          ? 'Group · ' + r.name
          : 'Using ' + source,
  }[r.status];
  const server = p || r.first;
  const title =
    r.status === 'direct'
      ? 'Direct connection'
      : r.status === 'blocked'
        ? 'Check connection'
        : server
          ? (pc ? Routes.regions[server.cc] + ' · ' : '') + proxyName(server)
          : r.name;
  const details = {
    paused: 'Turn Smol on to resume your saved rules',
    blocked: 'Open Proxy IP for details',
    direct:
      r.policy.scope === 'all'
        ? s.rules.size
          ? 'Saved website rules still apply'
          : 'Choose how to connect in Settings'
        : 'Other websites keep their own rules',
  }[r.status];
  const trafficLabel = pc ? (live?.rates ? 'All apps' : '') : browserName;
  const showAddress = server?.host && (!hasLabel(server) || (p && !r.group));
  return `<section class="hero ${r.status}" aria-label="Browser proxy">
      <button id="power" class="cap" role="switch" aria-label="Enable Smol across the browser" aria-checked="${s.enabled}" title="${s.enabled ? 'Pause Smol in ' + browserName : 'Resume Smol'}" ${attr('power')}>
        <span class="label"><strong class="status">${esc(state)}</strong></span><span class="lever"></span>
      </button>
      <div class="routeContext"><span title="${esc(noteText)}">${esc(noteText)}</span>${s.enabled ? `<small title="${esc(scope)}">${esc(scope)}</small>` : ''}</div>
      ${sky(p ? 'work' : ['blocked', 'bypass'].includes(r.status) ? 'lost' : 'stopped')}
      <div class="row single routeName">
        ${p ? flag(p.cc) : ico(r.status === 'paused' ? 'pause' : r.status === 'blocked' ? 'lock' : 'skip', 20)}
        <strong title="${esc(title + (p ? ' · ' + p.protocol : ''))}">${showAddress && r.status !== 'blocked' ? endpoint(server) : esc(title)}</strong>
        ${hopButton()}
      </div>
      <div class="foot">${p ? `<span class="source">${trafficLabel}</span><span id="flow">${pc ? traffic() : esc(p.protocol + (p.metered ? ' · Pay per GB' : ''))}</span><span class="latency">${pc ? 'Ping ' + ms(p.ms) : p.ms ? 'Last test · ' + ms(p.ms) : latency(p)}</span>` : esc(details)}</div>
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
        ? 'Watchdog Desktop only tries servers in this group. If one fails, it waits before trying it again.'
        : 'Watchdog Desktop won’t try backups until you turn automatic switching back on.',
    ) +
    (!s.pcAuto
      ? live.controls
        ? btn('pc-auto', 'Resume auto-switch', 'refresh', 'wide primary')
        : btn('unlock', 'Allow Smol to control Watchdog Desktop', 'lock', 'wide')
      : '')
  );
}
function browserBackups(r) {
  if (r.group) return btn('edit', 'Edit group', 'edit', 'wide', r.id);
  const groups = s.groups.map((g) => libraryRow(g, true)).join('');
  return (
    (config.fallback ? btn('no-fallback', 'Turn off list backups', 'pause', 'wide') : '') +
    (groups ? section(browserName + ' groups') + '<div class="panel">' + groups + '</div>' : '') +
    (canGroupBrowser()
      ? btn('make-group', 'Create group', 'plus', groups ? 'wide' : 'primary wide')
      : note('Add two proxies without a data charge to create a backup group.') +
        btn('add', 'Add proxies', 'plus', 'wide primary'))
  );
}
function backups() {
  const r = route();
  const pc = r.id === 'app';
  const heading = headingHelp('Backup servers', pc ? 'auto' : 'backups');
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
          ? 'All apps using Watchdog Desktop share these backups.'
          : 'Auto-switch is paused in Watchdog Desktop.'
        : r.list.length > 1
          ? 'The browser tries the next proxy on connection failure. A website error or rejected login may not trigger a retry.'
          : s.groups.length
            ? 'Choose a browser group to use its backups.'
            : 'Group proxies together so the browser can try the next one if a connection fails.',
    ) +
    (content ? (r.group ? section(r.name) : '') + '<div class="panel">' + content + '</div>' : '') +
    (pc ? '' : browserBackups(r)) +
    `<div class="panel">${row('privacy', 'lock', 'If all proxies fail', s.protected ? 'Stop loading the page' : 'Sites may see your regular IP')}</div>`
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
  const heading = destination?.savedOnly ? 'Choose a saved proxy' : 'Choose a connection';
  return `<div class="between">${headingHelp(target ? heading : 'Hop', target ? 'pick' : 'hop')}${target && !destination.savedOnly ? btn('add', 'Add proxy', 'plus', 'link') : ''}</div>
    ${target ? note(destination.type === 'all' ? 'For websites without a rule.' : 'For ' + target) : ''}
    ${search('Search by country, name, address or ID')}
    <div id="options">${choices('')}</div>`;
}
// These are browser routes. Only Hop can switch a shared server from the picker.
function browserConnections(current, q = '', defaults = false) {
  const item = (id, icon, title, description) => {
    const active = id === current;
    return `<button type="button" class="cell choice${active ? ' selected' : ''}" ${attr(defaults ? 'set-default' : 'choose', id)} aria-current="${active}">
      ${ico(icon, 22)}${line(title, description)}${ico(active ? 'check' : 'right', 16)}</button>`;
  };
  const query = q.toLowerCase();
  const follow = 'follow watchdog desktop'.includes(query);
  const direct = 'no proxy connect directly'.includes(query);
  let rows = '';
  if (follow && info('app').first)
    rows += item(
      'app',
      'desktop',
      'Follow Watchdog Desktop',
      defaults
        ? 'If it switches to Germany, so does ' + browserName + '.'
        : 'Use the current Watchdog Desktop server.',
    );
  else if (follow && (!defaults || current === 'app'))
    rows += row(
      'pc',
      'desktop',
      'Set up Watchdog Desktop',
      live?.ok
        ? 'Choose a server in Watchdog Desktop first.'
        : 'Link Smol to Watchdog Desktop on this computer.',
    );
  if (direct && (defaults || firefox || destination?.type !== 'tab'))
    rows += item(
      'direct',
      'skip',
      'Connect directly',
      'Skip the proxy. Sites may see your usual IP.',
    );
  if (defaults && s.servers.length) {
    const saved = current !== 'app' && current !== 'direct';
    rows += `<button type="button" class="cell choice${saved ? ' selected' : ''}" ${attr('saved-default')} aria-current="${saved}">
      ${ico('stack', 22)}${line('Use a saved proxy', saved ? info(current).name : 'Choose a proxy or group for ' + browserName + ' only.')}${ico('right', 16)}</button>`;
  }
  return rows ? '<div class="panel">' + rows + '</div>' : '';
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
      active = a.id === current,
      bk = a.ready.length - 1;
    const desc = a.group
      ? a.first
        ? proxyName(p) + ' · ' + (bk ? bk + ' backup' + (bk === 1 ? '' : 's') : 'No backups ready')
        : 'No servers available'
      : [a.cc === 'XX' ? '' : Routes.regions[a.cc], p.protocol, p.metered ? 'Metered' : '']
          .filter(Boolean)
          .join(' · ');
    const added = recentImports.includes(a.id);
    const label = added
      ? line(
          'Use ' + a.name + ' for ' + pickerTarget(),
          (hasLabel(p) ? address(p) + ' · ' : '') + p.protocol,
        )
      : a.group
        ? line(a.name, desc)
        : proxyLine(p, desc);
    return `<button type="button" class="cell choice ${added ? 'newChoice' : ''} ${active ? 'selected' : ''}" ${attr('choose', a.id)} aria-current="${active}" title="${esc(a.name)}">
      ${flag(a.cc)}${label}
      ${!a.first ? tag('Set up') : a.first.ms ? `<span class="delay">${esc(ms(a.first.ms))}</span>` : ''}
      ${active ? ico('check') : ico('right', 16)}</button>`;
  };
  const block = (title, items) =>
    items.length
      ? section(title) + '<div class="panel">' + items.map(choice).join('') + '</div>'
      : '';
  const groups = s.groups.map((g) => info(g.id)).filter(matches),
    servers = s.servers.map((p) => info(p.id)).filter(matches);
  const added = block(
    'Just added',
    servers.filter((a) => recentImports.includes(a.id)),
  );
  const normal =
    block(browserName + ' groups', groups) +
    block(
      browserName + ' proxies',
      servers.filter((a) => !recentImports.includes(a.id)),
    );
  // A rule can follow the app, but it can never switch the shared server.
  const linked = !destination && live?.ok ? matchingServers(q) : [];
  const sharedList = linked.length
    ? section(
        'Watchdog Desktop servers',
        live.controls
          ? btn('pc-fast', 'Test & switch', 'bolt', 'link')
          : btn('unlock', 'Allow control', 'lock', 'link'),
        'appServers',
      ) +
      note(
        live.controls ? serverScope() : 'Allow Smol to control Watchdog Desktop to switch servers.',
      ) +
      serverList(linked, q)
    : '';
  const connections = destination && !destination.savedOnly ? browserConnections(current, q) : '';
  const clear =
    !destination && !q && rule.scope !== 'all'
      ? btn(
          'inherit',
          rule.scope === 'tab'
            ? firefox
              ? 'Remove this tab’s rule'
              : 'Remove temporary rule'
            : 'Remove rule for ' + rule.host,
          'refresh',
          'link wide',
        )
      : '';
  const results = added + sharedList + connections + normal;
  const empty = q
    ? 'No matches. Try a different name or address.'
    : 'No servers yet. Go to Proxies → Add to save your first proxy.';
  return (
    (rule.scope === 'tab' ? clear : '') +
    (results || note(empty)) +
    (rule.scope === 'site' ? clear : '')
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
      ? 'Sites may see your usual IP address.'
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
    ? (policy.scope === 'site' || !firefox ? policy.host : 'This tab') +
      (policy.id === 'direct'
        ? ' will still connect directly.'
        : ' will still use ' + info(policy.id).name + '.')
    : '';
  return `<div class="picked">
    ${a.id === 'direct' ? ico('skip', 22) : a.id === 'app' ? ico('desktop', 26) : flag(a.cc)}
    <h2>${a.id === 'direct' ? 'Connect directly' : a.id === 'app' ? 'Where should ' + browserName + ' follow Watchdog Desktop?' : 'Where should ' + browserName + ' use ' + esc(a.name) + '?'}</h2><p>${esc(desc)}</p>
    </div>
    ${!s.enabled && a.id !== 'direct' ? note('Choosing an option turns Smol back on with your saved rules.' + (firefox ? ' This includes private windows.' : '')) : ''}
    <div class="panel destinations">
      ${t.host && (firefox || selection !== 'direct') ? row('apply', 'tab', firefox ? 'Just this tab' : t.host + ' in every tab', firefox ? 'Even if you visit another site. Ends when you close this tab.' : 'Until you close this tab.', '', 'tab') : ''}
      ${t.host ? row('apply', 'globe', 'Always on ' + t.host, 'Includes subdomains', '', 'site') : ''}
      ${row('apply', 'stack', 'Make it my default', 'Keep existing website and temporary rules.', '', 'all')}
    </div>
    ${!t.host ? note('Open Smol on a website for tab and site choices. You can also add a site in Settings → Website rules.') : ''}
    ${help ? `<div class="exception">${ico('rules', 18)}<p><b>If you make this your default</b><br>${esc(help)} ${btn('websites', 'Manage exceptions', '', 'link')}</p></div>` : ''}`;
}

function inheritChoice() {
  const policy = Routes.source(s, tab());
  if (policy.scope === 'all') return;
  return applyChoice(policy.scope, null, policy.host);
}

function clearRoute(scope, whichTab, host = '') {
  destination = { type: scope, whichTab, host };
  return applyChoice(scope, null);
}
function applyChoice(scope, id = selection, ruleHost) {
  const host = ruleHost || destination?.host || tab().host;
  const tabId = destination?.whichTab ?? (id ? tab().id : tab().owner);
  const defaultSetting = view === 'connections' || !!destination?.savedOnly;
  const fromSettings = !!destination || defaultSetting;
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
    if (defaultSetting) {
      if (view === 'connections') draw(true);
      else back();
    } else go(fromSettings ? 'rules' : 'home', { root: true });
    const scopeName =
      scope === 'tab'
        ? firefox
          ? 'This tab'
          : host + ' in every tab'
        : scope === 'all'
          ? 'Default'
          : host;
    const text = !s.enabled
      ? (scope === 'all' ? 'Default saved.' : id ? 'Rule saved.' : 'Rule removed.') +
        ' Smol is still paused.'
      : id
        ? scopeName +
          ' · ' +
          info(id).name +
          (fromSettings && !defaultSetting ? '' : '. Reload open pages.')
        : 'Rule removed. Reload open pages.';
    toast(text, async () => {
      await send({ cmd: 'undo' });
      draw();
      toast('Change undone.');
    });
  };
  // The target and scope are explicit. Ordinary changes are reversible via Undo.
  if (id && info(id).first?.metered)
    return modal(
      'Use a pay-per-GB proxy?',
      note('Your provider may charge for data.'),
      'Use proxy',
      apply,
    );
  return apply();
}
actions['no-fallback'] = async () => {
  await send({ cmd: 'fallback', on: false });
  draw();
};
