// SPDX-License-Identifier: MPL-2.0
'use strict';
const importErrors = {
  ...messages,
  empty: 'Paste one or more addresses or choose a TXT or CSV file.',
  manual: 'Enter the host and port from your provider.',
  size: 'Choose a smaller list. The limit is 1 MB.',
  file: 'Choose one TXT or CSV file saved as UTF-8.',
  format: 'Use host:port or switch to Manual.',
  bad_host: 'Check the host or IP address from your provider.',
  csv: 'Check the CSV columns and quotes. Try a header like host,port,username,password,type.',
  bad_encoding: 'Check the URL encoding or enter the original password under Manual.',
  ambiguous: 'This could be two different addresses. Enter the host and login under Manual.',
  bad_login:
    'Check the username and password. Use up to 512 characters each and no colon in the username.',
  incomplete: 'Include both username and password or leave both blank.',
  conflicting_login: 'Give the login once. Remove it from the address or the separate columns.',
  conflicting_type: 'The address and type column disagree. Check your provider’s proxy type.',
  gateway: 'Use just one login per host and port. Remove the other entry first.',
  proxy_limit: 'You can keep up to 100 proxies in this browser.',
  vless: 'For VLESS, import the link in the Watchdog app. Then choose Follow Watchdog in Smol.',
  socks_login:
    'For SOCKS5 with a login, add the proxy in the Watchdog app. Then choose Follow Watchdog in Smol.',
};
async function allowLogin(session = true) {
  try {
    const permissions = session ? { origins: ['<all_urls>'] } : {};
    if (firefox) permissions.data_collection = ['authenticationInfo'];
    return await api.permissions.request(permissions);
  } catch {
    return false;
  }
}
// The unparsed draft lives only in this popup. Never put it in markup or storage.
let formFields = {},
  fileSequence = 0,
  recentImports = [];
function clearDraft() {
  fileSequence++;
  mode = 'paste';
  selectedType = 'http';
  formFields = {};
  draft = [];
  fileText = '';
  csv = draftMetered = passedOnly = autoLogin = false;
  stopTests = true;
}
function restoreImport() {
  $('type').value = selectedType;
  for (const [id, value] of Object.entries(formFields)) if ($(id)) $(id).value = value;
  if ($('raw')) $('masked').hidden = !$('raw').value;
  if ($('filename') && fileText) $('filename').textContent = 'File loaded · Choose another';
}
window.addEventListener('pagehide', () => {
  clearDraft();
  if (view === 'review' || view === 'add') $('screen').replaceChildren();
});
window.addEventListener('pageshow', (e) => {
  if (e.persisted && ['review', 'add'].includes(view)) go('add', { root: true });
});
function add() {
  return `<div class="between"><h2>Add proxies</h2>${location.hash === '#import' || destination ? '' : btn('full', 'Open in tab', 'tab', 'link')}</div>
  ${seg(
    'method',
    [
      ['paste', 'Paste'],
      ['file', 'File'],
      ['manual', 'Manual'],
    ],
    mode,
  )}
  ${
    mode === 'paste'
      ? `<label>Paste your proxy details or drop a file
    <div class="mask"><textarea rows="3" spellcheck="false" id="raw" autocomplete="off" placeholder="Paste what your provider gave you. Smol recognizes common formats automatically."></textarea>
    <div id="masked" hidden>List hidden · Paste again to replace</div></div></label>`
      : mode === 'manual'
        ? `<div class="cols">${field('Host', 'host', 'proxy.example')}${field('Port', 'port', '8080', '', 'inputmode="numeric"')}</div>
    <div class="cols">${field('Username', 'user', 'Optional')}${field('Password', 'pass', 'Optional', '', 'type="password"')}</div>`
        : `<button class="drop" ${attr('file')}>${ico('upload', 22)}<span id="filename">Choose a TXT or CSV file</span></button><input id="upload" type="file" accept=".txt,.csv" hidden>`
  }
  ${mode !== 'file' ? field('Name for a single proxy', 'alias', 'Optional', '', 'maxlength="64"') : ''}
  ${note('Up to 100 proxies. Review before saving. Nothing connects until you test or use a proxy.')}
  <div class="typeField"><div class="withHint"><label for="type">${mode === 'manual' ? 'Proxy type' : 'Default proxy type'}</label>${hintButton('type')}</div><select id="type"><option value="http">HTTP</option><option value="https">HTTPS</option><option value="socks5">SOCKS5</option></select></div>
  <div class="panel"><div class="withHint explained"><label class="cell"><input id="meter" type="checkbox" ${draftMetered ? 'checked' : ''}>${line('I pay for data usage', 'Skip groups and bulk tests to limit charges.')}</label>${hintButton('meter')}</div></div>
  <div id="addError" class="warning" hidden role="alert"></div>
  ${btn('review', 'Review proxies', 'arrow', 'wide primary')}`;
}
function review() {
  const done = draft.every((p) => p.result);
  const good = draft.filter((p) => p.result === 'Passed').length;
  return `${headingHelp('Review ' + countP(draft.length), 'review')}
  ${loginOptions()}
  ${testing ? btn('stop', 'Stop after current test', 'pause', 'wide') : ''}
  <div class="panel">${draft
    .map(
      (
        p,
        i,
      ) => `<div class="cell ${passedOnly && p.result !== 'Passed' ? 'excluded' : ''}">${proxyLine(p, p.scheme.toUpperCase() + (p.auth ? ' · Login' : ''))}
   ${p.result ? tag(p.result, p.result === 'Passed' ? 'green' : 'rose') : btn('trial', 'Test', '', 'small', i)}</div>`,
    )
    .join('')}</div>
  ${done ? note(good + ' of ' + draft.length + ' passed.') : ''}
  ${good && good < draft.length ? toggle('filter', passedOnly, 'Only save working proxies', 'Skip failed and untested proxies.') : ''}
  <div class="sticky split">${draftMetered || done ? '' : btn('trials', 'Test all', 'bolt')}
   ${btn('save-list', 'Save ' + countP(passedOnly ? good : draft.length), '', 'primary')}</div>`;
}
async function loadFile(f) {
  if (!f || f.size > ProxyImport.maxBytes || !/\.(txt|csv)$/i.test(f.name))
    return toast('Use a TXT or CSV file under 1 MB.');
  const sequence = ++fileSequence;
  let text;
  try {
    text = new TextDecoder('utf-8', { fatal: true }).decode(await f.arrayBuffer());
  } catch {
    return toast(importErrors.file);
  }
  if (view !== 'add' || sequence !== fileSequence) return;
  formFields = {};
  selectedType = $('type').value;
  draftMetered = $('meter').checked;
  mode = 'file';
  csv = /\.csv$/i.test(f.name);
  fileText = text;
  draw();
}
let selectedType = 'http',
  testing = false,
  stopTests = false,
  autoLogin = false;
function loginOptions() {
  const withLogin = draft.filter((p) => p.auth);
  return (
    (withLogin.some((p) => p.scheme === 'http')
      ? note(
          firefox
            ? 'Firefox prompts for HTTP logins. Tests omit them.'
            : 'HTTP sends logins unencrypted.',
          'warning',
        )
      : '') +
    (withLogin.some((p) => Core.canSendLogin(p, firefox))
      ? `<div class="panel">${toggle('auto-login', autoLogin, 'Sign in until ' + browserName + ' closes', 'Allow site access for automatic sign-in. Leave off to discard logins when saving.')}</div>`
      : '') +
    note(
      draftMetered
        ? 'These proxies won’t join groups or bulk tests.'
        : 'Optional tests contact Google through each proxy.',
    )
  );
}
function parseList() {
  selectedType = $('type').value;
  draftMetered = $('meter').checked;
  const manual =
    mode === 'manual'
      ? {
          host: $('host').value.trim(),
          port: $('port').value.trim(),
          username: $('user').value,
          password: $('pass').value,
        }
      : null;
  try {
    const list = ProxyImport.parse({
      manual,
      name: $('alias')?.value.trim() || '',
      text: manual ? '' : mode === 'paste' ? $('raw').value : fileText,
      csv: mode === 'file' && csv,
      type: selectedType,
    });
    ProxyImport.append(config, list);
    draft = list.map((p) => ({ ...p, metered: draftMetered }));
    autoLogin = false;
    passedOnly = false;
    fileSequence++;
    formFields = Object.fromEntries(
      ['raw', 'alias', 'host', 'port', 'user', 'pass']
        .filter((id) => $(id))
        .map((id) => [id, $(id).value]),
    );
    go('review');
  } catch (e) {
    $('addError').hidden = false;
    $('addError').textContent =
      (e.line ? 'Line ' + e.line + ' · ' : '') + (importErrors[e.message] || importErrors.format);
  }
}
async function saveList() {
  if (testing) return toast('Wait for the current test or choose Stop.');
  const list = draft.filter((p) => !passedOnly || p.result === 'Passed');
  const login = autoLogin && list.some((p) => p.auth && Core.canSendLogin(p, firefox));
  if (login && !(await allowLogin())) throw Error('login_permission');
  const items = list.map((p) => ({
    ...p,
    auth: login && Core.canSendLogin(p, firefox) ? p.auth : !!p.auth,
  }));
  const fresh = !s.servers.length;
  const resumePicker = !!destination && stack.at(-2)?.view === 'pick';
  await send({ cmd: 'import', library: true, items, autoLogin: login, keepDefault: resumePicker });
  folded.delete('servers');
  if (resumePicker) {
    recentImports = list.map((p) => p.id);
    stack.pop(); // Skip the submitted form and preserve the original picker target.
    Object.assign(stack.at(-1), { search: '', pos: 0, action: 'choose', id: recentImports[0] });
    return back();
  }
  go(fresh ? 'home' : 'library', { root: true });
  toast(countP(list.length) + ' saved.' + (s.enabled ? '' : ' Turn on Smol when ready.'));
}
async function probe(message) {
  try {
    return await request({ cmd: 'check', library: true, confirmed: true, ...message });
  } catch (e) {
    if (e.message === 'no_bridge') throw Error('no_checks');
    throw e;
  }
}
function testItems(items, reviewing) {
  if (testing || !items.length) return;
  const login = items.some(
    (p) => Core.canSendLogin(p, firefox) && (reviewing ? p.auth : signedIn.includes(p.id)),
  );
  const run = async () => {
    if (login && firefox && reviewing && !(await allowLogin(false)))
      throw Error('login_permission');
    if (testing) return;
    const startView = view;
    testing = true;
    stopTests = false;
    let passed = 0,
      n = 0;
    try {
      if (reviewing) draw(true);
      for (const p of items) {
        if (view !== startView || stopTests) break;
        toast('Testing ' + (n + 1) + ' of ' + items.length + '…');
        const result = await probe(
          reviewing
            ? { item: { ...p, auth: Core.canSendLogin(p, firefox) ? p.auth : null } }
            : { id: p.id },
        );
        n++;
        const ok = result.result === 'passed';
        if (ok) passed++;
        p.result =
          {
            passed: 'Passed',
            timeout: 'Timeout',
            login: 'Login needed',
            certificate: 'TLS error',
            unavailable: 'Unavailable',
          }[result.result] || 'Failed';
        if (ok) p.ms = result.ms;
        if (reviewing && view === startView) draw(true);
      }
    } finally {
      testing = false;
      if (view === startView) {
        if (!reviewing) await send({ cmd: 'read' });
        draw(true);
      }
    }
    if (view === startView)
      toast(passed + ' of ' + n + ' passed.' + (n === 1 ? ' ' + items[0].result : ''));
  };
  // The inline hint covers a single test without credentials. Ask again
  // only for bulk traffic, a possible charge, or sending credentials.
  if (items.length === 1 && !login && !items[0].metered && !(reviewing && draftMetered))
    return run();
  modal(
    'Test ' + countP(items.length) + '?',
    note(
      'Smol contacts Google through each proxy. Tests use data.' +
        (login ? ' Supplied logins go to those proxies. HTTP sends them unencrypted.' : '') +
        (reviewing ? '' : ' This can change which proxy a group tries first.'),
    ),
    'Test',
    run,
  );
}
Object.assign(actions, {
  add: () => {
    clearDraft();
    go('add');
  },
  full: () => api.tabs.create({ url: api.runtime.getURL('popup.html#import') }),
  method: (id) => {
    if (id === mode) return;
    draftMetered = $('meter').checked;
    selectedType = $('type').value;
    mode = id;
    fileSequence++;
    fileText = '';
    formFields = {};
    draw();
  },
  file: () => $('upload').click(),
  review: parseList,
  'auto-login': () => {
    autoLogin = !autoLogin;
    draw(true);
  },
  filter: () => {
    passedOnly = !passedOnly;
    draw(true);
  },
  trials: () =>
    testItems(
      draft.filter((p) => !p.metered),
      true,
    ),
  trial: (id) => testItems([draft[Number(id)]], true),
  stop: () => {
    stopTests = true;
  },
  'save-list': saveList,
});
document.addEventListener('input', (e) => {
  if (e.target.id === 'raw') $('masked').hidden = !e.target.value;
});
document.addEventListener('paste', (e) => {
  if (e.target.id === 'raw' && e.target.value) e.target.select();
});
document.addEventListener('change', (e) => {
  if (e.target.id === 'upload') loadFile(e.target.files[0]).catch(problem);
});
for (const event of ['dragover', 'drop'])
  document.addEventListener(event, (e) => {
    if (!e.dataTransfer.types.includes('Files')) return;
    e.preventDefault();
    if (event === 'drop' && view === 'add') loadFile(e.dataTransfer.files[0]).catch(problem);
  });
