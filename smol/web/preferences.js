// SPDX-License-Identifier: MPL-2.0
const fact = (name, value) =>
  `<div class="between fact"><span>${esc(name)}</span><strong>${esc(value)}</strong></div>`;
function inspect() {
  const r = route(),
    p = r.server;
  const exit = exitFor(p);
  const primary = p?.host ? proxyName(p) : p ? Routes.regions[p.cc] + ' · ' + p.name : '';
  const groupName = r.group?.name || (r.id === 'app' && allDesktopGroups().find(sameGroup)?.name);
  return `${headingHelp('Connection details', 'inspect')}
  ${note(r.status === 'blocked' ? messages[level] || messages[live?.error] || 'Check your Watchdog Desktop connection and browser permissions.' : p ? 'The check contacts Cloudflare through your first-choice server. A backup may have a different IP.' : r.status === 'paused' ? 'Resume Smol to check your proxy.' : 'You’re connecting directly, without Smol’s proxy.')}
  <div class="panel">
  ${fact('Applied rule', r.policy.scope === 'site' ? r.policy.host : scopeNames[r.policy.scope])}
  ${groupName && groupName !== primary ? fact('Group', groupName) : ''}
  ${p ? fact('First-choice server', primary) + (p.host && hasLabel(p) ? fact('Address', address(p)) : '') : fact('Saved choice', r.name)}
  ${p ? fact('Last proxy IP', exit?.ip || 'Not checked') + (exit ? fact('Exit country', Routes.regions[exit.cc]) + fact('Checked', exit.time) : '') + fact('Ping', ms(p.ms)) : ''}
  ${fact('WebRTC', s.webrtc ? 'Limited' : 'Browser settings')}
  </div>
  ${p ? `<div class="split">${exit ? btn('copy-ip', 'Copy IP', 'copy') : ''}${btn('recheck', exit ? 'Check again' : 'Check proxy IP', 'refresh', 'primary wide')}</div>` : ''}
  <div class="panel">${row('privacy', 'lock', 'Privacy settings', 'Calls and proxy failures')}</div>`;
}
function activity() {
  return `<div class="between"><h2>Activity</h2>${btn('clear-log', 'Clear', '', 'link', '', !s.history.length)}</div>
  ${note('This browser session only. No website addresses or logins are recorded.')}
  <div class="panel">${s.history.map((e) => `<div class="cell event"><span class="time">${esc(e.time)}</span>${line(e.title, e.text)}</div>`).join('') || note('No changes or tests yet.')}</div>
  <div class="sticky">${btn('log', 'View & copy log', 'copy', 'wide', '', !s.history.length)}</div>`;
}
const connectionTitle = 'How ' + browserName + ' connects';
function connections() {
  const policy = route().policy;
  const exception = policy.scope !== 'all' && policy.id !== s.defaultId;
  const scope = !s.enabled
    ? 'Smol is paused. This default applies when you resume.'
    : exception
      ? (policy.scope === 'tab' && firefox ? 'This tab' : policy.host || tab().host) +
        (policy.id === 'direct'
          ? ' still connects directly'
          : ' still uses ' + info(policy.id).name) +
        ' because of a rule.'
      : 'Only affects ' + browserName + '. Website rules still apply.';
  return `${headingHelp(connectionTitle, 'connections')}
  ${note(scope)}
  ${browserConnections(s.defaultId, '', true)}`;
}
function settings() {
  return `<div class="panel settingsMenu">
  ${row('connections', 'switch', connectionTitle, 'Choose the default for sites without a rule.')}
  ${row('websites', 'globe', 'Website rules', 'Choose a different connection for a site.')}
  ${row('pc', 'desktop', 'Watchdog Desktop', 'Link ' + browserName + ' and manage automatic backups.')}
  ${row('privacy', 'lock', 'Privacy', 'Calls and proxy failures')}
  ${row('activity', 'history', 'Activity', 'Recent changes, tests and errors')}
  ${row('transferPage', 'file', 'Import & export', 'Proxies, groups and website rules')}
  </div>
  <div class="panel">${toggle('keys', s.keys, 'Keyboard shortcuts', 'Home keys · R Hop · 2 Proxies · 3 Rules · 4 Activity')}</div>`;
}
function privacy() {
  return `<h2>Privacy</h2>
  <div class="panel">
  ${explainControl(toggle('protect', s.protected, 'Block direct retries', 'If every proxy fails, stop loading the page instead of exposing your usual IP.'), 'protect')}
  ${explainControl(toggle('rtc', s.webrtc, 'Limit WebRTC', 'Limit direct connections during calls. Some calls may stop working.'), 'rtc')}
  </div>
  ${note('WebRTC settings apply to the whole browser, even while Smol is paused.')}`;
}
function transferPage() {
  return `${headingHelp('Import & export', 'transferPage')}
  <div class="panel">
   ${row('add', 'plus', 'Import proxies', 'Paste a list or choose a TXT or CSV file')}
   ${row('export-list', 'upload', 'Export proxies', 'Copy addresses without usernames or passwords')}
   ${row('transfer', 'tune', 'Transfer settings', 'Copy or restore groups, rules and preferences')}
  </div>`;
}

function setupGuide(checks = false) {
  const cmd =
    'python3 -IB native/install.py' +
    (checks ? ' --checks-only' : live?.ok ? ' --allow-control' : '');
  return (
    note('On Linux, open a terminal in the extracted Smol bundle and run') +
    `<textarea readonly id="cmd" rows="2">${cmd}</textarea>${btn('copy-text', 'Copy command', 'copy', 'wide', 'cmd')}` +
    note(
      checks
        ? 'This installs Smol’s optional proxy testing tool.'
        : 'Smol can read the status of Watchdog Desktop by default. With --allow-control, it can also switch servers and manage backups for all linked apps.',
    )
  );
}
function companion() {
  const heading = `<div class="between">${headingHelp('Watchdog Desktop', 'pc')}${refreshButton()}</div>`;
  if (!live?.ok)
    return (
      heading +
      note(messages[live?.error] || 'Connect Watchdog Desktop to this browser.') +
      setupGuide()
    );
  const pc = info('app');
  const r = route();
  const following = r.id === 'app' && r.status === 'on';
  const state =
    {
      verified: 'Connected',
      unverified: 'Connected · Exit unverified',
      pending: 'Checking…',
      stale: 'Check overdue',
      blocked: 'Blocked',
      stopped: 'Stopped',
      starting: 'Starting…',
      stopping: 'Stopping…',
      down: 'Disconnected',
      unmonitored: 'Checks off',
      offline: 'Offline',
      waking: 'Reconnecting…',
      'DNS unavailable': 'DNS unavailable',
    }[live.state] || 'Unknown';
  return (
    heading +
    `<div class="panel">
      ${fact('Connection', state)}
      ${fact('Access', live.controls ? 'Can change servers' : 'Read only')}
      ${following ? fact(r.policy.scope === 'all' ? 'Default connection' : 'This site', 'Following Watchdog Desktop') : ''}
    </div>
    ${following || !pc.first ? '' : btn('follow', 'Follow Watchdog Desktop', 'check', 'primary wide')}
    ${btn('launch', 'Open Watchdog Desktop', 'desktop', 'wide')}
    ${!pc.first ? note('Connect to a server in Watchdog Desktop first.') : ''}
    ${
      live.controls
        ? `<div class="panel">${explainControl(toggle('pc-auto', s.pcAuto, 'Auto-switch', 'If a server fails, switch every app using Watchdog Desktop to a backup.'), 'auto')}</div>`
        : btn('unlock', 'Allow Smol to control Watchdog Desktop', 'lock', 'wide')
    }`
  );
}
function serverScope() {
  return s.activeGroup
    ? 'Switching in Watchdog Desktop changes the server for all linked apps and turns off the group.'
    : 'Switching affects every app using Watchdog Desktop.';
}
function switchNotice() {
  let text = serverScope();
  if (!s.enabled || route().id !== 'app') text += ' Your browser rules stay the same.';
  return note(text);
}
async function runShared(request) {
  const follows = s.enabled && route().id === 'app';
  if (request.action === 'hop') toast('Switching servers…');
  await send({ cmd: 'desktop', request, confirmed: true, library: true });
  exits.clear();
  if (view === 'pick' && follows) go('home');
  else redrawServers();
  if (request.action === 'auto') return;
  const server = info('app').first;
  toast(
    server
      ? 'Watchdog Desktop switched to ' + Routes.regions[server.cc] + ' · ' + server.name + '.'
      : 'Watchdog Desktop switched servers.',
  );
}
function race() {
  const search = $('query')?.value.trim().toLowerCase();
  const options = Object.entries(Routes.regions)
    .filter(([cc]) => cc !== 'XX')
    .sort((a, b) => a[1].localeCompare(b[1]));
  modal(
    'Test & switch',
    `<label>Country<select id="country"><option value="">Any country</option>
  ${options.map(([cc, name]) => `<option value="${cc}" ${search === name.toLowerCase() || search === cc.toLowerCase() ? 'selected' : ''}>${esc(name)}</option>`).join('')}</select></label>
  <div class="cols"><label>Try up to<input id="count" type="number" min="1" max="8" value="3"></label>
  <label>Switch to<select id="strategy"><option value="fast">Fastest download</option><option value="first">First that works</option></select></label></div>
  <p class="note" id="estimate" aria-live="polite"></p>` + switchNotice(),
    'Test & switch',
    () => {
      const count = Number($('count').value),
        country = $('country').value,
        fastest = $('strategy').value === 'fast';
      if (!Number.isInteger(count) || count < 1 || count > 8)
        return toast('Choose between 1 and 8 servers.');
      return runShared({ action: 'hop', count, fastest, ...(country ? { country } : {}) });
    },
  );
  const update = () => {
    const count = Number($('count').value);
    const valid = Number.isInteger(count) && count >= 1 && count <= 8;
    $('dialog').querySelector('[data-action="confirm"]').disabled = !valid;
    $('estimate').textContent = valid
      ? ($('strategy').value === 'fast'
          ? 'Speed tests can use up to ' + count * 64 + ' MiB.'
          : 'Stops at the first working server.') + ' Skips pay-per-GB servers.'
      : 'Choose between 1 and 8 servers.';
  };
  $('count').addEventListener('input', update);
  $('strategy').addEventListener('change', update);
  update();
}
async function transfer(value) {
  // Match a library in any order without putting plaintext endpoints into settings.
  const refs = new Map();
  for (const p of s.servers) {
    const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(p.id));
    const key =
      'ref-' + Array.from(new Uint8Array(bytes), (b) => b.toString(16).padStart(2, '0')).join('');
    refs.set(value ? key : p.id, value ? p.id : key);
  }
  const link = (id) => {
    if (['app', 'direct'].includes(id) || /^g[a-z0-9-]+$/.test(id)) return id;
    if (!refs.has(id)) throw Error('invalid');
    return refs.get(id);
  };
  if (value && value.smol !== 1) throw Error('invalid');
  const src = value || {
    defaultId: s.defaultId,
    groups: s.groups,
    rules: [...s.rules].map(([host, id]) => ({ host, id })),
    keys: s.keys,
    allowDirect: !s.protected,
  };
  return {
    smol: 1,
    defaultId: link(src.defaultId),
    keys: src.keys,
    allowDirect: src.allowDirect,
    groups: src.groups.map((g) => ({ ...g, members: g.members.map(link) })),
    rules: src.rules.map((r) => ({ host: r.host, id: link(r.id) })),
  };
}
Object.assign(actions, {
  settings: () => go('settings'),
  connections: () => go('connections'),
  'set-default': (id) => {
    if (s.defaultId !== id) return applyChoice('all', id);
  },
  'saved-default': () => chooseFor('all'),
  inspect: () => go('inspect'),
  keys: async () => {
    await send({ cmd: 'prefs', keys: !s.keys });
    draw(true);
  },
  protect: () => {
    const apply = async () => {
      await send({ cmd: 'prefs', allowDirect: s.protected, confirmed: true });
      draw(true);
    };
    if (s.protected)
      return modal(
        'Allow direct connections?',
        note('If all chosen proxies fail, sites may see your regular IP.'),
        'Allow connections',
        apply,
      );
    return apply();
  },
  rtc: async () => {
    if (!s.webrtc && !(await api.permissions.request({ permissions: ['privacy'] })))
      throw Error('rtc_unavailable');
    await send({ cmd: 'rtc', on: !s.webrtc });
    draw(true);
  },
  pc: async () => {
    await send({ cmd: 'appStatus' });
    go('pc');
  },
  'pc-refresh': refreshServers,
  follow: () => {
    destination = null;
    chooseProxy('app');
  },
  unlock: () => modal('Allow Smol to control Watchdog Desktop', setupGuide()),
  launch: async () => {
    await send({ cmd: 'desktop', library: true, request: { action: 'open' } });
  },
  'pc-auto': () => runShared({ action: 'auto', enabled: !s.pcAuto }),
  'pc-fast': race,
  'pc-server': (id) => runShared({ action: 'hop', id }),
  'clear-log': async () => {
    await send({ cmd: 'clearLog' });
    draw();
  },
  log: () =>
    modal(
      'Activity log',
      `<textarea id="logText" rows="9" readonly>${esc(s.history.map((e) => [e.time, e.title, e.text].filter(Boolean).join(' · ')).join('\n'))}</textarea>${btn('copy-text', 'Copy log', 'copy', 'wide primary', 'logText')}`,
    ),
  'copy-text': async (id) => {
    const input = $(id);
    input.select();
    try {
      await navigator.clipboard.writeText(input.value);
      $('dialog').close();
      toast('Copied.');
    } catch {
      warn('Text selected. Press Ctrl+C to copy.');
    }
  },
  'export-list': () =>
    modal(
      'Export proxies',
      note('Addresses only. No labels or logins.') +
        `<textarea id="exported" aria-label="Proxy addresses" rows="9" readonly>${esc(s.servers.map((p) => p.id).join('\n'))}</textarea>${btn('copy-text', 'Copy list', 'copy', 'wide primary', 'exported')}`,
    ),
  transfer: async () =>
    modal(
      'Transfer settings',
      note(
        'Includes website names, groups and preferences. Import the same proxies first. Session choices, WebRTC and passwords stay here.',
      ) +
        `<textarea id="settingsText" rows="7" spellcheck="false" aria-label="Settings JSON">${esc(JSON.stringify(await transfer()))}</textarea><div class="split">${btn('copy-text', 'Copy', 'copy', '', 'settingsText')}${btn('restore-data', 'Restore', 'refresh', 'primary')}</div>`,
    ),
  'restore-data': async () => {
    if (s.enabled || s.tabs.length) return warn(messages.pause_first);
    let data;
    try {
      const text = $('settingsText').value;
      if (text.length > 1000000 || !text.trim()) throw Error('invalid');
      const value = JSON.parse(text);
      if (!value) throw Error('invalid');
      data = await transfer(value);
      Core.restore(config, data);
    } catch {
      return warn(messages.invalid);
    }
    modal(
      'Replace your settings?',
      note(
        'Only use settings you trust. This replaces groups, website rules and the default. Smol stays paused.',
      ) +
        note(
          data.allowDirect
            ? 'If every proxy fails, sites may see your usual IP.'
            : 'If every proxy fails, the page won’t load.',
          data.allowDirect ? 'warning' : '',
        ),
      'Replace',
      async () => {
        await send({ cmd: 'restore', data, confirmed: true });
        go('home');
        toast('Settings restored. Smol is paused.');
      },
    );
  },
  'copy-ip': async () => {
    const ip = exitFor(route().server)?.ip;
    if (!ip) return;
    try {
      await navigator.clipboard.writeText(ip);
      toast('IP copied.');
    } catch {
      modal('Copy IP', field('Proxy IP', 'ipText', '', ip, 'readonly'));
      $('ipText').select();
    }
  },
  recheck: () => {
    const r = route(),
      p = r.server;
    if (!p) return;
    const check = async () => {
      toast('Checking proxy IP…');
      const result = await probe({ id: r.id === 'app' ? 'app' : p.id, exit: true });
      if (!result.ip) {
        exits.delete(p.id);
        draw();
        return toast('Check failed. Smol didn’t bypass the proxy.');
      }
      exits.set(p.id, { ...result, time: new Date().toLocaleTimeString() });
      draw();
    };
    if (!p.metered && !signedIn.includes(p.id)) return check();
    modal(
      'Check proxy IP?',
      note(
        'Smol will contact Cloudflare through ' +
          p.name +
          '. Cloudflare sees the proxy’s IP.' +
          (p.metered ? ' Your provider may charge for data.' : '') +
          (signedIn.includes(p.id) ? ' Your session login will be sent to the proxy.' : ''),
      ),
      'Check',
      check,
    );
  },
});

// Keep the same search and reading position if the app changes its server list.
function redrawServers() {
  const pos = $('screen').scrollTop;
  const query = $('query')?.value;
  draw();
  if (query && $('query')) {
    $('query').value = query;
    if (view === 'library') updateLibrary();
    else if (view === 'pick') render($('options'), choices(query.trim()));
  }
  $('screen').scrollTop = pos;
}
function refreshButton() {
  return `<button type="button" class="link refresh" ${attr('pc-refresh')} aria-live="polite">${ico('refresh', 17)}<span>Refresh</span></button>`;
}
async function refreshServers(_, button) {
  const restoreFocus = document.activeElement === button;
  button.dataset.state = 'running';
  button.setAttribute('aria-disabled', 'true');
  button.querySelector('span').textContent = 'Refreshing';
  try {
    // Let even a fast local response show one full turn. Only ask for status.
    await send({ cmd: 'appStatus' }, still.matches ? 0 : 600);
  } finally {
    button.removeAttribute('aria-disabled');
    delete button.dataset.state;
    button.querySelector('span').textContent = 'Refresh';
  }
  if (!button.isConnected) return;
  redrawServers();
  const next = document.querySelector('[data-action="pc-refresh"]');
  if (!next) return;
  if (restoreFocus) next.focus({ preventScroll: true });
  next.dataset.state = live?.ok ? 'done' : 'failed';
  render(
    next,
    live?.ok
      ? ico('check', 17) + '<span>Updated</span>'
      : ico('refresh', 17) + '<span>Retry</span>',
  );
  if (live?.ok)
    setTimeout(() => {
      if (!next.isConnected || next.dataset.state !== 'done') return;
      delete next.dataset.state;
      render(next, ico('refresh', 17) + '<span>Refresh</span>');
    }, 1400);
}
