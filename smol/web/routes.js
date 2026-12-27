// SPDX-License-Identifier: MPL-2.0
'use strict';
// Translate stored routes and the bridge snapshot to the popup. No browsing history is queried.
const address = (p) => p.host + ':' + p.port;
const hasLabel = (p) => p.name && p.name !== p.host && p.name !== address(p);
const proxyName = (p) => (p.host && !hasLabel(p) ? address(p) : p.name);
const Routes = (() => {
  const regions = { XX: 'Unknown' };
  const names = new Intl.DisplayNames(['en'], { type: 'region', fallback: 'none' });
  for (const a of 'ABCDEFGHIJKLMNOPQRSTUVWXYZ')
    for (const b of 'ABCDEFGHIJKLMNOPQRSTUVWXYZ') {
      const cc = a + b,
        name = names.of(cc);
      if (name && cc !== 'XX' && cc !== 'ZZ') regions[cc] = name;
    }
  function model(data, current) {
    const { config: c, temps, events, live, rtc } = data;
    const servers = c.proxies.map((p) => ({
      ...p,
      cc: p.cc || 'XX',
      protocol: p.scheme.toUpperCase(),
    }));
    const pc = (live?.servers || []).map((r) => ({
      ...r,
      delay: r.ms,
      cc: r.cc || 'XX',
      name: short(r),
      ms: r.selected ? (live.ms ?? r.ms) : r.ms,
    }));
    const tabs = temps.map((t) => ({ id: t.tabId, host: t.host, title: t.host, override: t.id }));
    // Chrome matches the hostname even in another tab. Keep the owner for Clear.
    const temp = tabs.find((t) => (firefox ? t.id === current.id : t.host === current.host));
    const activeTab = {
      ...current,
      title: current.host,
      override: temp?.override,
      owner: temp?.id,
    };
    return {
      enabled: c.enabled,
      defaultId: Core.defaultId(c) || 'direct',
      keys: c.keys !== false,
      protected: !c.allowDirect,
      tabs,
      activeTab,
      servers,
      pc,
      pcAuto: !!live?.auto,
      desktopGroups: data.desktopGroups || [],
      activeGroup: live?.activeGroup || null,
      groups: c.groups || [],
      history: events,
      webrtc: rtc,
      rules: new Map(c.rules.map((r) => [r.host, Core.ruleId(c, r)])),
      blocked: new Set(servers.filter((p) => p.failed).map((p) => p.id)),
    };
  }
  function siteRule(s, host) {
    const key = [...s.rules.keys()]
      .filter((h) => host === h || host.endsWith('.' + h))
      .sort((a, b) => b.length - a.length)[0];
    return key
      ? { scope: 'site', host: key, id: s.rules.get(key) }
      : { scope: 'all', id: s.defaultId };
  }
  const source = (s, t) =>
    t?.override ? { scope: 'tab', id: t.override } : siteRule(s, t?.host || '');
  function desktopMembers(s, group) {
    const available = new Map(s.pc.map((p) => [p.id, p]));
    const members = group.members.map(
      (id) => available.get(id) || { id, name: short({ id }), cc: 'XX', missing: true },
    );
    const delay = (p) => (Number.isFinite(p.delay) ? p.delay : Infinity);
    return group.auto ? members.sort((a, b) => delay(a) - delay(b)) : members;
  }
  function describe(s, id) {
    const group = s.groups.find((g) => g.id === id);
    let list = [];
    if (id === 'app') {
      const current = s.pc.find((p) => p.selected);
      if (current)
        list = [
          current,
          ...(s.pcAuto
            ? s.activeGroup
              ? desktopMembers(s, s.activeGroup).filter(
                  (p) => !p.missing && !p.selected && !p.metered && !p.blocked,
                )
              : s.pc.filter((p) => p.ready && !p.selected && !p.blocked && !p.metered)
            : []),
        ];
    } else if (id && id !== 'direct') {
      list = Core.members(config, id).map((item) => s.servers.find((p) => p.id === item.id));
    }
    const cc = list.length && list.every((p) => p.cc === list[0].cc) ? list[0].cc : 'XX';
    const name =
      group?.name ||
      (id === 'app'
        ? 'Watchdog Desktop'
        : id === 'direct'
          ? 'Direct connection'
          : list[0]
            ? proxyName(list[0])
            : 'Unavailable');
    return { name, cc, group, list, ready: list, first: list[0], id };
  }
  function resolve(s, t) {
    const policy = source(s, t),
      a = describe(s, policy.id);
    const bad =
      level !== 'controlled_by_this_extension' ||
      (a.id === 'app' &&
        (!live?.ok ||
          live.port !== config.port ||
          !['verified', 'unverified'].includes(live.state)));
    const status = !s.enabled
      ? 'paused'
      : bad
        ? 'blocked'
        : a.id === 'direct'
          ? 'direct'
          : a.first
            ? 'on'
            : 'blocked';
    return { ...a, policy, status, server: status === 'on' ? a.first : null };
  }
  return { model, regions, siteRule, source, describe, resolve, desktopMembers };
})();
