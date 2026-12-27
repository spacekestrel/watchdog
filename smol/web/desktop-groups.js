// SPDX-License-Identifier: MPL-2.0
'use strict';
// Saved lists belong to this browser. The desktop owns the active snapshot,
// including when another browser started it or this one is closed.
let deskEdit;
const deskEligible = (p) => !p.blocked && !p.metered && !p.missing;
function allDesktopGroups() {
  const groups = s.desktopGroups.slice();
  if (s.activeGroup && !groups.some((g) => g.id === s.activeGroup.id))
    groups.unshift({ ...s.activeGroup, name: 'Group from another browser', external: true });
  return groups;
}

const sameGroup = (g) => !!g.id && s.activeGroup?.id === g.id;
function desktopGroupRow(g) {
  const active = sameGroup(g);
  const invalid = live?.ok && !active && !Routes.desktopMembers(s, g).every(deskEligible);
  const enabled =
    live?.ok && live.controls && (active || (live.groupSupport && s.pcAuto && !invalid));
  const subtitle = invalid
    ? 'Replace unavailable servers'
    : g.members.length + ' servers · ' + (g.auto ? 'Fastest first' : 'My order');
  const label = line(g.name, subtitle);
  const title = g.external
    ? `<div class="cell">${label}</div>`
    : `<button type="button" class="cell" ${attr('edit-desktop', g.id)} aria-label="Edit ${esc(g.name)}">${label}<span class="pencil">${ico('edit', 15)}</span></button>`;
  return `<div class="ruleBox deskGroupRow">${title}
    ${active ? tag(s.pcAuto ? 'Active' : 'Paused', s.pcAuto ? 'green' : '') : ''}
    <button class="groupSwitch" type="button" role="switch" aria-label="Use ${esc(g.name)} for all linked apps" aria-checked="${active}" ${attr(active ? 'stop-desktop' : 'use-desktop', g.id)} ${enabled ? '' : 'disabled'}><span class="lever"></span></button></div>`;
}
function desktopGroupHelp() {
  if (!live?.ok) return btn('pc', 'Reconnect Watchdog', 'desktop', 'link');
  if (!live.controls) return btn('unlock', 'Enable controls to use groups', 'lock', 'link');
  if (!live.groupSupport)
    return `<button type="button" class="link" ${attr('group-setup')} aria-expanded="false" aria-controls="groupGuide">Update Watchdog to use groups ${ico('down', 15)}</button>
    <div id="groupGuide" hidden>
      ${note('You can still save and edit groups. To turn one on, update Watchdog and restart its monitor. Then run this in the updated Smol bundle.')}
      <textarea id="cmd" aria-label="Smol setup command" readonly rows="2">python3 -IB native/install.py --allow-control</textarea>
      ${btn('copy-text', 'Copy command', 'copy', 'small', 'cmd')}
      ${note('This lets Smol switch servers for all linked apps. Reopen Smol after setup.')}
    </div>`;
  if (!s.pcAuto) return btn('pc', 'Turn on Auto-switch to use groups', 'gear', 'link');
  return '';
}
function startDesktop(g) {
  deskEdit = g ? structuredClone(g) : { name: '', members: [], auto: true };
  go('desktopEditor');
}
function desktopMatches(q) {
  const available = new Map();
  for (const p of s.pc) {
    if (
      deskEligible(p) &&
      [p.cc, Routes.regions[p.cc], p.protocol, p.id]
        .join(' ')
        .toLowerCase()
        .includes(q.toLowerCase())
    )
      available.set(p.id, p);
  }
  return [...available.values()];
}
function desktopSuggestion() {
  const cc = new Set(Routes.desktopMembers(s, deskEdit).map((p) => p.cc));
  const base = (cc.size === 1 && !cc.has('XX') ? Routes.regions[[...cc][0]] : '') || 'My backups';
  let name = base.slice(0, 28),
    i = 2;
  while (
    s.desktopGroups.some((g) => g.id !== deskEdit.id && g.name.toLowerCase() === name.toLowerCase())
  )
    name = base.slice(0, 28) + ' ' + i++;
  return name;
}

// The draft belongs to this editor. Only Save writes it, and only the
// separate switch on the Proxies row can activate the saved group.
function desktopEditor() {
  const active = sameGroup(deskEdit);
  const editable = live?.ok && !active;
  const order = deskEdit.auto ? 'Fastest first' : 'My order';
  const members = Routes.desktopMembers(s, deskEdit);
  const options = editable
    ? seg(
        'desk-mode',
        [
          ['fast', 'Fastest first'],
          ['manual', 'My order'],
        ],
        deskEdit.auto ? 'fast' : 'manual',
      )
    : tag(order);
  const form =
    field(
      'Group name',
      'deskName',
      deskEdit.members.length ? desktopSuggestion() : 'e.g. Streaming',
      deskEdit.name,
      editable ? 'maxlength="32"' : 'readonly',
    ) +
    `<div class="between orderLine"><div class="withHint"><h3>Backup order</h3>${hintButton('desktopEditor')}</div>${options}</div>
    <div class="between listCaption" id="deskCount" aria-live="polite">${desktopCount(members, editable)}</div>
    <div id="priorities" class="panel">${priorityRows(members, editable)}</div>`;
  if (!live?.ok) return form + btn('pc', 'Reconnect Watchdog to edit', 'desktop', 'wide');
  if (active)
    return (
      form +
      (live.controls
        ? btn('stop-desktop', 'Turn off group to edit', '', 'wide', deskEdit.id)
        : btn('unlock', 'Enable controls to edit', 'lock', 'wide'))
    );
  const available = desktopAvailable('');
  return (
    form +
    `<div id="availableTitle" class="between listCaption">${availableHeading(available)}</div>
    ${search('Search available servers')}
    <div id="deskChoices" class="panel">${desktopChoices(available, '')}</div>` +
    btn(
      'save-desktop',
      deskEdit.id ? 'Save changes' : 'Save group',
      'check',
      'primary wide',
      '',
      !validMembers(members),
    )
  );
}
function validMembers(members) {
  return members.length >= 2 && members.every(deskEligible);
}
function desktopCount(members, editable) {
  const n = members.length;
  const status = !editable
    ? ''
    : !members.every(deskEligible)
      ? 'Remove unavailable servers'
      : n < 2
        ? n
          ? 'Add 1 more'
          : 'Pick at least 2'
        : '';
  return `<h3>In this group · ${n}</h3>${status ? `<small>${status}</small>` : editable && n > 2 ? btn('desk-clear', 'Remove all', '', 'link') : ''}`;
}
function priorityRows(members, editable) {
  return members
    .map((p, i) => {
      const arrows =
        editable && !deskEdit.auto
          ? `<span class="reorder">${['up', 'down'].map((dir, k) => `<button type="button" class="icon" aria-label="Move ${esc(p.name)} ${dir}" ${attr('desk-' + dir, p.id)} ${(k ? i === members.length - 1 : i === 0) ? 'disabled' : ''}>${ico(dir)}</button>`).join('')}</span>`
          : '';
      const issue = !live?.ok
        ? 'Offline'
        : p.missing
          ? 'Missing'
          : p.blocked
            ? 'Blocked'
            : p.metered
              ? 'Metered'
              : '';
      const state = issue
        ? tag(issue, 'rose')
        : p.selected && sameGroup(deskEdit)
          ? tag('In use', 'green')
          : `<small class="orderDelay">${ms(p.delay)}</small>`;
      return `<div class="cell deskRow"><span class="memberIndex">${i + 1}</span>${desktopLabel(p)}${state}${arrows}${editable ? ib('desk-remove', 'Remove ' + p.name, 'minus', p.id) : ''}</div>`;
    })
    .join('');
}
function desktopAvailable(q) {
  const selected = new Set(deskEdit.members);
  return desktopMatches(q).filter((p) => !selected.has(p.id));
}
function availableHeading(list) {
  return (
    '<h3>Add servers</h3>' +
    (list.length > 1 ? btn('desk-bulk', 'Add all ' + list.length, 'plus', 'link') : '')
  );
}
function desktopChoices(list, q) {
  return (
    list
      .map(
        (p) =>
          `<button class="cell deskRow" type="button" ${attr('desk-add', p.id)} aria-label="Add ${esc(Routes.regions[p.cc] || '')} ${esc(p.name)}">${desktopLabel(p)}<small>${ms(p.delay)}</small>${ico('plus', 17)}</button>`,
      )
      .join('') ||
    note(
      q
        ? 'No more matches. Try another search.'
        : desktopMatches('').length < 2
          ? 'You need two unblocked, unmetered servers.'
          : 'All available servers are in this group.',
    )
  );
}
function filterDesktop(q) {
  const list = desktopAvailable(q);
  render($('availableTitle'), availableHeading(list));
  render($('deskChoices'), desktopChoices(list, q));
  $('deskChoices').scrollTop = 0;
}
function updateMembers() {
  const members = Routes.desktopMembers(s, deskEdit);
  render($('deskCount'), desktopCount(members, true));
  render($('priorities'), priorityRows(members, true));
  $('deskName').placeholder = members.length ? desktopSuggestion() : 'e.g. Streaming';
  document.querySelector('[data-action="save-desktop"]').disabled = !validMembers(members);
}
function changeMembers(add, remove) {
  const dropped = new Set(remove);
  const index = desktopAvailable($('query').value.trim()).findIndex((p) => p.id === add[0]);
  const pos = $('deskChoices').scrollTop;
  const prev = Routes.desktopMembers(s, deskEdit).findIndex((p) => p.id === remove[0]);
  deskEdit.members = deskEdit.members.filter((id) => !dropped.has(id)).concat(add);
  updateMembers();
  filterDesktop($('query').value.trim());
  $('deskChoices').scrollTop = pos;
  const choices = document.querySelectorAll(
    add.length ? '[data-action=desk-add]' : '[data-action=desk-remove]',
  );
  const next = choices[Math.min(add.length ? index : prev, choices.length - 1)];
  (next || $('query')).focus({ preventScroll: true });
  next?.scrollIntoView({ block: 'nearest' });
  if (add.length === 1) {
    const row = Array.from($('priorities').children).find(
      (el) => el.querySelector('[data-action=desk-remove]').dataset.id === add[0],
    );
    row?.scrollIntoView({ block: 'nearest' });
  }
}
function moveDesktop(id, delta) {
  const a = deskEdit.members,
    i = a.indexOf(id),
    j = i + delta;
  if (i < 0 || j < 0 || j >= a.length || deskEdit.auto) return;
  [a[i], a[j]] = [a[j], a[i]];
  updateMembers();
  const row = $('priorities').children[j];
  const preferred = row.querySelectorAll('.reorder button')[delta < 0 ? 0 : 1];
  (preferred.disabled ? row.querySelector('.reorder button:enabled') : preferred).focus({
    preventScroll: true,
  });
  row.scrollIntoView({ block: 'nearest' });
}
function setDesktopGroup(id, on) {
  const g = allDesktopGroups().find((g) => g.id === id),
    expected = s.activeGroup?.id || '';
  modal(
    on ? 'Use ' + g.name + '?' : 'Stop using ' + g.name + '?',
    note(
      on
        ? 'Every app following Watchdog will switch together. If a server fails, Watchdog will only try servers in this group, even after the browser closes.'
        : 'Keep the current server and let Watchdog use its usual backup list again.',
    ) +
      (on && expected ? note('This replaces the current Watchdog group.', 'warning') : '') +
      (on && (!s.enabled || route().id !== 'app')
        ? note('This browser keeps its own routing settings.')
        : ''),
    on ? 'Use group' : 'Stop using group',
    async () => {
      toast('Waiting for Watchdog…');
      await send({
        cmd: 'desktopGroup',
        op: on ? 'use' : 'stop',
        id: g.id,
        group: g,
        expected,
        confirmed: true,
      });
      exits.clear();
      if (view === 'library') redrawServers();
      else draw();
      toast(
        !live?.ok
          ? 'Refresh to check Watchdog.'
          : on
            ? 'Group active.'
            : 'Normal backups restored.',
      );
    },
  );
}

Object.assign(actions, {
  'new-desktop': () => startDesktop(),
  'edit-desktop': (id) => startDesktop(s.desktopGroups.find((g) => g.id === id)),
  'desk-add': (id) => changeMembers([id], []),
  'desk-remove': (id) => changeMembers([], [id]),
  'desk-bulk': () =>
    changeMembers(
      desktopAvailable($('query').value.trim()).map((p) => p.id),
      [],
    ),
  'desk-clear': () => changeMembers([], deskEdit.members),
  'desk-mode': (mode) => {
    deskEdit.auto = mode === 'fast';
    for (const b of document.querySelectorAll('[data-action=desk-mode]'))
      b.setAttribute('aria-pressed', String(b.dataset.id === mode));
    updateMembers();
    $('priorities').scrollTop = 0;
  },
  'desk-up': (id) => moveDesktop(id, -1),
  'desk-down': (id) => moveDesktop(id, 1),
  'save-desktop': async () => {
    const name = $('deskName').value.trim() || desktopSuggestion();
    if (
      s.desktopGroups.some(
        (g) => g.id !== deskEdit.id && g.name.toLowerCase() === name.toLowerCase(),
      )
    )
      return toast('Choose a different group name.');
    const id = deskEdit.id || 'd' + crypto.randomUUID().replaceAll('-', '');
    await send({ cmd: 'desktopGroup', op: 'save', id, group: { ...deskEdit, name } });
    showSavedGroup('desktopGroups', id);
  },
  'delete-desktop': () =>
    modal(
      'Delete ' + deskEdit.name + '?',
      note('Your Watchdog servers will stay in the app.'),
      'Delete',
      async () => {
        await send({ cmd: 'desktopGroup', op: 'delete', id: deskEdit.id, confirmed: true });
        back();
      },
    ),
  'use-desktop': (id) => setDesktopGroup(id, true),
  'stop-desktop': (id) => setDesktopGroup(id, false),
  'group-setup': (_, button) => {
    const guide = $('groupGuide');
    guide.hidden = !guide.hidden;
    button.setAttribute('aria-expanded', String(!guide.hidden));
    if (!guide.hidden) guide.scrollIntoView({ block: 'nearest' });
  },
});
