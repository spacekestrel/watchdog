// SPDX-License-Identifier: MPL-2.0
'use strict';
const firefox = typeof browser !== 'undefined' && !!browser.runtime.getBrowserInfo;
const api = firefox ? browser : chrome;
const proxy = api.proxy.settings;
const nativeName = 'io.github.spacekestrel.watchdog_connect';
const badge = api.action;
const read = async () => (await api.storage.local.get('config')).config || Core.initial();
let queue = Promise.resolve();
function serialize(fn) {
  const operation = queue.then(fn);
  queue = operation.catch(() => {});
  return operation;
}
async function hostMessage(message, host = nativeName) {
  let reply;
  try {
    reply = await api.runtime.sendNativeMessage(host, message);
  } catch {
    throw Error('no_bridge');
  }
  if (!reply?.ok) throw Error(reply?.error || 'bridge_error');
  return reply;
}
async function status() {
  try {
    return await hostMessage({ action: 'status' });
  } catch (e) {
    return { error: e.message };
  }
}
function setting(s, temps) {
  // A crashed Chrome session cannot leave an override in the persistent PAC indefinitely.
  const data = Core.pac(s, activeTemps(temps), Date.now() + 180000);
  return firefox
    ? {
        proxyType: 'autoConfig',
        autoConfigUrl: 'data:application/x-ns-proxy-autoconfig;base64,' + btoa(data),
      }
    : { mode: 'pac_script', pacScript: { data, mandatory: true } };
}
async function control() {
  if (firefox && !(await api.extension.isAllowedIncognitoAccess())) return 'need_private';
  try {
    return (await proxy.get({})).levelOfControl;
  } catch {
    return 'unavailable';
  }
}
const ours = 'controlled_by_this_extension';
async function apply(next, temps = []) {
  const level = await control();
  if (!next.enabled) {
    if (level === 'need_private') throw Error('need_private');
    else if (level === 'unavailable') throw Error('unavailable');
    // Drop our layer even if a policy or another extension has superseded it.
    await proxy.clear({});
    return;
  }
  if (level === 'need_private') throw Error('need_private');
  if (level !== ours && level !== 'controllable_by_this_extension') throw Error('conflict');
  await proxy.set({ value: setting(next, temps) });
  if ((await control()) !== ours) {
    if (level !== ours) await proxy.clear({});
    throw Error('conflict');
  }
}
const getTemps = async () => (await api.storage.session.get('temps')).temps || [];
const activeTemps = (list) => (firefox ? [] : list);
async function log(title, text = '') {
  const { events = [] } = await api.storage.session.get('events').catch(() => ({}));
  const time = new Date().toLocaleTimeString('en-GB', { hour12: false });
  await api.storage.session
    .set({ events: [{ time, title, text }, ...events.slice(0, 79)] })
    .catch(() => {});
}
async function save(s, next, temps, undo = false) {
  const old = await getTemps();
  temps ??= old;
  const changed = old.length !== temps.length || JSON.stringify(old) !== JSON.stringify(temps);
  const changing =
    (s.enabled || next.enabled) &&
    (s.enabled !== next.enabled ||
      Core.pac(s, activeTemps(old)) !== Core.pac(next, activeTemps(temps)));
  next.revision = (s.revision || 0) + 1;
  if (changing) await apply(next, temps);
  try {
    if (changed) await api.storage.session.set({ temps });
    await api.storage.local.set({ config: next });
  } catch {
    if (changed) await api.storage.session.set({ temps: old });
    if (changing) await apply(s, old);
    throw Error('storage');
  }
  if (!undo) await api.storage.session.remove('undo').catch(() => {});
  if (undo)
    await api.storage.session
      .set({ undo: { s, temps: old, revision: next.revision, at: Date.now() } })
      .catch(() => {});
}
async function requestRoute(d) {
  if (d.tabId < 0 || !Core.site(d.url)) return;
  const t = (await getTemps()).find((t) => t.tabId === d.tabId);
  if (!t) return;
  const s = await read();
  if (!s.enabled || (await control()) !== ours) return;
  return Core.firefoxRoute(s, t.id);
}
async function refreshListener() {
  if (!firefox || !api.proxy.onRequest) return;
  const listener = api.proxy.onRequest;
  const allowed = await api.permissions.contains({ origins: ['<all_urls>'] });
  if (allowed && !listener.hasListener(requestRoute))
    listener.addListener(requestRoute, { urls: ['<all_urls>'] });
  if (!allowed && listener.hasListener(requestRoute)) listener.removeListener(requestRoute);
}
async function reconcile(closed, startup = false) {
  const s = await read(),
    before = await getTemps(),
    temps = [];
  for (const t of before) {
    if (t.tabId === closed) continue;
    if (closed === undefined) {
      try {
        await api.tabs.get(t.tabId);
      } catch {
        continue;
      }
      if (firefox && !(await api.permissions.contains({ origins: ['<all_urls>'] }))) continue;
    }
    temps.push(t);
  }
  if (before.length !== temps.length) {
    await save(s, { ...s }, temps);
    await log('Temporary choice cleared');
  } else if (!firefox && s.enabled && (startup || temps.length) && (await control()) === ours) {
    await apply(s, temps);
  }
}
if (api.tabs) {
  api.tabs.onRemoved.addListener((id) => serialize(() => reconcile(id)).catch(() => {}));
  if (firefox) {
    refreshListener().catch(() => {});
    api.permissions.onAdded.addListener(() => refreshListener().catch(() => {}));
    api.permissions.onRemoved.addListener(() =>
      serialize(async () => {
        await refreshListener();
        await reconcile();
      }).catch(() => {}),
    );
  }
}
async function rtcState() {
  try {
    const cur = await api.privacy.network.webRTCIPHandlingPolicy.get({});
    return cur.levelOfControl === ours && cur.value === 'disable_non_proxied_udp';
  } catch {
    return false;
  }
}
async function setRTC(on) {
  const rtc = api.privacy?.network?.webRTCIPHandlingPolicy;
  if (!rtc) throw Error('rtc_unavailable');
  if (on) {
    await rtc.set({ value: 'disable_non_proxied_udp' });
    if (!(await rtcState())) throw Error('rtc_unavailable');
  } else await rtc.clear({});
}
async function readyPort() {
  const live = await status();
  if (live.error) throw Error(live.error);
  if (!['verified', 'unverified'].includes(live.state)) throw Error('stopped');
  return Core.port(live.port);
}
async function paint(s, live, level, temps = []) {
  let color = '#95839a',
    text = '',
    title = 'Smol is paused';
  if (s.enabled) {
    const shared = Core.defaultId(s) === 'app';
    if (level !== ours) {
      color = '#e25d7f';
      text = '!';
      title = 'Browser proxy setting unavailable';
    } else if (
      s.scope === 'listed' &&
      !s.rules.some((r) => r.proxy) &&
      !temps.some((t) => t.id !== 'direct')
    ) {
      color = '#ffb258';
      text = '0';
      title = 'No sites are set to use the proxy';
    } else if (!shared) {
      color = '#57dda3';
      text = 'ON';
      title = 'Smol is on';
    } else if (
      live?.error ||
      live?.port !== s.port ||
      ['stopped', 'down', 'blocked', 'offline', 'DNS unavailable'].includes(live?.state)
    ) {
      color = '#e25d7f';
      text = '!';
      title = 'Check your Watchdog Desktop connection';
    } else if (!['verified', 'unverified'].includes(live?.state)) {
      color = '#ffb258';
      text = '…';
      title = 'Checking Watchdog Desktop';
    } else {
      color = '#57dda3';
      text = live.cc || 'ON';
      title = 'Watchdog Desktop connected';
    }
  }
  await badge.setBadgeBackgroundColor({ color });
  await badge.setBadgeText({ text });
  await badge.setTitle({ title: 'Watchdog Smol · ' + title });
}
async function report(s, live) {
  const { desktopGroups = [] } = await api.storage.local.get('desktopGroups');
  const { events = [], temps = [] } = await api.storage.session.get(['events', 'temps']);
  if ((s.mode === 'companion' || Core.usesApp(s, temps) || desktopGroups.length) && !live)
    live = await status();
  const level = await control();
  await paint(s, live, level, temps);
  const signedIn = s.proxies.some((p) => p.login) ? Object.keys(await sessionLogins()) : [];
  return { config: s, desktopGroups, live, level, signedIn, events, temps, rtc: await rtcState() };
}
// Desktop groups are local bookmarks. Never put them into PAC rules, browser
// route undo, settings transfers or the native message's free-form text.
async function desktopGroup(s, m) {
  const { desktopGroups = [] } = await api.storage.local.get('desktopGroups');
  const live = await status();
  const active = live.activeGroup?.id || '';
  const saved = desktopGroups.find((g) => g.id === m.id);
  if (m.op === 'save' || m.op === 'delete') {
    if (active && active === m.id) throw Error('group_active');
    const groups = desktopGroups.filter((g) => g.id !== m.id);
    if (m.op === 'save') {
      if (!live.ok) throw Error(live.error);
      const { members, auto } = m.group;
      const name = Core.label(m.group.name, 32);
      const eligible = new Set(
        live.servers.filter((p) => !p.metered && !p.blocked).map((p) => p.id),
      );
      if (
        typeof m.id !== 'string' ||
        !/^d[a-f0-9]{32}$/.test(m.id) ||
        typeof auto !== 'boolean' ||
        !Array.isArray(members) ||
        members.length < 2 ||
        members.length > 1000 ||
        new Set(members).size !== members.length ||
        members.some((id) => !eligible.has(id)) ||
        groups.length >= 50 ||
        groups.some((g) => g.name.toLowerCase() === name.toLowerCase())
      )
        throw Error('bad_group');
      groups.unshift({ id: m.id, name, members, auto });
    } else if (!saved || !m.confirmed) throw Error('confirm');
    await api.storage.local.set({ desktopGroups: groups });
    await log(m.op === 'save' ? 'Watchdog Desktop group saved' : 'Watchdog Desktop group removed');
    return report(s, live);
  }
  if (!['use', 'stop'].includes(m.op) || m.confirmed !== true) throw Error('confirm');
  if (!live.ok) throw Error(live.error);
  if (!live.controls) throw Error('read_only');
  if (m.expected !== active) throw Error('group_changed');
  if (m.op === 'use') {
    if (!live.groupSupport) throw Error('group_upgrade');
    if (!live.auto) throw Error('auto_paused');
    if (
      !saved ||
      saved.auto !== m.group?.auto ||
      JSON.stringify(saved.members) !== JSON.stringify(m.group?.members)
    )
      throw Error('group_changed');
  } else if (!active || active !== m.id) throw Error('group_changed');
  const group = m.op === 'use' ? { id: saved.id, members: saved.members, auto: saved.auto } : null;
  await hostMessage({ action: 'serverGroup', group, expected: active });
  await log('Watchdog Desktop', group ? 'Group activated' : 'Group stopped');
  return report(s, await status());
}
const checkHost = 'io.github.spacekestrel.watchdog_smol_checks';
async function loginConsent(session) {
  if (firefox) {
    const granted = await api.permissions.getAll();
    if (!granted.data_collection?.includes('authenticationInfo')) return false;
  }
  return !session || api.permissions.contains({ origins: ['<all_urls>'] });
}
async function checkProxy(m) {
  if (m.confirmed !== true) throw Error('confirm');
  const s = await read();
  if (s.mode !== 'standalone' && !m.library) throw Error('unknown');
  let p, auth;
  if (m.id === 'app') {
    const port = await readyPort();
    if (s.enabled && s.port !== port) throw Error('stopped');
    p = { scheme: 'socks5', host: '127.0.0.1', port };
  } else if (m.id) {
    p = s.proxies.find((p) => p.id === m.id);
    if (!p) throw Error('no_proxy');
    auth = (await sessionLogins())[p.id];
  } else {
    p = ProxyImport.publicEntry(m.item);
    auth = m.item.auth;
  }
  if (auth && (!Core.canSendLogin(p, firefox) || !(await loginConsent(!!m.id))))
    throw Error('login_permission');
  const start = Date.now();
  const reply = await hostMessage(
    {
      action: m.exit ? 'exit' : 'check',
      scheme: p.scheme,
      host: p.host,
      port: p.port,
      auth: auth ? ProxyImport.login(auth.username, auth.password) : null,
    },
    checkHost,
  );
  const ms = Math.max(1, Date.now() - start);
  await serialize(async () => {
    if (
      m.id &&
      m.id !== 'app' &&
      !m.exit &&
      ['passed', 'timeout', 'failed', 'certificate'].includes(reply.result)
    ) {
      const current = await read();
      const proxies = current.proxies.map((x) =>
        x.id === m.id
          ? { ...x, failed: reply.result !== 'passed', ms: reply.result === 'passed' ? ms : null }
          : x,
      );
      await save(current, { ...current, proxies });
    }
    await log(
      m.exit ? 'Exit IP check' : 'Proxy check',
      reply.result === 'passed' ? 'Passed · ' + ms + ' ms' : 'Failed',
    );
  });
  return { ...reply, ms };
}
async function sessionLogins() {
  return (await api.storage.session.get('logins')).logins || {};
}
// Log categories only. A route ID can contain a private host and port.
function routeEvent(s, { scope, id }) {
  const target = {
    site: 'Website',
    all: 'Default connection',
    tab: firefox ? 'Tab' : 'Temporary site',
  }[scope];
  const choice = !id
    ? 'Rule removed'
    : id === 'direct'
      ? 'Direct connection'
      : id === 'app'
        ? 'Watchdog Desktop'
        : s.groups?.some((g) => g.id === id)
          ? 'Browser group'
          : 'Browser proxy';
  return target + ' → ' + choice;
}
async function saveImport(s, m) {
  const next = ProxyImport.append(s, m.items);
  if (m.keepDefault) {
    // Importing from a rule picker must leave the current default alone.
    next.selected = s.selected;
  } else if (!s.proxies.length && !s.enabled && !s.port && !s.rules.length)
    next.mode = 'standalone';
  for (const item of m.items) {
    if (item.result === 'Passed' && Number.isSafeInteger(item.ms) && item.ms > 0)
      next.proxies.find((p) => p.id === item.id).ms = item.ms;
  }
  const before = await sessionLogins(),
    after = { ...before };
  if (m.autoLogin === true && !(await loginConsent(true))) throw Error('login_permission');
  for (const item of m.items) {
    delete after[item.id];
    if (item.auth && m.autoLogin === true && Core.canSendLogin(item, firefox))
      after[item.id] = ProxyImport.login(item.auth.username, item.auth.password);
  }
  await api.storage.session.set({ logins: after });
  try {
    await save(s, next);
  } catch (e) {
    await api.storage.session.set({ logins: before });
    throw e;
  }
  await log('Proxies added', String(m.items.length));
  return report(next);
}
async function handle(m) {
  const s = await read();
  let next = { ...s },
    live;
  let temps = await getTemps();
  switch (m.cmd) {
    case 'desktopGroup':
      return desktopGroup(s, m);
    case 'appStatus':
      return report(s, await status());
    case 'clearLog':
      await api.storage.session.remove('events');
      return report(s);
    case 'rtc':
      await setRTC(m.on === true);
      await log(m.on ? 'WebRTC limited' : 'WebRTC setting released');
      return report(s);
    case 'prefs':
      if (typeof m.keys === 'boolean') next.keys = m.keys;
      if (typeof m.allowDirect === 'boolean') {
        if (m.allowDirect && !m.confirmed) throw Error('confirm');
        next.allowDirect = m.allowDirect;
      }
      break;
    case 'group':
      next = Core.withGroup(s, m.group);
      break;
    case 'rename': {
      if (!/^[A-Z]{2}$/.test(m.cc) || typeof m.cc !== 'string') throw Error('label');
      const name = Core.label(m.name);
      next.proxies = s.proxies.map((p) => (p.id === m.id ? { ...p, name, cc: m.cc } : p));
      break;
    }
    case 'discard': {
      next = Core.discard(s, m.id, temps);
      break;
    }
    case 'restore':
      if (m.confirmed !== true || s.enabled || temps.length) throw Error('pause_first');
      next = Core.restore(s, m.data);
      break;
    case 'undo': {
      const { undo } = await api.storage.session.get('undo');
      if (!undo || undo.revision !== s.revision || Date.now() - undo.at > 30000)
        throw Error('expired');
      next = undo.s;
      temps = undo.temps;
      for (const t of temps) await api.tabs.get(t.tabId);
      break;
    }
    case 'route': {
      if (m.id === 'direct' && !m.confirmed) throw Error('confirm');
      if (m.scope === 'tab') {
        if (!Number.isInteger(m.tabId) || m.tabId < 0) throw Error('no_tab');
        const prev = temps.find((t) => t.tabId === m.tabId);
        temps = temps.filter((t) => t.tabId !== m.tabId);
        if (m.id) {
          const tab = await api.tabs.get(m.tabId);
          const host = prev?.host || Core.site(tab.url);
          if (!host || (!prev && host !== m.host)) throw Error('no_tab');
          if (firefox) {
            if (!(await api.permissions.contains({ origins: ['<all_urls>'] })))
              throw Error('tab_permission');
            await refreshListener();
          } else {
            if (m.id === 'direct') throw Error('no_temp_direct');
            temps = temps.filter((t) => t.host !== host);
          }
          if (temps.length >= 100) throw Error('rule_limit');
          if (m.id !== 'app') Core.chain(s, m.id);
          temps.push({ tabId: m.tabId, host, id: m.id });
        }
      } else next = Core.setTarget(s, m.scope, m.id, m.host);
      if (m.enable === true && m.id && m.id !== 'direct') next.enabled = true;
      if (next.enabled && Core.usesApp(next, temps) && (m.id === 'app' || !s.enabled || !s.port))
        next.port = await readyPort();
      if (next.enabled && Core.defaultId(next) == null) next.scope = 'listed';
      break;
    }

    case 'read':
      return report(s);
    case 'enable':
      next.enabled = m.on === true;
      if (next.enabled && Core.usesApp(next, temps)) {
        live = await status();
        if (live.error) throw Error(live.error);
        if (!['verified', 'unverified'].includes(live.state)) throw Error('stopped');
        next.port = Core.port(live.port);
      }
      break;
    case 'mode':
      if (s.enabled) throw Error('active');
      if (!['standalone', 'companion'].includes(m.value)) throw Error('unknown');
      next.mode = m.value;
      break;
    case 'import':
      if (s.mode !== 'standalone' && !m.library) throw Error('unknown');
      return saveImport(s, m);
    case 'session':
      if (!s.proxies.some((p) => p.id === m.id && p.login)) throw Error('unknown');
      {
        const logins = await sessionLogins();
        if (m.auth) {
          if (
            !Core.canSendLogin(
              s.proxies.find((p) => p.id === m.id),
              firefox,
            ) ||
            !(await loginConsent(true))
          )
            throw Error('login_permission');
          logins[m.id] = ProxyImport.login(m.auth.username, m.auth.password);
        } else delete logins[m.id];
        await api.storage.session.set({ logins });
      }
      return report(s);
    case 'add':
    case 'pick':
    case 'remove':
    case 'fallback':
      if (s.mode !== 'standalone') throw Error('unknown');
      if (m.cmd === 'add') next = Core.add(s, m.text, m.protocol, m.label);
      if (m.cmd === 'pick') next = Core.choose(s, m.id);
      if (m.cmd === 'remove') next = Core.discard(s, m.id, temps);
      if (m.cmd === 'fallback') next.fallback = m.on === true && Core.backups(s).length > 0;
      break;
    case 'scope':
      if (!['all', 'listed'].includes(m.value)) throw Error('unknown');
      next.scope = m.value;
      break;
    case 'rule':
      next = Core.rule(s, m.host, m.how);
      break;
    case 'desktop': {
      if (s.mode !== 'companion' && !m.library) throw Error('unknown');
      const a = m.request;
      if (!['open', 'auto', 'hop'].includes(a?.action)) throw Error('unknown');
      if (a.action !== 'open' && m.confirmed !== true) throw Error('confirm');
      await hostMessage(a);
      await log(
        'Watchdog Desktop',
        a.action === 'hop'
          ? 'Switched server'
          : a.action === 'open'
            ? 'Opened'
            : 'Auto-switch changed',
      );
      return report(s, await status());
    }
    default:
      throw Error('unknown');
  }
  await save(s, next, temps, m.cmd === 'route');
  if (m.cmd === 'discard' || m.cmd === 'remove') {
    const logins = await sessionLogins();
    delete logins[m.id];
    await api.storage.session.set({ logins });
  }
  const title = {
    route: 'Connection changed',
    undo: 'Change undone',
    restore: 'Settings restored',
    group: 'Group saved',
    enable: next.enabled ? 'Smol is on' : 'Smol is paused',
    prefs: 'Preferences changed',
    discard: 'Removed from Proxies',
    rule: 'Site rule updated',
    rename: 'Name updated',
  }[m.cmd];
  if (title) await log(title, m.cmd === 'route' ? routeEvent(next, m) : '');
  return report(next, live);
}
function failure(e) {
  return { error: /^[a-z_]+$/.test(e.message) ? e.message : 'setting_error' };
}
api.runtime.onMessage.addListener((message, sender, send) => {
  const popup = api.runtime.getURL('popup.html');
  if (sender.id !== api.runtime.id || ![popup, popup + '#import'].includes(sender.url))
    return false;
  // A slow check must not block a request to disable routing.
  (message.cmd === 'check' ? checkProxy(message) : serialize(() => handle(message)))
    .catch((e) => {
      const result = failure(e);
      if (['check', 'route', 'desktop', 'enable'].includes(message.cmd))
        serialize(() =>
          log(
            'Action failed',
            {
              check: 'Proxy check',
              route: 'Change route',
              desktop: 'Watchdog Desktop',
              enable: 'Browser switch',
            }[message.cmd],
          ),
        ).catch(() => {});
      return result;
    })
    .then(send);
  return true;
});
async function updateBadge() {
  const s = await read();
  const temps = await getTemps();
  await paint(
    s,
    s.enabled && Core.usesApp(s, temps) ? await status() : null,
    await control(),
    temps,
  );
}
// Browser errors can contain private URLs. Record only a coarse event and throttle repeats.
let lastError = 0;
const errors = firefox ? api.proxy.onError : api.proxy.onProxyError;
errors?.addListener(() => {
  if (Date.now() - lastError < 30000) return;
  lastError = Date.now();
  serialize(async () => {
    if ((await read()).enabled && (await control()) === ours)
      await log('Browser reported a proxy error', 'Check the route and proxy availability.');
  }).catch(() => {});
});
function refresh() {
  serialize(updateBadge).catch(() => {});
}
api.alarms.onAlarm.addListener((a) => {
  if (a.name === 'health') {
    if (api.tabs) serialize(() => reconcile()).catch(() => {});
    refresh();
  }
});
function start() {
  if (api.tabs) serialize(() => reconcile(undefined, true)).catch(() => {});
  api.alarms.create('health', { periodInMinutes: 1 });
  refresh();
}
api.runtime.onStartup.addListener(start);
api.runtime.onInstalled.addListener(() => {
  start();
  const createMenus = () => {
    for (const [id, title] of [
      ['always', 'Use proxy for this site'],
      ['never', 'Connect directly on this site'],
      ['only', 'Replace rules and proxy only this site…'],
      ['reset', 'Remove this site rule'],
    ]) {
      api.contextMenus.create({
        id,
        title,
        contexts: ['page'],
        documentUrlPatterns: ['http://*/*', 'https://*/*'],
      });
    }
  };
  if (firefox) api.contextMenus.removeAll().then(createMenus);
  else api.contextMenus.removeAll(createMenus);
});
api.contextMenus.onClicked.addListener(async (info) => {
  const domain = Core.site(info.pageUrl);
  if (!domain) return;
  // Review replacements and possible bypasses before applying a page-menu choice.
  const s = await read();
  const bypass = ['never', 'reset'].includes(info.menuItemId) && Core.route(s, domain);
  if (info.menuItemId === 'only' || !s.enabled || bypass || !Core.primary(s)) {
    await api.storage.session.set({
      pending: { host: domain, how: info.menuItemId, at: Date.now() },
    });
    await badge.setBadgeText({ text: '?' });
    try {
      await badge.openPopup();
    } catch {
      /* Click the toolbar to confirm. */
    }
    return;
  }
  serialize(() => handle({ cmd: 'rule', host: domain, how: info.menuItemId })).catch(() =>
    badge.setBadgeText({ text: '!' }),
  );
});
proxy.onChange.addListener(refresh);

// Answer only Basic challenges from an active, configured proxy. Website sign-ins
// and rejected/repeated challenges are left to the browser. Do not retain URLs.
if (api.webRequest?.onAuthRequired) {
  const tried = new Set();
  async function answer(d) {
    if (!d.isProxy || d.scheme?.toLowerCase() !== 'basic' || !d.challenger || !d.requestId)
      return {};
    if (!(await loginConsent(true))) return {};
    const s = await read();
    if (!s.enabled || !s.proxies.some((p) => p.login) || (await control()) !== ours) return {};
    const host = Core.host(d.challenger.host);
    const site = Core.site(d.url);
    if (!site) return {};
    const id = Core.target(s, site, await getTemps(), d.tabId, firefox);
    if (id === 'app' || id === 'direct') return {};
    const p = Core.members(s, id).find(
      (p) =>
        p.login && Core.canSendLogin(p, firefox) && p.host === host && p.port === d.challenger.port,
    );
    if (!p) return {};
    const auth = (await sessionLogins())[p.id];
    const key = p.id + ' ' + d.requestId;
    if (!auth || tried.has(key)) return {};
    if (tried.size >= 512) tried.delete(tried.values().next().value);
    tried.add(key);
    return { authCredentials: { username: auth.username, password: auth.password } };
  }
  api.webRequest.onAuthRequired.addListener(
    (details, done) => {
      if (!details.isProxy) {
        done({});
        return;
      }
      answer(details).then(done, () => done({}));
    },
    { urls: ['<all_urls>'] },
    ['asyncBlocking'],
  );
  api.permissions.onRemoved.addListener((change) => {
    if (change.origins?.length || change.data_collection?.includes('authenticationInfo'))
      serialize(async () => {
        if (!(await loginConsent(true))) await api.storage.session.remove('logins');
      }).catch(() => {});
  });
}
