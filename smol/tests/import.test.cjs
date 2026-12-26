// SPDX-License-Identifier: MPL-2.0
const test = require('node:test');
const assert = require('node:assert/strict');
const Core = (global.Core = require('../web/core.js'));
const { parse, append, publicEntry, maxBytes } = require('../web/import-list.js');
const fresh = () => ({ ...Core.initial(), mode: 'standalone' });
test('TXT provider syntax, URL encoding, named endpoints and IPv6', () => {
  const list = parse({
    text: '\uFEFF# comment\r\n1.2.3.4:80\r\nsocks5://example.org:1080#Office\nhttps://us%40er:pa%3Ass@server.org:443\nhost.example.org:3128:alpha:p:a@ss#word\nalpha:fake@[2001:db8::1]:8080',
    type: 'https',
  });
  assert.equal(list.length, 5);
  assert.equal(list[0].scheme, 'https');
  assert.equal(list[1].name, 'Office');
  assert.deepEqual(list[2].auth, { username: 'us@er', password: 'pa:ss' });
  assert.equal(list[3].auth.password, 'p:a@ss#word');
  assert.equal(list[4].host, '[2001:db8::1]');
  assert.equal(list[4].auth.username, 'alpha');
  assert.equal(list[4].line, 6);
});
test('CSV recognizes columns, aliases, quoted delimiters, reordered fields and tabs', () => {
  const text =
    'Protocol,LOGIN,PASS,IP,PORT,country,name\nHTTP,user,"a,""b""",proxy.example.org,9000,US,Office';
  const [p] = parse({ text });
  assert.equal(p.auth.password, 'a,"b"');
  assert.equal(p.name, 'Office');
  assert.equal(
    parse({ text: 'host;port;user;pass\np.example;8080;user;"foo;bar"' })[0].auth.password,
    'foo;bar',
  );
  assert.equal(parse({ text: 'https\tp.example\t8000\tuser\tpass' })[0].scheme, 'https');
  assert.equal(
    parse({ text: 'p.example,8080,alice@isp.test,pass' })[0].auth.username,
    'alice@isp.test',
  );
  assert.equal(
    parse({ text: 'proxy,username,password\nhttps://gateway.org:8080,abc,123' })[0].scheme,
    'https',
  );
  assert.equal(parse({ text: 'p.example:8000:user:comma,pass' })[0].auth.password, 'comma,pass');
});
test('Manual entry keeps optional names and handles raw IPv6', () => {
  assert.throws(() => parse({ text: 'user:123:pass@example.org:8080' }), /ambiguous/);
  const [p] = parse({
    manual: { host: '2001:db8::1', port: '3128', username: 'alice', password: 'a:b' },
    name: 'Home',
  });
  assert.equal(p.name, 'Home');
  assert.equal(p.id, 'http://[2001:db8::1]:3128');
  assert.equal(p.auth.password, 'a:b');
  assert.throws(() => parse({ manual: { host: 'p.example' } }), /manual/);
});
test('Unsupported or ambiguous rows fail together and never echo raw input', () => {
  for (const [text, code] of [
    ['vless://u@h:443', 'vless'],
    ['socks5://u:p@h:90', 'socks_login'],
    ['a:0', 'bad_port'],
    ['a:65536', 'bad_port'],
    ['ftp://h:21', 'protocol'],
    ['a:80:user:', 'incomplete'],
    ['u@p:123', 'incomplete'],
    ['http://u:x%XX@h:80', 'bad_encoding'],
    ['host,port,user,password\nh,80,u', 'csv'],
    ['host,port,user,user\nh,80,u,p', 'csv'],
    ['host,port\n"h,80', 'csv'],
    ['proxy,username,password\nhttp://a:p@h:80,u,p', 'conflicting_login'],
    ['type,proxy\nhttp,https://h:80', 'conflicting_type'],
    ['h:80\nhttp://h:80', 'duplicate'],
    ['http://u:p%0a@h:80', 'bad_login'],
    ['#nothing', 'empty'],
  ]) {
    assert.throws(
      () => parse({ text }),
      (err) => err.message === code,
      text,
    );
  }
  assert.throws(
    () => parse({ text: 'h:80\n# comment\ninvalid-secret' }),
    (e) => e.line === 3 && !e.message.includes('secret'),
  );
});
test('Import limits, duplicates and ambiguous login gateways', () => {
  const input = Array.from({ length: 100 }, (_, i) => 'p' + i + '.example:80').join('\n');
  const s = append(fresh(), parse({ text: input }));
  assert.equal(s.proxies.length, 100);
  assert.throws(() => append(s, parse({ text: 'other.org:80' })), /proxy_limit/);
  assert.throws(() => parse({ text: 'a'.repeat(maxBytes + 1) }), /size/);
  assert.throws(() => parse({ text: input + '\nother.org:80' }), /proxy_limit/);
  const first = append(fresh(), parse({ text: 'h:80:u:p' }));
  assert.throws(
    () => append(first, parse({ text: 'a:80\nh:80' })),
    (e) => e.line === 2 && e.message === 'duplicate',
  );
  assert.throws(() => append(first, parse({ text: 'https://h:80' })), /gateway/);
  assert.equal(first.proxies.length, 1);
});
test('Credentials never enter saved entries, names or routing rules, even if a label repeats login details', () => {
  const items = parse({ text: 'https://privateuser:privatepass@gateway.org:443#privateuser-us' });
  const saved = append(fresh(), items);
  assert.equal(saved.proxies[0].login, true);
  assert.doesNotMatch(JSON.stringify(saved) + Core.pac(saved), /privateuser|privatepass/);
  assert.throws(() => publicEntry({ ...items[0], host: 'elsewhere.org' }), /format/);
});
test('Metered endpoints are allowed as a deliberate primary but excluded from automatic backups', () => {
  const items = parse({ text: 'a.example:8080\nb.example:8080\nc.example:8080' });
  items[1].metered = true;
  const s = append({ ...fresh(), fallback: true }, items);
  assert.doesNotMatch(Core.pac(s), /b\.example/);
  assert.match(Core.pac(s), /c\.example/);
  assert.match(Core.pac(Core.choose(s, items[1].id)), /b\.example/);
  assert.equal(s.enabled, false);
});
