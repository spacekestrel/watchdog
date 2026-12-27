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
  function primary(s) {
    return s.mode === 'companion' ? 'app' : s.selected;
  }
  function defaultId(s) {
    return s.scope === 'listed' ? 'direct' : primary(s);
  }
  function ruleId(s, r) {
    return r.id || (r.proxy ? primary(s) : 'direct');
  }
  function target(s, h, overrides = [], tabId = -1, firefox = false) {
    h = h.toLowerCase().replace(/\.$/, '');
    if (loopback(h)) return 'direct';
    const temp = overrides.find((t) => (firefox ? t.tabId === tabId : t.host === h));
    if (temp) return temp.id;
    const r = s.rules
      .slice()
      .sort((a, b) => b.host.length - a.host.length)
      .find((r) => h === r.host || h.endsWith('.' + r.host));
    return r ? ruleId(s, r) : defaultId(s);
  }
  function route(s, h) {
    return s.enabled && target(s, h) !== 'direct';
  }
  function rank(p) {
    return p.failed ? Infinity : (p.ms ?? Number.MAX_SAFE_INTEGER);
  }
  function members(s, id) {
    const group = s.groups?.find((g) => g.id === id);
    if (!group) {
      const p = s.proxies.find((p) => p.id === id);
      if (!p) throw Error('no_proxy');
      return s.fallback && s.selected === id ? [p, ...backups(s)] : [p];
    }
    const items = group.members.map((key) => s.proxies.find((p) => p.id === key));
    if (items.length < 2 || items.some((p) => !p || p.metered)) throw Error('bad_group');
    return group.auto ? items.sort((a, b) => rank(a) - rank(b)) : items;
  }
  function chain(s, id = primary(s)) {
    if (id === 'direct') return 'DIRECT';
    const route =
      id === 'app'
        ? 'SOCKS5 127.0.0.1:' + port(s.port)
        : members(s, id)
            .map((p) => {
              if (!Object.hasOwn(tags, p.scheme)) throw Error('protocol');
              return tags[p.scheme] + ' ' + host(p.host) + ':' + port(p.port);
            })
            .join('; ');
    return route + (s.allowDirect ? '; DIRECT' : '');
  }
  // Serialize only validated endpoints and host names. Labels and login data never enter PAC.
  function pac(s, temps = [], expires = 0) {
    const paths = [],
      indexes = new Map();
    function index(id) {
      if (!indexes.has(id)) indexes.set(id, paths.push(chain(s, id)) - 1);
      return indexes.get(id);
    }
    const def = index(defaultId(s));
    const sites = s.rules
      .map((r) => [host(r.host), index(ruleId(s, r))])
      .sort((a, b) => b[0].length - a[0].length);
    const temporary = temps.map((t) => [host(t.host), index(t.id)]);
    return (
      '// Watchdog Smol\n' +
      loopback.toString() +
      '\n' +
      'var paths=' +
      JSON.stringify(paths) +
      ',rules=' +
      JSON.stringify(sites) +
      ',temp=' +
      JSON.stringify(temporary) +
      ';\n' +
      'function FindProxyForURL(url,host){var h=host.toLowerCase().replace(/\\.$/,""),i;' +
      'if(loopback(h))return "DIRECT";' +
      (temporary.length
        ? 'if(Date.now()<' +
          JSON.stringify(expires) +
          ')for(i=0;i<temp.length;i++)if(h===temp[i][0])return paths[temp[i][1]];'
        : '') +
      'for(i=0;i<rules.length;i++)if(h===rules[i][0]||h.endsWith("."+rules[i][0]))return paths[rules[i][1]];' +
      'return paths[' +
      def +
      '];}'
    );
  }
  function firefoxRoute(s, id) {
    if (id === 'direct') return { type: 'direct' };
    const list =
      id === 'app' ? [{ scheme: 'socks5', host: '127.0.0.1', port: port(s.port) }] : members(s, id);
    const result = list.map((p) => ({
      type: p.scheme === 'socks5' ? 'socks' : p.scheme,
      host: p.host.replace(/^\[|\]$/g, ''),
      port: p.port,
      ...(p.scheme === 'socks5' ? { proxyDNS: true } : {}),
    }));
    if (s.allowDirect) result.push({ type: 'direct' });
    return result;
  }
  function label(name, size = 64) {
    if (
      typeof name !== 'string' ||
      !name.trim() ||
      name.length > size ||
      /[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]/.test(name)
    )
      throw Error('label');
    return name.trim();
  }
  function withGroup(s, g) {
    const name = label(g.name, 32);
    const groups = (s.groups || []).filter((x) => x.id !== g.id);
    if (
      typeof g.id !== 'string' ||
      !/^g[a-z0-9-]{1,48}$/.test(g.id) ||
      typeof g.auto !== 'boolean' ||
      !Array.isArray(g.members) ||
      g.members.length > 100 ||
      new Set(g.members).size !== g.members.length ||
      groups.length >= 50 ||
      groups.some((x) => x.name.toLowerCase() === name.toLowerCase())
    )
      throw Error('bad_group');
    const next = {
      ...s,
      groups: [...groups, { id: g.id, name, members: g.members.slice(), auto: g.auto }],
    };
    members(next, g.id);
    return next;
  }
  function setTarget(s, scope, id, name) {
    if (id && !['direct', 'app'].includes(id)) members(s, id);
    if (scope === 'site') {
      const key = host(name);
      const next = rule(s, key, 'reset');
      if (id) {
        if (next.rules.length >= 200) throw Error('rule_limit');
        next.rules.push({ host: key, proxy: id !== 'direct', id });
      }
      return next;
    }
    if (scope !== 'all' || !id) throw Error('unknown');
    if (id === 'direct') return { ...s, scope: 'listed' };
    if (id === 'app') return { ...s, mode: 'companion', scope: 'all' };
    return { ...s, mode: 'standalone', scope: 'all', selected: id, fallback: false };
  }
  function discard(s, id, temps) {
    if (
      s.rules.some((r) => ruleId(s, r) === id) ||
      temps.some((t) => t.id === id) ||
      s.groups?.some((g) => g.members.includes(id)) ||
      (s.enabled && defaultId(s) === id)
    )
      throw Error('in_use');
    const groups = (s.groups || []).filter((g) => g.id !== id);
    const proxies = s.proxies.filter((p) => p.id !== id);
    return {
      ...s,
      groups,
      proxies,
      selected: s.selected === id ? proxies[0]?.id || null : s.selected,
      fallback: s.fallback && proxies.length > 1,
    };
  }
  function usesApp(s, temps) {
    return (
      defaultId(s) === 'app' ||
      s.rules.some((r) => ruleId(s, r) === 'app') ||
      temps.some((t) => t.id === 'app')
    );
  }
  function restore(s, data) {
    if (
      !Array.isArray(data.groups) ||
      !Array.isArray(data.rules) ||
      data.rules.length > 200 ||
      typeof data.keys !== 'boolean' ||
      typeof data.allowDirect !== 'boolean'
    )
      throw Error('invalid');
    let next = {
      ...s,
      groups: [],
      rules: [],
      keys: data.keys,
      allowDirect: data.allowDirect,
      fallback: false,
      selected: s.proxies.some((p) => p.id === s.selected) ? s.selected : s.proxies[0]?.id || null,
    };
    for (const group of data.groups) next = withGroup(next, group);
    next = setTarget(next, 'all', data.defaultId);
    for (const r of data.rules) {
      if (!r.id || typeof r.host !== 'string') throw Error('invalid');
      next = setTarget(next, 'site', r.id, r.host);
    }
    if (next.rules.length !== data.rules.length) throw Error('invalid');
    return next;
  }
  function canSendLogin(proxy, firefox) {
    return proxy.scheme === 'https' || (!firefox && proxy.scheme === 'http');
  }
  return {
    target,
    defaultId,
    ruleId,
    primary,
    label,
    withGroup,
    members,
    rank,
    discard,
    setTarget,
    usesApp,
    restore,
    firefoxRoute,
    canSendLogin,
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
