// SPDX-License-Identifier: MPL-2.0
'use strict';
// Import is local and side-effect free. Only publicEntry() results belong in saved settings.
const ProxyImport = (() => {
  const maxBytes = 1024 * 1024;
  const types = ['http', 'https', 'socks5'];
  const aliases = {
    host: ['host', 'ip', 'hostname', 'server', 'proxyhost', 'proxyip', 'gateway'],
    address: ['proxy', 'url', 'address', 'endpoint', 'proxyurl', 'proxyaddress'],
    port: ['port', 'proxyport'],
    username: ['user', 'username', 'login', 'proxyuser', 'proxyusername'],
    password: ['password', 'pass', 'pwd', 'proxypassword'],
    scheme: ['type', 'protocol', 'scheme', 'proxytype'],
    name: ['name', 'label', 'nickname'],
  };
  function fail(code) {
    throw new Error(code);
  }
  function login(username = '', password = '') {
    if (!username && !password) return null;
    if (!username || !password) fail('incomplete');
    if (
      [username, password].some(
        (s) => typeof s !== 'string' || s.length > 512 || /[\x00-\x1f\x7f]/.test(s),
      ) ||
      username.includes(':')
    )
      fail('bad_login');
    return { username, password };
  }
  function plain(o, defaultType) {
    const scheme = (o.scheme || defaultType).trim().toLowerCase();
    if (scheme === 'vless') fail('vless');
    if (!types.includes(scheme)) fail('protocol');
    const name = o.name?.trim() || '';
    if (typeof o.host !== 'string' || !o.host.trim()) fail('bad_host');
    const host = Core.host(o.host);
    if (!/^\d{1,5}$/.test(String(o.port))) fail('bad_port');
    const endpoint = Core.parseLine(scheme + '://' + host + ':' + o.port, scheme, name);
    const auth = login(o.username, o.password);
    if (auth && scheme === 'socks5') fail('socks_login');
    if (auth && (endpoint.name.includes(auth.username) || endpoint.name.includes(auth.password)))
      endpoint.name = host;
    return { ...endpoint, auth };
  }
  function parseAddress(input, defaultType, fields = {}) {
    let rest = input.trim();
    const prefix = /^([a-z0-9]+):\/\//i.exec(rest);
    const scheme = prefix ? prefix[1].toLowerCase() : fields.scheme?.trim().toLowerCase();
    if (scheme === 'vless') fail('vless');
    if (prefix && fields.scheme && scheme !== fields.scheme.trim().toLowerCase())
      fail('conflicting_type');
    if (prefix) rest = rest.slice(prefix[0].length);
    let username = fields.username || '',
      password = fields.password || '',
      name = fields.name || '';
    // Provider host:port:user:password rows use literal passwords, including colons and #.
    const suffix = /^(\[[^\]]+\]|[^:@\/#\s]+):(\d{1,5}):([^:]+):(.*)$/.exec(rest);
    if (suffix) {
      // Avoid interpreting a numeric password prefix as a gateway port.
      if (/@(?:\[[^\]]+\]|[^:@\s/]+):\d{1,5}\/?(?:#.*)?$/.test(rest)) fail('ambiguous');
      if (username || password) fail('conflicting_login');
      return plain(
        {
          host: suffix[1],
          port: suffix[2],
          username: suffix[3],
          password: suffix[4],
          scheme,
          name,
        },
        defaultType,
      );
    }
    const at = rest.lastIndexOf('@');
    if (at >= 0) {
      if (username || password) fail('conflicting_login');
      const userinfo = rest.slice(0, at),
        split = userinfo.indexOf(':');
      if (split <= 0) fail('incomplete');
      username = userinfo.slice(0, split);
      password = userinfo.slice(split + 1);
      if (prefix) {
        try {
          username = decodeURIComponent(username);
          password = decodeURIComponent(password);
        } catch {
          fail('bad_encoding');
        }
      }
      rest = rest.slice(at + 1);
    }
    const parts = /^(\[[^\]]+\]|[^:\s/?#@]+):(\d{1,5})\/?(?:#(.+))?$/.exec(rest);
    if (!parts) fail('format');
    return plain(
      { host: parts[1], port: parts[2], scheme, username, password, name: name || parts[3] },
      defaultType,
    );
  }
  function fromFields(fields, type) {
    const { host, address, port, scheme, name, username, password } = fields;
    if (port) {
      const h = (host || address || '').trim();
      if (/:\/\//.test(h)) return parseAddress(h + ':' + String(port).trim(), type, fields);
      return plain(
        {
          host: h.includes(':') && !h.startsWith('[') ? '[' + h + ']' : h,
          port: String(port).trim(),
          name,
          username,
          password,
          scheme,
        },
        type,
      );
    }
    if (!host && !address) fail('format');
    return parseAddress(host || address, type, fields);
  }
  function csvFields(line, delimiter) {
    const cells = [];
    let field = '',
      quoted = false,
      ended = false;
    for (let i = 0; i < line.length; i++) {
      const c = line[i];
      if (quoted) {
        if (c === '"' && line[i + 1] === '"') {
          field += '"';
          i++;
        } else if (c === '"') {
          quoted = false;
          ended = true;
        } else field += c;
      } else if (c === delimiter) {
        cells.push(ended ? field : field.trim());
        field = '';
        ended = false;
      } else if (c === '"' && !field.trim() && !ended) {
        quoted = true;
        field = '';
      } else if (ended) {
        if (!/\s/.test(c)) fail('csv');
      } else if (c === '"') fail('csv');
      else field += c;
      if (cells.length > 40) fail('csv');
    }
    if (quoted) fail('csv');
    cells.push(ended ? field : field.trim());
    return cells;
  }
  function columns(row) {
    const names = row.map((s) => s.toLowerCase().replace(/[\s_-]+/g, ''));
    const keys = names.map((s) => Object.keys(aliases).find((k) => aliases[k].includes(s)));
    if (!keys.includes('host') && !keys.includes('address')) return null;
    if (row.length > 1 && keys.filter(Boolean).length < 2) return null;
    const known = keys.filter(Boolean);
    if (
      new Set(known).size !== known.length ||
      (known.includes('address') && known.includes('host'))
    )
      fail('csv');
    return keys;
  }
  function unheaded(row) {
    if (row.length === 1) return { address: row[0] };
    const type = (s) => types.includes(s.toLowerCase());
    let scheme = '';
    if (row.length >= 3 && type(row[0])) scheme = row.shift();
    else if ([3, 5].includes(row.length) && type(row.at(-1)) && /^\d+$/.test(row[1]))
      scheme = row.pop();
    if (row.length === 3 && row[0].includes(':'))
      return { address: row[0], username: row[1], password: row[2], scheme };
    if (row.length !== 2 && row.length !== 4) fail('csv');
    return { host: row[0], port: row[1], username: row[2], password: row[3], scheme };
  }
  function parse({ text, manual, type = 'http', name = '', csv = false }) {
    if (manual) {
      if (!manual.host || !manual.port) fail('manual');
      return [{ ...fromFields({ ...manual, name }, type), line: 1 }];
    }
    if (
      typeof text !== 'string' ||
      text.length > maxBytes ||
      new TextEncoder().encode(text).length > maxBytes
    )
      fail('size');
    const rows = text
      .replace(/^\uFEFF/, '')
      .split(/\r\n?|\n/)
      .map((text, i) => ({ text: text.trim(), line: i + 1 }))
      .filter((r) => r.text && !r.text.startsWith('#'));
    if (!rows.length) fail('empty');
    if (rows.length > 101) fail('proxy_limit');
    const first = rows[0].text;
    // Keep literal punctuation in TXT passwords. A CSV file or a column header is explicit.
    const delimiter = /[\t,;]/.exec(first)?.[0];
    let keys = null;
    const split =
      delimiter &&
      (csv ||
        first.startsWith('"') ||
        (!/^(\w+:\/\/)?(\[[^\]]+\]|[^\s,;:@]+):\d+:/.test(first) &&
          (!first.includes('@') || /^[^\s,;:@]+[,;\t]\d+[,;\t]/.test(first))));
    if (split) {
      try {
        keys = columns(csvFields(first, delimiter));
      } catch (e) {
        e.line = rows[0].line;
        throw e;
      }
      if (keys) rows.shift();
    }
    if (!rows.length) fail('empty');
    if (rows.length > 100) fail('proxy_limit');
    const seen = new Set();
    return rows.map(({ text, line }) => {
      try {
        let p;
        if (split) {
          const fields = csvFields(text, delimiter);
          if (keys && keys.length !== fields.length) fail('csv');
          const item = keys
            ? Object.fromEntries(keys.flatMap((k, i) => (k ? [[k, fields[i]]] : [])))
            : unheaded(fields);
          if (name && rows.length === 1) item.name = name;
          p = fromFields(item, type);
        } else p = parseAddress(text, type, { name: rows.length === 1 ? name : '' });
        if (seen.has(p.id)) fail('duplicate');
        seen.add(p.id);
        return { ...p, line };
      } catch (e) {
        e.line = line;
        throw e;
      }
    });
  }
  function publicEntry(item) {
    const p = plain({ scheme: item.scheme, host: item.host, port: item.port, name: item.name }, '');
    if (item.id !== p.id) fail('format');
    if (item.auth && p.scheme === 'socks5') fail('socks_login');
    return {
      scheme: p.scheme,
      host: p.host,
      port: p.port,
      id: p.id,
      name: p.name,
      metered: item.metered === true,
      login: !!item.auth,
    };
  }
  function append(s, items) {
    if (!Array.isArray(items) || !items.length) fail('empty');
    if (s.proxies.length + items.length > 100) fail('proxy_limit');
    const proxies = [...s.proxies];
    for (const item of items) {
      const p = publicEntry(item);
      const error = proxies.some((r) => r.id === p.id)
        ? 'duplicate'
        : proxies.some((r) => r.host === p.host && r.port === p.port && (r.login || p.login))
          ? 'gateway'
          : '';
      if (error) throw Object.assign(Error(error), { line: item.line });
      proxies.push(p);
    }
    return { ...s, proxies, selected: s.selected || proxies[0].id };
  }
  return { parse, publicEntry, append, login, maxBytes };
})();
if (typeof module !== 'undefined') module.exports = ProxyImport;
