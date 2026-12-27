// SPDX-License-Identifier: MPL-2.0
let edit,
  mode = 'paste',
  draft = [],
  fileText = '',
  csv = false,
  draftMetered = false,
  passedOnly = false;
const countP = (n) => n + (n === 1 ? ' proxy' : ' proxies');
const groupName = (a) => (a.group.auto ? 'Fastest first' : 'Your order');
const folded = new Set();
let showEveryServer = false;
function library() {
  const searchable = s.pc.length + s.servers.length + s.groups.length + s.desktopGroups.length > 0;
  return (
    (searchable ? search('Search country, name, port or ID') : '') +
    `<div id="items">${libraryList('')}</div>`
  );
}
const canGroupBrowser = () => s.servers.filter((p) => !p.metered).length >= 2;
function newGroup() {
  const desktop = live?.ok && desktopMatches('').length >= 2;
  const browser = canGroupBrowser();
  if (desktop && browser) return go('groupSource');
  if (desktop) return startDesktop();
  if (browser) return editGroup('');
  toast(
    live?.ok
      ? 'A group needs two unmetered servers from the same list. Blocked servers can’t join.'
      : 'Use + Add to save at least two unmetered browser proxies first.',
  );
}
function groupSource() {
  return (
    '<h2>Which proxies should work together?</h2><div class="panel">' +
    row(
      'new-desktop',
      'desktop',
      'Watchdog servers',
      'Shared backups for every app following Watchdog',
    ) +
    row('make-group', 'globe', 'Browser proxies', 'Backups for specific websites or this browser') +
    '</div>'
  );
}
function groupUsage(id) {
  const sites = [...s.rules.values()].filter((v) => v === id).length;
  const tabs = s.tabs.filter((t) => t.override === id).length;
  return [
    s.defaultId === id && 'Browser default',
    sites && 'Used on ' + sites + (sites === 1 ? ' site' : ' sites'),
    tabs && (firefox ? tabs + (tabs === 1 ? ' tab' : ' tabs') : tabs + ' temporary'),
  ]
    .filter(Boolean)
    .join(' · ');
}
function libraryRow(item, isGroup = false) {
  const a = info(item.id),
    p = a.first;
  const usage = isGroup && groupUsage(a.id);
  const title = isGroup
    ? line(a.name, usage || countP(a.list.length) + ' · ' + groupName(a))
    : proxyLine(p, p.protocol + (p.metered ? ' · Metered' : ''));
  return `<div class="ruleBox"><button ${attr(isGroup ? 'edit' : 'details', a.id)} class="cell">${flag(a.cc)}${title}${!isGroup && p.ms ? `<span class="delay">${esc(ms(p.ms))}</span>` : ''}${ico('right', 16)}</button>${btn('use-picked', usage ? 'Use for…' : 'Use', '', 'small', a.id)}</div>`;
}
function matchingServers(q) {
  return s.pc
    .filter((p) =>
      [p.cc, Routes.regions[p.cc], p.protocol, p.id]
        .join(' ')
        .toLowerCase()
        .includes(q.toLowerCase()),
    )
    .sort((a, b) => Number(b.selected) - Number(a.selected));
}
function serverList(pc, q) {
  const brief = !showEveryServer && !q;
  const rows = (brief ? pc.slice(0, 4) : pc).map(desktopRow).join('');
  const more =
    pc.length > 4 && !q
      ? btn(
          'all-servers',
          brief ? 'Show all ' + pc.length + ' servers' : 'Show fewer',
          brief ? 'down' : 'up',
          'moreRows wide',
        )
      : '';
  return rows ? `<div class="panel"><div id="pcRows">${rows}</div>${more}</div>` : '';
}
function libraryList(query) {
  const q = query.toLowerCase();
  const found = (...parts) => parts.join(' ').toLowerCase().includes(q);
  const linked = live?.ok || config.port || s.desktopGroups.length;
  const match = (p) => found(p.name, p.cc, Routes.regions[p.cc], p.protocol, p.host, p.id);
  const pc = matchingServers(q);
  const browser = s.servers.filter(match);
  const groups = s.groups.filter((g) => found(g.name) || info(g.id).list.some(match));
  const appGroups = allDesktopGroups().filter(
    (g) => found(g.name) || Routes.desktopMembers(s, g).some(match),
  );
  const display = (key, name, count, icon, body, hint, extra = '') => {
    const open = !!q || !folded.has(key);
    return `<section class="shelf"><div class="shelfTitle"><button type="button" class="shelfToggle" ${attr('fold', key)} aria-expanded="${open}" ${q ? 'disabled' : ''}>${ico(icon)}<strong>${esc(name)}</strong>${count ? `<small>${count} ${count === 1 ? 'server' : 'servers'}</small>` : ''}${q ? '' : ico(open ? 'down' : 'right', 16)}</button>${hintButton(hint)}</div>${open ? extra + body : ''}</section>`;
  };
  let html = '';
  if (linked && (!q || pc.length)) {
    const rows = serverList(pc, q);
    const extra = `<div class="between shelfNote">${note(live?.controls ? 'Switches every app using Watchdog.' : live?.ok ? 'View only. Enable controls to switch.' : 'Watchdog is unavailable.')}${refreshButton()}</div>`;
    const controls = !live?.ok
      ? btn('pc', 'Check app connection', 'desktop', 'wide')
      : !live.controls
        ? btn('unlock', 'Enable shared controls', 'lock', 'wide')
        : '';
    html += display(
      'app',
      'Watchdog app',
      pc.length,
      'desktop',
      controls +
        (rows ? rows : live?.ok ? note('Add a provider in Watchdog to see its servers here.') : ''),
      'appServers',
      extra,
    );
  }
  if (browser.length) {
    const content = '<div class="panel">' + browser.map((p) => libraryRow(p)).join('') + '</div>';
    const extra = `<div class="between shelfNote">${note('Use a separate proxy just for ' + (firefox ? 'Firefox.' : 'Chrome.'))}${s.servers.some((p) => !p.metered) ? btn('check-list', 'Test list', 'bolt', 'link') : ''}</div>`;
    html += display('servers', 'Browser only', browser.length, 'globe', content, 'servers', extra);
  }
  if (appGroups.length)
    html += display(
      'desktopGroups',
      'Watchdog groups',
      0,
      'group',
      '<div class="panel">' +
        appGroups.map(desktopGroupRow).join('') +
        '</div>' +
        desktopGroupHelp(),
      'desktopGroup',
    );
  if (groups.length)
    html += display(
      'groups',
      'Browser groups',
      0,
      'group',
      '<div class="panel">' + groups.map((g) => libraryRow(g, true)).join('') + '</div>',
      'groups',
    );
  return (
    html ||
    note(
      q
        ? 'No matches. Try another name, country or server ID.'
        : 'Use + Add to save your first proxy.',
    )
  );
}
function desktopRow(p) {
  const disabled = !live.controls || p.selected || p.metered || p.blocked;
  const tail = p.selected
    ? '<span class="onNow">Active</span>'
    : p.blocked
      ? tag('Blocked', 'rose')
      : p.metered
        ? tag('Metered')
        : desktopDelay(p.ms);
  return `<button type="button" class="cell deskRow" aria-current="${!!p.selected}" title="${esc(p.protocol)}" ${attr('pc-server', p.id)} ${disabled ? 'disabled' : ''}>${desktopLabel(p)}${tail}</button>`;
}
function desktopDelay(delay) {
  const bars = Number.isFinite(delay)
    ? `<span class="quality q${delay < 350 ? 3 : delay < 650 ? 2 : 1}" aria-hidden="true"><b></b><b></b><b></b></span>`
    : '';
  return `<span class="delay">${ms(delay)}${bars}</span>`;
}
function desktopLabel(p) {
  return (
    flag(p.cc) +
    `<span class="deskLabel">${esc(Routes.regions[p.cc] || 'Unknown')} <small>· ${esc(p.name)}</small></span>`
  );
}
function updateLibrary() {
  render($('items'), libraryList($('query')?.value.trim() || ''));
}
function showSavedGroup(section, id) {
  // Skip the creation steps so Back won't reopen a submitted form.
  if (stack.at(-1)?.view === 'groupSource') stack.pop();
  folded.delete(section);
  if (stack.at(-1)?.view === 'library') back();
  else go('library', { replace: true });

  const findRow = () =>
    $('items').querySelector(
      `button:is([data-action="edit-desktop"], [data-action="edit"])[data-id="${CSS.escape(id)}"]`,
    );
  if (!findRow() && $('query')?.value) {
    $('query').value = '';
    updateLibrary();
  }
  const row = findRow();
  if (!row) return;
  row.focus({ preventScroll: true });
  row.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}
function details() {
  const item = info(picked),
    p = item.list[0];
  return `<div class="between"><h2>${esc(p.name)}</h2>${flag(p.cc)}</div>
  <div class="panel">
  ${fact('Address', address(p))}
  ${fact('Protocol', p.protocol + (p.login ? ' · Login required' : ''))}
  ${fact('Exit IP', exitFor(p)?.ip || 'Not checked')}
  ${fact('Country', Routes.regions[p.cc])}
  ${fact('Last check', latency(p))}
  ${fact('Data plan', p.metered ? 'Pay per GB' : 'Unmetered')}
  </div>
  <div class="split">${btn('test-single', 'Test proxy', 'bolt')}${btn('use-picked', 'Use proxy', 'check', 'primary', p.id)}</div>
  <div class="panel">${p.login && Core.canSendLogin(p, firefox) ? row('login', 'lock', signedIn.includes(p.id) ? 'Forget session login' : 'Sign in for this session', 'Your password is never saved to disk by Smol') : ''}${row('rename', 'edit', 'Edit label & country', 'Keep your library easy to scan')}</div>
  ${btn('delete', 'Remove proxy', 'trash', 'link danger', p.id)}`;
}
// Both editors work on a copy. Nothing reaches the browser or Watchdog until Save.
let originalGroup;
function groupDraft(group) {
  originalGroup = group || { name: '', members: [], auto: true };
  return structuredClone(originalGroup);
}
function groupMenu() {
  const desktop = view === 'desktopEditor';
  if (!desktop && view !== 'editor') return '';
  if (!originalGroup.id || (desktop && sameGroup(originalGroup))) return '';
  return `<button type="button" class="icon" aria-label="More group actions" popovertarget="groupMenu">${ico('more')}</button>
    <div id="groupMenu" popover>${btn(desktop ? 'delete-desktop' : 'delete', 'Delete group', 'trash', 'danger', originalGroup.id)}</div>`;
}
function drawGroupBar() {
  const bar = $('groupBar');
  bar.hidden = true;
  bar.replaceChildren();
  if (view !== 'editor' && view !== 'desktopEditor') return;
  const desktop = view === 'desktopEditor';
  if (desktop && (!live?.ok || sameGroup(deskEdit))) return;
  render(
    bar,
    '<span role="status">Unsaved edits</span>' +
      btn('discard-group', 'Discard', '', 'small') +
      btn(desktop ? 'save-desktop' : 'save-group', 'Save', 'check', 'small primary'),
  );
  updateGroupBar();
}
function updateGroupBar() {
  const bar = $('groupBar');
  const save = bar.querySelector('.primary');
  if (!save) return;
  const desktop = view === 'desktopEditor';
  const draft = desktop ? deskEdit : edit;
  const name = $(desktop ? 'deskName' : 'groupName').value.trim();
  const original = originalGroup;
  bar.hidden =
    name === original.name &&
    draft.auto === original.auto &&
    draft.members.length === original.members.length &&
    draft.members.every((id, i) => id === original.members[i]);
  const reason =
    !desktop && !name
      ? 'Enter a group name'
      : draft.members.length < 2
        ? 'Pick at least 2'
        : desktop && !validMembers(Routes.desktopMembers(s, draft))
          ? 'Remove unavailable'
          : '';
  bar.querySelector('[role=status]').textContent = reason || 'Unsaved edits';
  save.disabled = bar.hidden || !!reason;
}
function discardGroup() {
  const query = $('query')?.value;
  if (view === 'desktopEditor') deskEdit = structuredClone(originalGroup);
  else edit = structuredClone(originalGroup);
  draw(true);
  if (query) {
    $('query').value = query;
    filterDesktop(query.trim());
  }
  $('screen').focus({ preventScroll: true });
}
function editor() {
  return `${field('Group name · Required', 'groupName', 'e.g. Streaming', edit.name, 'maxlength="32" required')}
   <div class="between orderLine"><div class="withHint"><h3>Backup order</h3>${hintButton('editor')}</div>${seg(
     'order',
     [
       ['auto', 'Fastest first'],
       ['manual', 'My order'],
     ],
     edit.auto ? 'auto' : 'manual',
   )}</div>
   ${note(edit.auto ? 'Last successful test times come first. Untested proxies follow, then failed ones.' : 'Smol tries these proxies from top to bottom.')}
   <div id="members">${groupMembers()}</div>`;
}
function groupMembers() {
  const ordered = edit.members.map((id) => s.servers.find((p) => p.id === id));
  if (edit.auto) ordered.sort((a, b) => Core.rank(a) - Core.rank(b));
  const rest = s.servers.filter((p) => !edit.members.includes(p.id) && !p.metered);
  return `${section('Members · ' + ordered.length)}<div class="panel">${
    ordered
      .map(
        (p, i) => `<div class="cell">
   ${flag(p.cc)}${proxyLine(p, latency(p))}
   ${!edit.auto && i ? ib('higher', 'Move ' + proxyName(p) + ' up', 'up', p.id) : ''}
   ${!edit.auto && i < ordered.length - 1 ? ib('lower', 'Move ' + proxyName(p) + ' down', 'down', p.id) : ''}
   ${ib('unpick', 'Remove ' + proxyName(p), 'minus', p.id)}</div>`,
      )
      .join('') || note('Choose two or more proxies below.')
  }</div>
   ${rest.length ? section('Add to group') + '<div class="panel">' + rest.map((p) => `<button class="cell" ${attr('include', p.id)}>${flag(p.cc)}${proxyLine(p, p.protocol)}${ico('plus')}</button>`).join('') + '</div>' : ''}
   ${s.servers.some((p) => p.metered) ? note('Metered proxies stay out of automatic groups.') : ''}`;
}
function editGroup(id) {
  if (!canGroupBrowser()) return toast('Add two unmetered proxies to create a group.');

  edit = groupDraft(id ? info(id).group : null);
  go('editor');
}
function updateBrowserMembers() {
  render($('members'), groupMembers());
  updateGroupBar();
}
function move(id, delta) {
  const i = edit.members.indexOf(id);
  if (i < 0 || i + delta < 0 || i + delta >= edit.members.length) return;
  edit.members.splice(i, 1);
  edit.members.splice(i + delta, 0, id);
  updateBrowserMembers();
}
Object.assign(actions, {
  edit: editGroup,
  'discard-group': discardGroup,
  'make-group': () => editGroup(''),
  groups: newGroup,
  fold: (key) => {
    if (folded.has(key)) folded.delete(key);
    else folded.add(key);
    updateLibrary();
    document
      .querySelector('[data-action="fold"][data-id="' + key + '"]')
      ?.focus({ preventScroll: true });
  },
  'all-servers': () => {
    showEveryServer = !showEveryServer;
    if (view === 'pick') render($('options'), choices($('query').value.trim()));
    else updateLibrary();
    if (!showEveryServer) $('screen').scrollTop = 0;
  },
  details: (id) => {
    picked = id;
    go('details');
  },
  'use-picked': (id) => {
    destination = null;
    return chooseProxy(id);
  },
  order: (id) => {
    edit.name = $('groupName').value;
    edit.auto = id === 'auto';
    draw(true);
  },
  unpick: (id) => {
    edit.members = edit.members.filter((v) => v !== id);
    updateBrowserMembers();
  },
  include: (id) => {
    edit.members.push(id);
    updateBrowserMembers();
  },
  higher: (id) => move(id, -1),
  lower: (id) => move(id, 1),
  'save-group': async () => {
    edit.name = $('groupName').value.trim();
    if (!edit.name || edit.members.length < 2)
      return toast('Name the group and pick at least two proxies.');
    const fresh = !edit.id;
    const group = { ...edit, id: edit.id || 'g' + crypto.randomUUID() };
    await send({ cmd: 'group', group });
    if (fresh) return showSavedGroup('groups', group.id);
    folded.delete('groups');
    back();
    toast('Group saved.');
  },
  delete: (id) =>
    modal(
      (view === 'editor' ? 'Delete ' : 'Remove ') + info(id).name + '?',
      note(
        view === 'editor'
          ? 'Your browser proxies will stay in Proxies.'
          : 'Remove this item from Proxies.',
      ),
      view === 'editor' ? 'Delete' : 'Remove',
      async () => {
        await send({ cmd: 'discard', id });
        exits.delete(id);
        go('library', { root: true });
      },
    ),
  rename: () => {
    const p = info(picked).first;
    modal(
      'Edit proxy',
      field('Label', 'label', 'Name', p.name, 'maxlength="64"') +
        `<label>Country<select id="region">${Object.entries(Routes.regions)
          .sort((a, b) => a[1].localeCompare(b[1]))
          .map(
            ([cc, title]) =>
              `<option value="${cc}" ${p.cc === cc ? 'selected' : ''}>${esc(title)}</option>`,
          )
          .join('')}</select></label>`,
      'Save',
      async () => {
        await send({ cmd: 'rename', id: p.id, name: $('label').value, cc: $('region').value });
        draw();
      },
    );
  },
  'check-list': () =>
    testItems(
      s.servers.filter((p) => !p.metered),
      false,
    ),
  'test-single': () => testItems([info(picked).first], false),
  login: () => {
    const p = info(picked).first;
    const apply = async (auth) => {
      if (auth && !(await allowLogin())) throw Error('login_permission');
      await send({ cmd: 'session', id: p.id, auth });
      draw();
    };
    if (signedIn.includes(p.id))
      return modal(
        'Forget session login?',
        note('Your browser may still remember a successful login until restart.'),
        'Forget',
        () => apply(null),
      );
    modal(
      'Sign in for this session',
      note(p.id) +
        (p.scheme === 'http' ? note('HTTP sends the proxy login unencrypted.', 'warning') : '') +
        field('Username', 'user', '') +
        field('Password', 'pass', '', '', 'type="password"') +
        note('Requires website access to answer proxy sign-in prompts.'),
      'Sign in',
      () => apply(ProxyImport.login($('user').value, $('pass').value)),
    );
  },
});
