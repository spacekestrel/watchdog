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
