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
          state.data = structuredClone(d);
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
