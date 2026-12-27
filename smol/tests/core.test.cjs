// SPDX-License-Identifier: MPL-2.0
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const Core = require('../web/core.js');
const desktop = { ...Core.initial(), enabled: true, port: 4321 };
const standalone = { ...Core.initial(), mode: 'standalone' };
const socks = 'SOCKS5 127.0.0.1:4321';

function evaluate(s, cases) {
  // Execute the generated script exactly as a browser PAC interpreter would.
  const context = vm.createContext({});
  vm.runInContext(Core.pac(s), context);
  for (const [host, expected] of cases) {
    assert.equal(context.FindProxyForURL('https://' + host + '/', host), expected, host);
    assert.equal(Core.route(s, host), expected !== 'DIRECT', host);
  }
}
test('routing starts off, never substitutes a missing companion port', () => {
  const s = Core.initial();
  assert.equal(Core.route(s, 'example.com'), false);
  assert.throws(() => Core.pac(s), /bad_port/);
  for (const port of [0, -1, 0.1, '1080', 65536, undefined])
    assert.throws(() => Core.pac({ ...desktop, port }), /bad_port/);
});
test('PAC keeps loopback local, including IPv6, without bypassing 127 subdomains', () => {
  evaluate(desktop, [
    ['127.0.1.1', 'DIRECT'],
    ['[::1]', 'DIRECT'],
    ['::1', 'DIRECT'],
    ['LOCALHOST.', 'DIRECT'],
    ['sub.localhost', 'DIRECT'],
    ['127.example.org', socks],
    ['site.test', socks],
  ]);
  assert.throws(() => Core.rule(desktop, '127.1', 'always'), /local/);
});
test('only replaces existing rules and longest matching domain wins', () => {
  let s = Core.rule(desktop, 'old.example', 'never');
  s = Core.rule(s, 'EXAMPLE.org.', 'only');
  assert.equal(s.rules.length, 1);
  s = Core.rule(s, 'mail.example.org', 'never');
  s = Core.rule(s, 'box.mail.example.org', 'always');
  evaluate(s, [
    ['example.org', socks],
    ['other.example.org', socks],
    ['badexample.org', 'DIRECT'],
    ['mail.example.org', 'DIRECT'],
    ['Box.Mail.Example.org.', socks],
    ['example.org.attacker.test', 'DIRECT'],
  ]);
  evaluate(Core.rule(s, 'mail.example.org', 'reset'), [['mail.example.org', socks]]);
});
test('URLs reduce to ASCII hostnames, privileged pages and local addresses ignored', () => {
  assert.equal(
    Core.site('https://alice:pw@BÜCHER.example/secret?token=123'),
    'xn--bcher-kva.example',
  );
  for (const s of ['file:///tmp/x', 'about:blank', 'chrome://settings', 'http://[::1]/', 'invalid'])
    assert.equal(Core.site(s), '');
  for (const name of [
    '',
    '.',
    'example.org:8080',
    'example. org',
    'a;alert(1)',
    'x"',
    '*.org',
    'a@b',
    'a/b',
    'a?evil',
    'scheme://x',
    'a%22',
    'a\\b',
  ])
    assert.throws(() => Core.host(name), /bad_host/);
});
test('imports are atomic and reject credentials, paths, duplicates and unsupported formats', () => {
  for (const text of [
    'https://user:pw@example.org:1234',
    'a:1:b:c',
    'https://server:8080/path',
    'vless://example.com:1',
    'ftp://a:100',
    'example.org:0',
    'a:65536',
    'a:1#a\u202eb',
    'a:1\nhttp://a:1',
    'abc:12\nbad',
  ]) {
    assert.throws(() => Core.add(standalone, text, 'http'), text);
    assert.equal(standalone.proxies.length, 0);
  }
  assert.throws(
    () =>
      Core.add(
        standalone,
        Array.from({ length: 101 }, (_, i) => 'host:' + (1 + i)).join('\n'),
        'http',
      ),
    /proxy_limit/,
  );
});
test('standalone selection, ordered backups and removal never add direct fallback', () => {
  let s = Core.add(
    { ...standalone, enabled: true },
    '# comment\r\none.example:111#Home\r\nhttps://two.example:222\nsocks5://[2001:db8::1]:333',
    'http',
  );
  assert.equal(Core.selected(s).name, 'Home');
  assert.throws(() => Core.remove(s, s.selected), /in_use/);
  s = Core.choose(s, s.proxies[1].id);
  evaluate(s, [['example.org', 'HTTPS two.example:222']]);
  s = { ...s, fallback: true };
  evaluate(s, [
    ['example.org', 'HTTPS two.example:222; PROXY one.example:111; SOCKS5 [2001:db8::1]:333'],
  ]);
  s = Core.remove(s, s.proxies[2].id);
  s = Core.remove(s, s.proxies[0].id);
  assert.equal(s.fallback, false);
  assert.throws(() => Core.choose(s, 'unknown'), /no_proxy/);
});
test('server labels stay out of PAC data, rules cap can still be edited', () => {
  const s = Core.add(standalone, 'example.org:80', 'http', '" ; DIRECT //');
  assert.equal(Core.pac(s).includes(' ; DIRECT //'), false);
  let many = desktop;
  for (let i = 0; i < 200; i++) many = Core.rule(many, 'site' + i + '.com', 'never');
  assert.throws(() => Core.rule(many, 'extra.com', 'never'), /rule_limit/);
  assert.equal(Core.rule(many, 'site1.com', 'always').rules.length, 200);
});

test('mixed app, direct, group and single routes keep the most specific exception', () => {
  let s = Core.add(desktop, 'http://a.test:80\nsocks5://b.test:81\nhttps://c.test:82', 'http');
  const [a, b, c] = s.proxies.map((p) => p.id);
  s = Core.withGroup(s, { id: 'g-one', auto: false, name: 'Group', members: [a, b] });
  s = Core.setTarget(s, 'site', 'g-one', 'work.test');
  s = Core.setTarget(s, 'site', c, 'team.work.test');
  s = Core.setTarget(s, 'site', 'direct', 'skip.team.work.test');
  evaluate(s, [
    ['work.test', 'PROXY a.test:80; SOCKS5 b.test:81'],
    ['team.work.test', 'HTTPS c.test:82'],
    ['cdn.skip.team.work.test', 'DIRECT'],
    ['outside.test', socks],
    ['localhost', 'DIRECT'],
  ]);
  assert.throws(() => Core.discard(s, b, []), /in_use/);
  assert.throws(() => Core.discard(s, c, []), /in_use/);
  assert.throws(() => Core.discard(s, 'g-one', []), /in_use/);
  assert.equal(Core.target(s, 'team.work.test', [{ tabId: 1, id: a }], 1, true), a);
  assert.equal(Core.target(s, 'team.work.test', [{ tabId: 1, id: a }], 2, true), c);
  assert.equal(Core.target(s, '127.0.0.1', [{ tabId: 1, id: a }], 1, true), 'direct');
  assert.deepEqual(Core.firefoxRoute(s, 'g-one'), [
    { type: 'http', host: 'a.test', port: 80 },
    { type: 'socks', host: 'b.test', port: 81, proxyDNS: true },
  ]);
  assert.equal(Core.firefoxRoute({ ...s, allowDirect: true }, c).at(-1).type, 'direct');
});
test('groups rank passed checks ahead of unknown and failed, never include metered entries', () => {
  let s = Core.add(standalone, 'a.test:1\nb.test:2\nc.test:3\nd.test:4', 'http');
  const [a, b, c, d] = s.proxies;
  a.failed = true;
  c.ms = 15;
  d.ms = 3;
  const group = { id: 'g-1', auto: true, name: 'First', members: s.proxies.map((p) => p.id) };
  const next = Core.withGroup(s, group);
  assert.deepEqual(
    Core.members(next, group.id).map((p) => p.id),
    [d.id, c.id, b.id, a.id],
  );
  assert.equal(
    Core.chain({ ...next, allowDirect: true }, group.id),
    'PROXY d.test:4; PROXY c.test:3; PROXY b.test:2; PROXY a.test:1; DIRECT',
  );
  assert.throws(() => Core.withGroup(s, { ...group, members: [a.id, a.id] }));
  assert.throws(() => Core.withGroup(s, { ...group, members: ['unknown', a.id] }));
  d.metered = true;
  assert.throws(() => Core.withGroup(s, group), /bad_group/);
});
test('Chrome short-lived PAC entries affect only exact destinations and expire', () => {
  const s = Core.add(desktop, 'https://p.test:123', 'http');
  const t = [{ host: 'app.test', id: s.proxies[0].id }];
  for (const [expiry, expected] of [
    [Date.now() + 60000, 'HTTPS p.test:123'],
    [1, socks],
  ]) {
    const c = vm.createContext({});
    vm.runInContext(Core.pac(s, t, expiry), c);
    assert.equal(c.FindProxyForURL('', 'app.test'), expected);
    assert.equal(c.FindProxyForURL('', 'sub.app.test'), socks);
  }
});
test('settings restore only accepts references to real library entries', () => {
  const s = Core.add(standalone, 'a.test:101\nb.test:202', 'http');
  const [a, b] = s.proxies.map((p) => p.id);
  const data = {
    keys: false,
    allowDirect: false,
    groups: [{ id: 'g-test', name: 'Test', members: [b, a], auto: false }],
    rules: [{ host: 'example.org', id: 'direct' }],
    defaultId: 'g-test',
  };
  const restored = Core.restore(s, data);
  assert.equal(Core.defaultId(restored), 'g-test');
  assert.equal(Core.chain(restored), 'PROXY b.test:202; PROXY a.test:101');
  assert.equal(restored.enabled, false);
  for (const change of [
    { defaultId: 'http://evil.test:1' },
    { rules: [{ host: 'localhost', id: b }] },
    { allowDirect: 'true' },
    { groups: [] },
  ])
    assert.throws(() => Core.restore(s, { ...data, ...change }));
});
