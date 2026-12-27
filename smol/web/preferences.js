// SPDX-License-Identifier: MPL-2.0
const fact = (name, value) =>
  `<div class="between fact"><span>${esc(name)}</span><strong>${esc(value)}</strong></div>`;
function inspect() {
  const r = route(),
    p = r.server;
  const exit = exitFor(p);
  const primary = p?.host ? proxyName(p) : p ? Routes.regions[p.cc] + ' · ' + p.name : '';
  const groupName = r.group?.name || (r.id === 'app' && allDesktopGroups().find(sameGroup)?.name);
  return `${headingHelp('Connection check', 'inspect')}
  ${note(r.status === 'blocked' ? messages[level] || messages[live?.error] || 'Check your Watchdog connection and browser permissions.' : p ? 'The helper checks the primary server. Your browser may have retried a backup.' : r.status === 'paused' ? 'Resume Smol to check your proxy.' : 'This route uses your regular connection.')}
  <div class="panel">
  ${fact('Applied rule', r.policy.scope === 'site' ? r.policy.host : scopeNames[r.policy.scope])}
  ${groupName && groupName !== primary ? fact('Group', groupName) : ''}
  ${p ? fact('Configured primary', primary) + (p.host && hasLabel(p) ? fact('Address', address(p)) : '') : fact('Saved choice', r.name)}
  ${p ? fact('Last checked exit IP', exit?.ip || 'Not checked') + (exit ? fact('Exit country', Routes.regions[exit.cc]) + fact('Checked', exit.time) : '') + fact('Delay', ms(p.ms)) : ''}
  ${fact('WebRTC policy', s.webrtc ? 'Restrict direct UDP' : 'Browser default')}
  </div>
  ${p ? `<div class="split">${exit ? btn('copy-ip', 'Copy IP', 'copy') : ''}${btn('recheck', exit ? 'Check again' : 'Check exit IP', 'refresh', 'primary wide')}</div>` : ''}
  <div class="panel">${row('privacy', 'lock', 'Privacy settings', 'WebRTC and fallback behavior')}</div>`;
}
function activity() {
  return `<div class="between"><h2>Activity</h2>${btn('clear-log', 'Clear', '', 'link', '', !s.history.length)}</div>
  ${note('This browser session only. No website addresses or logins are recorded.')}
  <div class="panel">${s.history.map((e) => `<div class="cell event"><span class="time">${esc(e.time)}</span>${line(e.title, e.text)}</div>`).join('') || note('Nothing here yet. Try changing a route.')}</div>
  <div class="sticky">${btn('log', 'View & copy log', 'copy', 'wide', '', !s.history.length)}</div>`;
}
function settings() {
  return `<h2>Settings</h2>
  <div class="panel">
  ${row('websites', 'globe', 'Websites', 'Saved sites, temporary tabs and defaults')}
  ${row('activity', 'history', 'Activity', 'Route changes, proxy checks and errors')}
  ${row('privacy', 'lock', 'Privacy', 'WebRTC and what to do if a proxy fails')}
  ${row('pc', 'desktop', 'Watchdog app', 'Use the same server as your computer')}
  ${row('transferPage', 'file', 'Import & export', 'Move browser proxies, groups and site rules')}
  </div>
  <div class="panel">${toggle('keys', s.keys, 'Keyboard shortcuts', 'On the home screen, press R to change proxy, 2 for proxies, 3 for websites or 4 for activity.')}</div>`;
}
function privacy() {
  return `<h2>Privacy</h2>
  <div class="panel">
  ${explainControl(toggle('protect', s.protected, 'Block when proxies fail', 'Stop requests if all chosen proxies are offline.'), 'protect')}
  ${explainControl(toggle('rtc', s.webrtc, 'Limit WebRTC', 'Limit direct connections in voice and video calls.'), 'rtc')}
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
        ? 'This adds only the optional checks helper.'
        : 'The default link is read-only. Add --allow-control to enable changes for all linked apps.',
    )
  );
}
function companion() {
  const heading = `<div class="between">${headingHelp('Watchdog app', 'pc')}${refreshButton()}</div>`;
  if (!live?.ok)
    return (
      heading +
      note(messages[live?.error] || 'Connect the Watchdog app to this browser.') +
      setupGuide()
    );
  const pc = info('app');
  const r = route();
  const following = r.id === 'app' && r.status === 'on';
  return (
    heading +
    `<div class="panel">
      ${fact('Connection', live.state)}
      ${fact('Access', live.controls ? 'Shared controls' : 'Read only')}
      ${following ? fact(r.policy.scope === 'all' ? 'Browser default' : 'This site', 'Following Watchdog') : ''}
    </div>
    <div class="${following || !pc.first ? '' : 'split'}">${btn('launch', 'Open app', 'desktop', 'wide')}${following || !pc.first ? '' : btn('follow', 'Follow app', 'check', 'primary')}</div>
    ${!pc.first ? note('Connect to a server in Watchdog first.') : ''}
    ${
      live.controls
        ? `<div class="panel">${explainControl(toggle('pc-auto', s.pcAuto, 'Auto-switch', 'Try backups for all linked apps if a server fails.'), 'auto')}</div>`
        : btn('unlock', 'Enable shared controls', 'lock', 'wide')
    }`
  );
}
function shared(request, title, detail = '') {
  if (request.action === 'hop' && s.activeGroup)
    detail += ' A successful switch stops the active group.';
  const follows = s.enabled && route().id === 'app';
  if (!follows && request.action === 'hop')
    detail += ' This browser keeps its own routing settings.';
  modal(title, note('This affects every app following Watchdog. ' + detail), 'Apply', async () => {
    toast('Waiting for Watchdog…');
    await send({ cmd: 'desktop', request, confirmed: true, library: true });
    exits.clear();
    if (view === 'pick' && follows) go('home');
    else redrawServers();
    toast(
      request.action === 'hop' && !follows
        ? 'Watchdog switched. Browser choice unchanged.'
        : 'Watchdog updated.',
    );
  });
}
function race() {
  const search = $('query')?.value.trim().toLowerCase();
  const options = Object.entries(Routes.regions)
    .filter(([cc]) => cc !== 'XX')
    .sort((a, b) => a[1].localeCompare(b[1]));
  modal(
    'Find an alternative',
    `<label>Country<select id="country"><option value="">Any country</option>
  ${options.map(([cc, name]) => `<option value="${cc}" ${search === name.toLowerCase() || search === cc.toLowerCase() ? 'selected' : ''}>${esc(name)}</option>`).join('')}</select></label>
  <div class="cols"><label>Try up to<input id="count" type="number" min="1" max="8" value="3"></label>
  <label>Choose<select id="strategy"><option value="fast">Fastest</option><option value="first">First working</option></select></label></div>` +
      note('Metered servers are skipped. Speed tests can use up to 64 MiB per server.'),
    'Review',
    () => {
      const count = Number($('count').value),
        country = $('country').value,
        fastest = $('strategy').value === 'fast';
      if (!Number.isInteger(count) || count < 1 || count > 8)
        return toast('Choose between 1 and 8 servers.');
      shared(
        { action: 'hop', count, fastest, ...(country ? { country } : {}) },
        'Try up to ' + count + ' servers' + (country ? ' in ' + Routes.regions[country] : '') + '?',
        fastest
          ? 'Speed tests can use up to ' + count * 64 + ' MiB.'
          : 'Stops at the first one that works.',
      );
    },
  );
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
        'Allow direct',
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
  unlock: () => modal('Enable shared controls', setupGuide()),
  launch: async () => {
    await send({ cmd: 'desktop', library: true, request: { action: 'open' } });
  },
  'pc-auto': () =>
    shared(
      { action: 'auto', enabled: !s.pcAuto },
      s.pcAuto ? 'Disable auto-switch?' : 'Enable auto-switch?',
    ),
  'pc-fast': race,
  'pc-server': (id) => {
    const p = s.pc.find((p) => p.id === id);
    shared(
      { action: 'hop', id },
      'Switch to ' + Routes.regions[p.cc] + ' · ' + p.name + '?',
      p.metered ? 'Your provider may charge for data.' : '',
    );
  },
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
        'Only use settings you trust. This replaces groups, website rules and the default. Routing stays paused.',
      ) +
        note(
          data.allowDirect
            ? 'Direct fallback will be allowed. Sites may see your regular IP.'
            : 'No direct fallback.',
          data.allowDirect ? 'warning' : '',
        ),
      'Replace',
      async () => {
        await send({ cmd: 'restore', data, confirmed: true });
        go('home');
        toast('Settings restored. Routing is paused.');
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
      modal('Copy IP', field('Exit IP', 'ipText', '', ip, 'readonly'));
      $('ipText').select();
    }
  },
  recheck: () => {
    const r = route(),
      p = r.server;
    if (!p) return;
    modal(
      'Check exit IP?',
      note(
        'The local checks helper will contact Cloudflare through ' +
          p.name +
          '. Cloudflare sees the proxy’s IP. No direct retry.' +
          (p.metered ? ' This uses metered data.' : '') +
          (signedIn.includes(p.id) ? ' Your session login will be sent to the proxy.' : ''),
      ),
      'Check',
      async () => {
        toast('Checking the primary…');
        const result = await probe({ id: r.id === 'app' ? 'app' : p.id, exit: true });
        if (!result.ip) {
          exits.delete(p.id);
          draw();
          return toast('Check failed. No direct retry.');
        }
        exits.set(p.id, { ...result, time: new Date().toLocaleTimeString() });
        draw();
      },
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
