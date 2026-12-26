// SPDX-License-Identifier: MPL-2.0
'use strict';
const Core = (() => {
  function initial() {
    return {
      enabled: false,
      mode: 'companion',
      port: null,
      scope: 'all',
      rules: [],
      proxies: [],
      selected: null,
      fallback: false,
    };
  }
  function host(text) {
    const raw = String(text).trim().toLowerCase().replace(/\.$/, '');
    if (!raw || /[\s\/@?#%\\]/.test(raw) || (raw.includes(':') && !/^\[[a-f0-9:]+\]$/.test(raw)))
      throw Error('bad_host');
    let value;
    try {
      value = new URL('http://' + raw).hostname.replace(/\.$/, '');
    } catch {
      throw Error('bad_host');
    }
    if (
      value.length > 253 ||
      (!value.startsWith('[') &&
        !value.split('.').every((p) => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(p)))
    )
      throw Error('bad_host');
    return value;
  }
  function site(url) {
    try {
      const u = new URL(url);
      if (!['http:', 'https:'].includes(u.protocol)) return '';
      const name = host(u.hostname);
      return loopback(name) ? '' : name;
    } catch {
      return '';
    }
  }
  function loopback(h) {
    return (
      h === 'localhost' ||
      h.endsWith('.localhost') ||
      h === '[::1]' ||
      h === '::1' ||
      /^127(?:\.\d{1,3}){3}$/.test(h)
    );
  }
  function port(n) {
    if (!Number.isInteger(n) || n < 1 || n > 65535) throw Error('bad_port');
    return n;
  }
  function rule(s, name, how) {
    const key = host(name);
    if (loopback(key)) throw Error('local');
    const rules = s.rules.filter((r) => r.host !== key);
    if (how === 'only') return { ...s, scope: 'listed', rules: [{ host: key, proxy: true }] };
    if (how !== 'reset') {
      if (!['always', 'never'].includes(how)) throw Error('unknown');
      if (rules.length >= 200) throw Error('rule_limit');
      rules.push({ host: key, proxy: how === 'always' });
    }
    return { ...s, rules };
  }
  // Also emitted verbatim inside the local, data-only PAC. Most specific host wins.
  function matches(h, rules, all) {
    h = h.toLowerCase().replace(/\.$/, '');
    if (loopback(h)) return false;
    for (var i = 0; i < rules.length; i++) {
      var domain = rules[i].host;
      if (h === domain || h.endsWith('.' + domain)) return rules[i].proxy;
    }
    return all;
  }
  function sorted(s) {
    return s.rules
      .map((r) => ({ host: host(r.host), proxy: r.proxy === true }))
      .sort((a, b) => b.host.length - a.host.length);
  }
  function route(s, h) {
    return s.enabled && matches(h, sorted(s), s.scope === 'all');
  }
  const tags = { http: 'PROXY', https: 'HTTPS', socks5: 'SOCKS5' };
  function parseLine(text, protocol, label) {
    if (text.includes('@')) throw Error('credentials');
    const parts = /^(?:([a-z0-9]+):\/\/)?(\[[a-f0-9:]+\]|[^:\s/?#]+):(\d{1,5})\/?(?:#(.+))?$/i.exec(
      text,
    );
    if (!parts) throw Error('format');
    const scheme = (parts[1] || protocol).toLowerCase();
    if (!Object.hasOwn(tags, scheme)) throw Error('protocol');
    const server = host(parts[2]),
      n = port(Number(parts[3]));
    const name = (label || parts[4] || server).trim();
    if (!name || name.length > 64 || /[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]/.test(name))
      throw Error('label');
    return { scheme, host: server, port: n, name, id: scheme + '://' + server + ':' + n };
  }
  function add(s, text, protocol, label = '') {
    if (typeof text !== 'string' || text.length > 32000) throw Error('format');
    const lines = text
      .split(/\r?\n/)
      .map((x, i) => ({ text: x.trim(), line: i + 1 }))
      .filter((x) => x.text && !x.text.startsWith('#'));
    if (!lines.length) throw Error('format');
    const proxies = [...s.proxies];
    for (const item of lines) {
      try {
        const p = parseLine(item.text, protocol, lines.length === 1 ? label : '');
        if (proxies.some((r) => r.id === p.id)) throw Error('duplicate');
        if (proxies.length === 100) throw Error('proxy_limit');
        proxies.push(p);
      } catch (error) {
        // The popup can pinpoint the error without echoing a private proxy address.
        error.line = item.line;
        throw error;
      }
    }
    if (proxies.length > 100) throw Error('proxy_limit');
    return { ...s, proxies, selected: s.selected || proxies[0].id };
  }
  function selected(s) {
    return s.proxies.find((p) => p.id === s.selected);
  }
  function choose(s, id) {
    if (!s.proxies.some((p) => p.id === id)) throw Error('no_proxy');
    return { ...s, selected: id };
  }
  function remove(s, id) {
    if (s.enabled && id === s.selected) throw Error('in_use');
    const proxies = s.proxies.filter((p) => p.id !== id);
    return {
      ...s,
      proxies,
      selected: s.selected === id ? proxies[0]?.id || null : s.selected,
      fallback: s.fallback && proxies.length > 1,
    };
  }
  function backups(s) {
    return s.proxies.filter((p) => p.id !== s.selected && !p.metered);
  }
  function candidates(s) {
    const primary = selected(s);
    if (s.mode !== 'standalone' || !primary) throw Error('no_proxy');
    return s.fallback ? [primary, ...backups(s)] : [primary];
  }
  function chain(s) {
    if (s.mode === 'companion') return 'SOCKS5 127.0.0.1:' + port(s.port);
    return candidates(s)
      .map((p) => {
        if (!Object.hasOwn(tags, p.scheme)) throw Error('protocol');
        return tags[p.scheme] + ' ' + host(p.host) + ':' + port(p.port);
      })
      .join('; ');
  }
  function pac(s) {
    const proxy = JSON.stringify(chain(s));
    return (
      '// Watchdog Smol\n' +
      loopback.toString() +
      '\n' +
      matches.toString() +
      '\nfunction FindProxyForURL(url,host){return matches(host,' +
      JSON.stringify(sorted(s)) +
      ',' +
      (s.scope === 'all') +
      ')?' +
      proxy +
      ':"DIRECT";}'
    );
  }
  return {
    backups,
    candidates,
    parseLine,
    add,
    selected,
    choose,
    remove,
    initial,
    host,
    site,
    port,
    rule,
    route,
    pac,
    chain,
    loopback,
  };
})();
if (typeof module !== 'undefined') module.exports = Core;
