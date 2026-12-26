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
function setting(s) {
  const data = Core.pac(s);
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
async function apply(next) {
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
  await proxy.set({ value: setting(next) });
  if ((await control()) !== ours) {
    if (level !== ours) await proxy.clear({});
    throw Error('conflict');
  }
}
async function save(s, next) {
  const changing =
    (s.enabled || next.enabled) && (s.enabled !== next.enabled || Core.pac(s) !== Core.pac(next));
  if (changing) await apply(next);
  try {
    await api.storage.local.set({ config: next });
  } catch {
    if (changing) await apply(s);
    throw Error('storage');
  }
}
async function paint(s, live, level) {
  let color = '#95839a',
    text = '',
    title = 'Browser proxy off';
  if (s.enabled) {
    const shared = s.mode === 'companion';
    if (level !== ours) {
      color = '#e25d7f';
      text = '!';
      title = 'Browser proxy setting unavailable';
    } else if (s.scope === 'listed' && !s.rules.some((r) => r.proxy)) {
      color = '#ffb258';
      text = '0';
      title = 'No sites are set to use the proxy';
    } else if (!shared) {
      color = '#57dda3';
      text = 'ON';
      title = 'Browser proxy on';
    } else if (
      live?.error ||
      live?.port !== s.port ||
      ['stopped', 'down', 'blocked', 'offline', 'DNS unavailable'].includes(live?.state)
    ) {
      color = '#e25d7f';
      text = '!';
      title = 'Check your Watchdog connection';
    } else if (!['verified', 'unverified'].includes(live?.state)) {
      color = '#ffb258';
      text = '…';
      title = 'Checking Watchdog';
    } else {
      color = '#57dda3';
      text = live.cc || 'ON';
      title = 'Watchdog connected';
    }
  }
  await badge.setBadgeBackgroundColor({ color });
  await badge.setBadgeText({ text });
  await badge.setTitle({ title: 'Watchdog Smol · ' + title });
}
async function report(s, live) {
  if (s.mode === 'companion' && !live) live = await status();
  const level = await control();
  await paint(s, live, level);
  const signedIn =
    s.mode === 'standalone' && s.proxies.some((p) => p.login)
      ? Object.keys(await sessionLogins())
      : [];
  return { config: s, live, level, signedIn };
}
const checkHost = 'io.github.spacekestrel.watchdog_smol_checks';
async function checkProxy(m) {
  if (m.confirmed !== true) throw Error('confirm');
  const s = await read();
  if (s.mode !== 'standalone') throw Error('unknown');
  const p = ProxyImport.publicEntry(m.item);
  const auth = m.item.auth ? ProxyImport.login(m.item.auth.username, m.item.auth.password) : null;
  return hostMessage(
    { action: 'check', scheme: p.scheme, host: p.host, port: p.port, auth },
    checkHost,
  );
}
async function sessionLogins() {
  return (await api.storage.session.get('logins')).logins || {};
}
async function saveImport(s, m) {
  const next = ProxyImport.append(s, m.items);
  const before = await sessionLogins(),
    after = { ...before };
  if (m.autoLogin === true && !(await api.permissions.contains({ origins: ['<all_urls>'] })))
    throw Error('login_permission');
  for (const item of m.items) {
    delete after[item.id];
    if (item.auth && m.autoLogin === true)
      after[item.id] = ProxyImport.login(item.auth.username, item.auth.password);
  }
  await api.storage.session.set({ logins: after });
  try {
    await save(s, next);
  } catch (e) {
    await api.storage.session.set({ logins: before });
    throw e;
  }
  return report(next);
}
async function handle(m) {
  const s = await read();
  let next = { ...s },
    live;
  switch (m.cmd) {
    case 'read':
      return report(s);
    case 'enable':
      next.enabled = m.on === true;
      if (next.enabled && s.mode === 'companion') {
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
      if (s.mode !== 'standalone') throw Error('unknown');
      return saveImport(s, m);
    case 'session':
      if (s.mode !== 'standalone' || !s.proxies.some((p) => p.id === m.id && p.login))
        throw Error('unknown');
      {
        const logins = await sessionLogins();
        if (m.auth) {
          if (!(await api.permissions.contains({ origins: ['<all_urls>'] })))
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
      if (m.cmd === 'remove') next = Core.remove(s, m.id);
      if (m.cmd === 'fallback') next.fallback = m.on === true && Core.backups(s).length > 0;
      if (m.cmd === 'remove' && s.proxies.some((p) => p.id === m.id && p.login)) {
        const logins = await sessionLogins();
        delete logins[m.id];
        await api.storage.session.set({ logins });
      }
      break;
    case 'scope':
      if (!['all', 'listed'].includes(m.value)) throw Error('unknown');
      next.scope = m.value;
      break;
    case 'rule':
      next = Core.rule(s, m.host, m.how);
      break;
    case 'desktop': {
      if (s.mode !== 'companion') throw Error('unknown');
      const a = m.request;
      if (!['open', 'auto', 'hop'].includes(a?.action)) throw Error('unknown');
      if (a.action !== 'open' && m.confirmed !== true) throw Error('confirm');
      await hostMessage(a);
      return report(s);
    }
    default:
      throw Error('unknown');
  }
  await save(s, next);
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
    .catch(failure)
    .then(send);
  return true;
});
async function updateBadge() {
  const s = await read();
  await paint(s, s.enabled && s.mode === 'companion' ? await status() : null, await control());
}
function refresh() {
  serialize(updateBadge).catch(() => {});
}
api.alarms.onAlarm.addListener((a) => {
  if (a.name === 'health') refresh();
});
function start() {
  api.alarms.create('health', { periodInMinutes: 1 });
  refresh();
}
api.runtime.onStartup.addListener(start);
api.runtime.onInstalled.addListener(() => {
  start();
  const createMenus = () => {
    for (const [id, title] of [
      ['always', 'Use proxy for this site'],
      ['never', 'Skip proxy for this site'],
      ['only', 'Only use proxy for this site…'],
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
  if (info.menuItemId === 'only' || !s.enabled || bypass) {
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
    if (!(await api.permissions.contains({ origins: ['<all_urls>'] }))) return {};
    const s = await read();
    if (
      !s.enabled ||
      s.mode !== 'standalone' ||
      !s.proxies.some((p) => p.login) ||
      (await control()) !== ours
    )
      return {};
    const host = Core.host(d.challenger.host);
    const p = Core.candidates(s).find(
      (p) => p.login && p.scheme !== 'socks5' && p.host === host && p.port === d.challenger.port,
    );
    const site = Core.site(d.url);
    if (!p || !site || !Core.route(s, site)) return {};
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
    if (change.origins?.length)
      serialize(async () => {
        if (!(await api.permissions.contains({ origins: ['<all_urls>'] })))
          await api.storage.session.remove('logins');
      }).catch(() => {});
  });
}
