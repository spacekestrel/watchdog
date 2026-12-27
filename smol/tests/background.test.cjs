// SPDX-License-Identifier: MPL-2.0
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const Core = (global.Core = require('../web/core.js'));
const ProxyImport = require('../web/import-list.js');
const source = fs.readFileSync(require.resolve('../web/background.js'), 'utf8');
const mine = 'controlled_by_this_extension';
const free = 'controllable_by_this_extension';

function worker(firefox = false) {
  function event() {
    return {
      addListener(fn) {
        this.fire = fn;
      },
    };
  }
  const state = {
    level: free,
    sets: 0,
    clears: 0,
    data: {},
    native: [],
    menus: [],
    session: {},
    privateGranted: true,
  };
  const api = {
    permissions: {
      onRemoved: event(),
      async getAll() {
        return {
          data_collection: (state.authGranted ?? state.granted) ? ['authenticationInfo'] : [],
        };
      },
      async contains() {
        return !!state.granted;
      },
    },
    webRequest: { onAuthRequired: event() },
    runtime: {
      id: 'local',
      getURL: (path) => 'extension://local/' + path,
      onMessage: event(),
      onStartup: event(),
      onInstalled: event(),
      getBrowserInfo: firefox ? () => {} : undefined,
      async sendNativeMessage(name, m) {
        state.native.push(m.action);
        if (state.missing) throw Error('missing');
        return { ok: true, state: 'verified', port: state.port || 1080, cc: 'DE' };
      },
    },
    action: {
      async setTitle() {},
      async setBadgeText({ text }) {
        state.badge = text;
      },
      async setBadgeBackgroundColor() {},
      async openPopup() {
        state.popup = true;
      },
    },
    proxy: {
      settings: {
        onChange: event(),
        async get() {
          return { levelOfControl: state.level };
        },
        async set({ value }) {
          state.sets++;
          state.proxy = value;
          state.level = state.race ? 'not_controllable' : mine;
        },
        async clear() {
          state.clears++;
          state.proxy = null;
          if (state.level === mine) state.level = free;
        },
      },
    },
    extension: {
      async isAllowedIncognitoAccess() {
        return state.privateGranted;
      },
    },
    storage: {
      local: {
        async get() {
          return state.data;
        },
        async set(d) {
          if (state.full) throw Error('quota');
          Object.assign(state.data, structuredClone(d));
        },
      },
      session: {
        async get() {
          return structuredClone(state.session);
        },
        async remove(key) {
          delete state.session[key];
        },
        async set(d) {
          Object.assign(state.session, structuredClone(d));
        },
      },
    },
    alarms: { create() {}, onAlarm: event() },
    contextMenus: {
      async removeAll(cb) {
        state.menus = [];
        if (cb) cb();
      },
      create({ id }) {
        state.menus.push(id);
      },
      onClicked: event(),
    },
  };
  vm.runInNewContext(source, {
    Core,
    ProxyImport,
    chrome: api,
    browser: firefox ? api : undefined,
    btoa,
  });
  const sender = { id: 'local', url: api.runtime.getURL('popup.html') };
  state.send = (m, from = sender) =>
    new Promise((resolve) => {
      if (!api.runtime.onMessage.fire(m, from, resolve)) resolve('ignored');
    });
  state.api = api;
  return state;
}
test('only the popup can request commands, and shared writes require confirmation', async () => {
  const w = worker();
  const m = { cmd: 'desktop', request: { action: 'hop', count: 1, fastest: false } };
  assert.equal(await w.send(m, { id: 'local', url: 'https://example.com' }), 'ignored');
  assert.equal(await w.send(m, { id: 'other', url: 'extension://local/popup.html' }), 'ignored');
  assert.equal((await w.send(m)).error, 'confirm');
  assert.equal(
    (await w.send({ cmd: 'desktop', request: { action: 'exec' }, confirmed: true })).error,
    'unknown',
  );
  assert.deepEqual(w.native, []);
  await w.send({ ...m, confirmed: true });
  assert.deepEqual(w.native, ['hop', 'status']);
  assert.equal(w.sets, 0);
});
test('policy, competing extensions, and revoked private access cannot be overridden', async () => {
  for (const level of ['not_controllable', 'controlled_by_other_extensions']) {
    const w = worker();
    w.level = level;
    assert.equal((await w.send({ cmd: 'enable', on: true })).error, 'conflict');
    assert.equal(w.sets + w.clears, 0);
  }
  const ff = worker(true);
  ff.privateGranted = false;
  assert.equal((await ff.send({ cmd: 'enable', on: true })).error, 'need_private');
  assert.equal(ff.sets, 0);
});
test('an interrupted enable leaves no latent rule and storage failure rolls back', async () => {
  const w = worker();
  w.race = true;
  assert.equal((await w.send({ cmd: 'enable', on: true })).error, 'conflict');
  assert.equal(w.clears, 1);
  assert.equal(w.proxy, null);
  w.race = false;
  w.level = free;
  w.full = true;
  assert.equal((await w.send({ cmd: 'enable', on: true })).error, 'storage');
  assert.equal(w.level, free);
  w.full = false;
  await w.send({ cmd: 'enable', on: true });
  const before = w.proxy.pacScript.data;
  w.full = true;
  assert.equal((await w.send({ cmd: 'rule', host: 'a.test', how: 'never' })).error, 'storage');
  assert.equal(w.proxy.pacScript.data, before);
  assert.equal(w.data.config.rules.length, 0);
});
test('bridge loss and changed port alert without quietly switching to direct', async () => {
  const w = worker();
  w.missing = true;
  assert.equal((await w.send({ cmd: 'enable', on: true })).error, 'no_bridge');
  assert.equal(w.sets, 0);
  w.missing = false;
  await w.send({ cmd: 'enable', on: true });
  assert.equal(w.badge, 'DE');
  assert.equal(w.proxy.pacScript.mandatory, true);
  w.port = 9000;
  await w.send({ cmd: 'read' });
  assert.equal(w.badge, '!');
  w.missing = true;
  await w.send({ cmd: 'read' });
  assert.equal(w.badge, '!');
  assert.equal(w.clears, 0);
  assert.equal(w.sets, 1);
  w.level = 'controlled_by_other_extensions';
  await w.send({ cmd: 'enable', on: false });
  assert.equal(w.clears, 1);
  assert.equal(w.level, 'controlled_by_other_extensions');
});
test('both browsers register page menus and wait for confirmation before replacing rules', async () => {
  for (const ff of [false, true]) {
    const w = worker(ff);
    w.api.runtime.onInstalled.fire();
    await w.send({ cmd: 'enable', on: true });
    assert.deepEqual(w.menus, ['always', 'never', 'only', 'reset']);
    const menu = (menuItemId) =>
      w.api.contextMenus.onClicked.fire({
        menuItemId,
        pageUrl: 'https://some.example/private?query',
      });
    await menu('never');
    assert.equal(w.session.pending.how, 'never');
    assert.equal(w.data.config.rules.length, 0);
    await w.send({ cmd: 'rule', host: 'some.example', how: 'never' });
    assert.equal((await w.send({ cmd: 'read' })).config.rules[0].proxy, false);
    await menu('only');
    assert.equal(w.session.pending.host, 'some.example');
    assert.equal(w.popup, true);
    assert.equal(w.data.config.scope, 'all');
    assert.equal(w.data.config.rules[0].proxy, false);
    assert.equal(JSON.stringify(w.session).includes('query'), false);
  }
});
test('standalone survives missing host, with serialized edits and no native traffic', async () => {
  const w = worker(true);
  w.missing = true;
  await w.send({ cmd: 'mode', value: 'standalone' });
  await w.send({ cmd: 'add', text: 'http://one.example:123' });
  await w.send({ cmd: 'enable', on: true });
  await Promise.all(
    ['a.example', 'b.example'].map((host) => w.send({ cmd: 'rule', host, how: 'never' })),
  );
  assert.equal(w.data.config.rules.length, 2);
  assert.equal(w.proxy.proxyType, 'autoConfig');
  assert.equal((await w.send({ cmd: 'desktop', request: { action: 'open' } })).error, 'unknown');
  assert.deepEqual(w.native, []);
});
test('Checks require confirmation, use the separate helper and never enable routing', async () => {
  const w = worker();
  const [item] = ProxyImport.parse({ text: 'host.example:8080:user:secret' });
  const m = { cmd: 'check', item };
  assert.equal((await w.send(m)).error, 'confirm');
  assert.equal((await w.send({ ...m, confirmed: true })).error, 'unknown');
  await w.send({ cmd: 'mode', value: 'standalone' });
  assert.equal((await w.send({ ...m, confirmed: true })).ok, true);
  assert.deepEqual(w.native, ['check']);
  assert.equal(w.sets, 0);
  assert.equal(w.data.config.proxies.length, 0);
});
test('Import stores login presence only, rolls back failures and respects permissions', async () => {
  const w = worker();
  await w.send({ cmd: 'mode', value: 'standalone' });
  const items = ProxyImport.parse({ text: 'host.example:8080:fixtureuser:fixturesecret' });
  const m = { cmd: 'import', items, autoLogin: true };
  assert.equal((await w.send(m)).error, 'login_permission');
  assert.equal(w.data.config.proxies.length, 0);
  w.granted = true;
  w.full = true;
  assert.equal((await w.send(m)).error, 'storage');
  assert.doesNotMatch(JSON.stringify(w.session), /fixtureuser|fixturesecret/);
  w.full = false;
  const report = await w.send({ ...m, autoLogin: false });
  assert.ok(report.config.proxies[0].login);
  assert.doesNotMatch(JSON.stringify([w.session, report, w.data]), /fixtureuser|fixturesecret/);
  assert.equal(w.native.length + w.sets, 0);
});
test('Only eligible, active proxy Basic challenges receive the session login, once', async () => {
  for (const firefox of [false, true]) {
    const w = worker(firefox);
    await w.send({ cmd: 'mode', value: 'standalone' });
    w.granted = true;
    const items = ProxyImport.parse({
      text: 'https://fixtureuser:fixturesecret@host.example:8443\nother.example:8000',
    });
    const m = { cmd: 'import', items, autoLogin: true };
    const report = await w.send(m);
    assert.equal(report.signedIn[0], items[0].id);
    const detail = {
      isProxy: true,
      scheme: 'basic',
      requestId: '1',
      challenger: { host: 'host.example', port: 8443 },
      url: 'https://site.example/',
    };
    const auth = (opts) =>
      new Promise((done) => w.api.webRequest.onAuthRequired.fire({ ...detail, ...opts }, done));
    assert.ok(!(await auth()).authCredentials);
    await w.send({ cmd: 'rule', host: 'bypass.example', how: 'never' });
    await w.send({ cmd: 'enable', on: true });
    assert.doesNotMatch(JSON.stringify([report, w.data, w.proxy]), /fixtureuser|fixturesecret/);
    for (const opts of [
      { isProxy: false },
      { scheme: 'digest' },
      { url: 'http://localhost' },
      { url: 'https://bypass.example' },
      { challenger: { host: 'other.example', port: 8443 } },
      { challenger: { host: 'host.example', port: 8444 } },
    ])
      assert.ok(!(await auth(opts)).authCredentials);
    w.granted = false;
    assert.ok(!(await auth()).authCredentials);
    w.granted = true;
    assert.equal((await auth()).authCredentials.password, 'fixturesecret');
    assert.ok(!(await auth()).authCredentials);
    await w.send({ cmd: 'pick', id: items[1].id });
    assert.ok(!(await auth({ requestId: '2' })).authCredentials);
    await w.send({ cmd: 'remove', id: items[0].id });
    assert.ok(!Object.keys(w.session.logins).length);
  }
});
test('Firefox gates HTTPS credentials independently from site access, and clears on revocation', async () => {
  const w = worker(true);
  await w.send({ cmd: 'mode', value: 'standalone' });
  const [https, http] = ProxyImport.parse({
    text: 'https://demo:fakepass@secure.example:443\nplain.example:8000:demo:dummy',
  });
  const check = (item) => w.send({ cmd: 'check', item, confirmed: true });
  w.granted = true;
  w.authGranted = false;
  assert.equal((await check(https)).error, 'login_permission');
  assert.equal(
    (await w.send({ cmd: 'import', autoLogin: true, items: [https] })).error,
    'login_permission',
  );
  assert.equal(w.native.length, 0);
  w.authGranted = true;
  w.granted = false;
  assert.equal((await check(https)).ok, true);
  assert.equal((await check(http)).error, 'login_permission');
  assert.deepEqual(w.native, ['check']);
  w.granted = true;
  assert.equal(
    (await w.send({ cmd: 'import', autoLogin: true, items: [https, http] })).signedIn.length,
    1,
  );
  assert.ok(w.session.logins[https.id]);
  assert.ok(!w.session.logins[http.id]);
  assert.equal(
    (await w.send({ cmd: 'session', id: http.id, auth: http.auth })).error,
    'login_permission',
  );
  w.authGranted = false;
  w.api.permissions.onRemoved.fire({ data_collection: ['authenticationInfo'] });
  assert.equal((await w.send({ cmd: 'read' })).signedIn.length, 0);
  assert.ok(!w.session.logins);
});

test('adding a proxy during site setup never selects it or changes the default', async () => {
  for (const firefox of [false, true]) {
    const w = worker(firefox);
    const items = ProxyImport.parse({ text: 'https://private:fixture@one.example:1111' });
    const saved = await w.send({ cmd: 'import', library: true, items, keepDefault: true });
    assert.equal(Core.defaultId(saved.config), 'app');
    assert.equal(saved.config.selected, null);
    assert.deepEqual(Array.from(saved.config.rules), []);
    assert.equal(w.sets, 0);
    const chosen = await w.send({
      cmd: 'route',
      scope: 'site',
      host: 'secret.example',
      id: items[0].id,
    });
    assert.equal(Core.defaultId(chosen.config), 'app');
    assert.equal(Core.target(chosen.config, 'secret.example'), items[0].id);
    assert.equal(chosen.config.enabled, false);
    assert.match(JSON.stringify(chosen.events), /Website → Browser proxy/);
    assert.doesNotMatch(JSON.stringify(chosen.events), /secret|one\.example|private|fixture|1111/);
    assert.equal(w.sets, 0);
  }
});
test('a route change is reversible, but cannot undo newer edits or rewrite an active library', async () => {
  for (const firefox of [false, true]) {
    const w = worker(firefox);
    const items = ProxyImport.parse({ text: 'one.example:1111\ntwo.example:2222' });
    const [one, two] = items.map((p) => p.id);
    const saved = await w.send({ cmd: 'import', library: true, items });
    assert.equal(saved.config.mode, 'standalone');
    assert.equal(saved.config.enabled, false);
    await w.send({ cmd: 'enable', on: true });
    const group = { name: 'EU', id: 'g-one', auto: true, members: [two, one] };
    await w.send({ cmd: 'group', group });
    const before = JSON.stringify(w.proxy);
    const change = { cmd: 'route', scope: 'site', host: 'private.example', id: group.id };
    const report = await w.send(change);
    assert.equal(report.config.rules[0].id, group.id);
    assert.notEqual(before, JSON.stringify(w.proxy));
    assert.doesNotMatch(JSON.stringify(report.events), /private.example|one.example|two.example/);
    assert.equal((await w.send({ cmd: 'discard', id: two })).error, 'in_use');
    assert.equal(
      (await w.send({ cmd: 'restore', confirmed: true, data: {} })).error,
      'pause_first',
    );
    const restored = await w.send({ cmd: 'undo' });
    assert.equal(restored.config.rules.length, 0);
    assert.equal(before, JSON.stringify(w.proxy));
    await w.send(change);
    await w.send({ cmd: 'prefs', keys: false });
    assert.equal((await w.send({ cmd: 'undo' })).error, 'expired');
    assert.equal((await w.send({ cmd: 'prefs', allowDirect: true })).error, 'confirm');
    assert.equal((await w.send({ ...change, id: 'direct' })).error, 'confirm');
    assert.equal(w.data.config.rules[0].id, group.id);
  }
});
test('failed rule changes release temporary state and leave the previous proxy intact', async () => {
  const w = worker();
  const items = ProxyImport.parse({ text: 'one.example:1111\ntwo.example:2222' });
  await w.send({ cmd: 'import', library: true, items });
  await w.send({ cmd: 'enable', on: true });
  const old = JSON.stringify(w.proxy);
  w.api.tabs = { get: async () => ({ url: 'https://demo.example/private?secret' }) };
  w.full = true;
  const temp = { cmd: 'route', scope: 'tab', tabId: 77, host: 'demo.example', id: items[1].id };
  assert.equal((await w.send(temp)).error, 'storage');
  assert.equal(w.session.temps.length, 0);
  assert.equal(JSON.stringify(w.proxy), old);
  w.full = false;
  await w.send(temp);
  assert.equal(w.session.temps.length, 1);
  assert.doesNotMatch(JSON.stringify(w.session), /private\?secret/);
  assert.doesNotMatch(JSON.stringify(w.data), /demo.example/);
  assert.equal((await w.send({ cmd: 'undo' })).temps.length, 0);
  assert.equal(JSON.stringify(w.proxy), old);
});
test('stored check results re-rank the group without touching an unrelated primary', async () => {
  const w = worker();
  const items = ProxyImport.parse({
    text: 'one.example:1111\ntwo.example:2222\nthree.example:3333',
  });
  await w.send({ cmd: 'import', library: true, items });
  const [a, b, c] = items.map((p) => p.id);
  const group = { id: 'g-backup', name: 'Group', members: [b, c], auto: true };
  await w.send({ cmd: 'group', group });
  await w.send({ cmd: 'route', scope: 'site', host: 'group.test', id: group.id, enable: true });
  w.api.runtime.sendNativeMessage = async () => ({ ok: true, result: 'passed' });
  await w.send({ cmd: 'check', confirmed: true, id: c });
  assert.equal(w.data.config.selected, a);
  assert.equal(Core.members(w.data.config, group.id)[0].id, c);
  w.api.runtime.sendNativeMessage = async () => ({ ok: true, result: 'failed' });
  await w.send({ cmd: 'check', confirmed: true, id: c });
  assert.equal(Core.members(w.data.config, group.id)[0].id, b);
});

test('desktop groups stay separate from routes, require live eligible IDs and explicit approval', async () => {
  for (const firefox of [false, true]) {
    const w = worker(firefox);
    const ids = ['a', 'b', 'c'].map((c) => c.repeat(24));
    const live = {
      ok: true,
      auto: true,
      groupSupport: true,
      controls: true,
      servers: ids.map((id, i) => ({ id, metered: i === 2 })),
    };
    let sent;
    w.api.runtime.sendNativeMessage = async (_, m) => {
      if (m.action === 'status') return live;
      sent = m;
      return { ok: true };
    };
    const id = 'd' + '1'.repeat(32);
    const msg = {
      cmd: 'desktopGroup',
      op: 'save',
      id,
      group: { members: ids.slice(0, 2), auto: true, name: 'Local test' },
    };
    for (const members of [ids, ids.slice(0, 1), [ids[0], ids[0]], [ids[0], 'f'.repeat(24)]]) {
      assert.equal((await w.send({ ...msg, group: { ...msg.group, members } })).error, 'bad_group');
    }
    const saved = await w.send(msg);
    assert.equal(saved.desktopGroups.length, 1);
    assert.equal(saved.config.groups?.length || 0, 0);
    const use = { ...msg, op: 'use', expected: '' };
    assert.equal((await w.send(use)).error, 'confirm');
    use.confirmed = true;
    live.controls = false;
    assert.equal((await w.send(use)).error, 'read_only');
    live.controls = true;
    live.groupSupport = false;
    assert.equal((await w.send(use)).error, 'group_upgrade');
    live.groupSupport = true;
    live.auto = false;
    assert.equal((await w.send(use)).error, 'auto_paused');
    live.auto = true;
    assert.equal((await w.send({ ...use, expected: id })).error, 'group_changed');
    assert.equal(sent, undefined);
    await w.send(use);
    assert.equal(sent.action, 'serverGroup');
    assert.equal(sent.group.name, undefined);
    assert.equal(sent.group.id, id);
    live.activeGroup = sent.group;
    assert.equal((await w.send({ ...use, op: 'delete' })).error, 'group_active');
    assert.equal((await w.send({ ...use, op: 'stop' })).error, 'group_changed');
    await w.send({ ...use, op: 'stop', expected: id });
    assert.equal(sent.group, null);
    assert.equal(w.sets + w.clears, 0);
  }
});
