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
  vless: 'For VLESS, import the link in the Watchdog app. Then choose Companion in Smol.',
  socks_login:
    'For SOCKS5 with a login, add the proxy in the Watchdog app. Then choose Companion in Smol.',
};
const methods = ['paste', 'file', 'manual'];
let method = 'paste',
  fileText = '',
  csvFile = false,
  generation = 0,
  draft = [],
  testing = false,
  stopTests = false;
function errorAt(error) {
  $('addError').textContent =
    (error.line ? 'Line ' + error.line + ' · ' : '') +
    (importErrors[error.message] || importErrors.format) +
    ' Nothing saved.';
  $('addError').hidden = false;
  if (['socks_login', 'vless'].includes(error.message)) {
    const help = label('button', 'How to use Companion', 'flat link');
    help.type = 'button';
    help.onclick = () => {
      $('guideTitle').textContent = 'Use the Watchdog app';
      $('tips').replaceChildren(
        label('strong', '1. Connect in Watchdog'),
        label(
          'p',
          'Add your provider’s proxy or VLESS link in the Watchdog app and connect to it. Smol won’t transfer the details from this form.',
        ),
        label('strong', '2. Link this browser'),
        label(
          'p',
          'Go back to Smol’s main screen. Turn off Browser proxy, then click Standalone → Use the Watchdog app. Follow the setup steps if prompted.',
        ),
        label('strong', '3. Turn on Browser proxy'),
        label('p', 'Review your site rules. New requests for matching sites will follow Watchdog.'),
      );
      $('guide').showModal();
      $('gotIt').focus();
    };
    $('addError').append(document.createElement('br'), help);
  }
}
function updateSource() {
  const raw = $('addresses').value;
  $('masked').hidden = $('clearPaste').hidden = !raw;
  $('masked').textContent = raw ? '✓ Text received · Hidden for privacy' : '';
  $('addError').hidden = true;
  const source = method === 'file' ? fileText : raw;
  $('nameField').hidden = method !== 'manual' && /[\r\n]/.test(source.trim());
  $('typeHint').textContent =
    method === 'manual'
      ? 'Choose the type listed by your provider.'
      : 'Smol uses this type only if the list leaves it out.';
}
function setMethod(value) {
  generation++;
  $('previewProxies').disabled = false;
  method = value;
  for (const key of methods) {
    $(key + 'Mode').setAttribute('aria-pressed', String(value === key));
    $(key + 'Pane').hidden = value !== key;
  }
  $('addresses').value = fileText = '';
  $('pasteFormats').open = false;
  $('file').value = '';
  $('fileCaption').textContent = 'Choose a file or drop it here';
  for (const id of ['proxyHost', 'proxyPort', 'proxyUser', 'proxyPass']) $(id).value = '';
  updateSource();
}
function editImport() {
  draft = [];
  $('previewRows').replaceChildren();
  $('review').hidden = true;
  $('addForm').hidden = false;
  $('openImport').hidden = location.hash === '#import';
  $('importTitle').textContent = config.proxies.length ? 'Add proxies' : 'Add your first proxy';
  $('testGuide').hidden = true;
  $('autoLogin').checked = false;
  window.scrollTo(0, 0);
}
function resetImport() {
  $('addForm').reset();
  setMethod('paste');
  editImport();
}
$('openImport').onclick = () =>
  api.tabs.create({ url: api.runtime.getURL('popup.html') + '#import' });
for (const key of methods)
  $(key + 'Mode').onclick = () => {
    if (method !== key) setMethod(key);
  };
$('clearPaste').onclick = () => {
  $('addresses').value = '';
  updateSource();
  $('addresses').focus();
};
$('addForm').oninput = updateSource;
$('addresses').onpaste = () => $('addresses').select();
$('pickFile').onclick = () => $('file').click();
$('file').onchange = (e) => loadFile(e.target.files);
async function loadFile(files) {
  const list = Array.from(files);
  setMethod('file');
  const id = generation;
  if (list.length !== 1 || !/\.(txt|csv)$/i.test(list[0].name)) return errorAt(Error('file'));
  const f = list[0];
  if (f.size > ProxyImport.maxBytes) return errorAt(Error('size'));
  $('previewProxies').disabled = true;
  try {
    const data = await f.arrayBuffer();
    if (id !== generation) return;
    const value = new TextDecoder('utf-8', { fatal: true }).decode(data);
    if (value.includes('\0')) throw Error('file');
    fileText = value;
    csvFile = /\.csv$/i.test(f.name);
    $('fileCaption').textContent = '✓ ' + (csvFile ? 'CSV' : 'TXT') + ' loaded · Choose another';
    updateSource();
  } catch {
    if (id === generation) errorAt(Error('file'));
  } finally {
    if (id === generation) $('previewProxies').disabled = false;
  }
}
for (const name of ['dragover', 'drop'])
  document.addEventListener(name, (e) => {
    if (!e.dataTransfer.types.includes('Files')) return;
    e.preventDefault();
    if (current !== 'import' || $('addForm').hidden || document.querySelector('dialog[open]'))
      return;
    if (name === 'drop') loadFile(e.dataTransfer.files);
  });
function getItems() {
  const manual =
    method === 'manual'
      ? {
          host: $('proxyHost').value.trim(),
          port: $('proxyPort').value.trim(),
          username: $('proxyUser').value,
          password: $('proxyPass').value,
        }
      : null;
  const items = ProxyImport.parse({
    manual,
    text: method === 'file' ? fileText : $('addresses').value,
    csv: method === 'file' && csvFile,
    type: $('type').value,
    name: $('nameField').hidden ? '' : $('nickname').value.trim(),
  }).map((item) => ({ ...item, metered: $('residential').checked }));
  ProxyImport.append(config, items);
  return items;
}
const countLabel = (n) => n + ' ' + (n === 1 ? 'proxy' : 'proxies');
$('addForm').onsubmit = (e) => {
  e.preventDefault();
  updateSource();
  try {
    draft = getItems();
  } catch (err) {
    return errorAt(err);
  }
  const metered = draft[0].metered;
  const withLogin = draft.filter((p) => p.auth);
  $('review').hidden = false;
  $('addForm').hidden = $('openImport').hidden = true;
  $('importTitle').textContent = 'Review proxies';
  $('found').textContent =
    '✓ ' +
    countLabel(draft.length) +
    ' detected' +
    (withLogin.length ? ' · ' + withLogin.length + ' with login' : '');
  $('previewRows').replaceChildren(
    ...draft.map((p, i) => {
      const row = label('div', '', 'row entry');
      const desc = label('span', '');
      desc.append(
        label('strong', p.host + ':' + p.port),
        label('small', p.scheme.toUpperCase() + (p.auth ? ' · Login hidden' : '')),
      );
      const result = label('small', '', 'outcome');
      result.id = 'result' + i;
      desc.append(result);
      const button = label('button', 'Test', 'testOne');
      button.setAttribute('aria-label', 'Test ' + p.id);
      button.onclick = () => testItems([i]);
      row.append(desc, button);
      return row;
    }),
  );
  $('reviewHint').textContent = [
    metered ? 'Pay per GB · Test one at a time. Never used as an automatic backup.' : '',
    withLogin.some((p) => p.scheme === 'http')
      ? 'HTTP sends your proxy login without encryption.'
      : '',
    config.enabled && config.fallback && !metered
      ? 'Backups are on. Saved proxies can handle traffic immediately.'
      : '',
  ]
    .filter(Boolean)
    .join(' ');
  $('reviewHint').hidden = !$('reviewHint').textContent;
  $('loginChoice').hidden = !withLogin.length;
  $('testAll').hidden = metered || draft.length === 1;
  $('saveProxies').textContent = 'Save ' + countLabel(draft.length);
  $('reviewStatus').textContent = 'Testing is optional. No requests sent.';
  window.scrollTo(0, 0);
  $('importTitle').focus({ preventScroll: true });
};
$('editImport').onclick = editImport;
const needAccess =
  'Allow access to use session logins, or leave this option off and use browser prompts.';
async function allowLogin() {
  try {
    return await api.permissions.request({ origins: ['<all_urls>'] });
  } catch {
    return false;
  }
}
$('saveProxies').onclick = async () => {
  const pending = draft;
  const autoLogin = $('autoLogin').checked;
  if (autoLogin && !(await allowLogin())) {
    $('reviewStatus').textContent = needAccess;
    return;
  }
  if (!draft.length || draft !== pending || current !== 'import' || testing) return;
  const items = draft.map((p) => ({ ...p, auth: autoLogin ? p.auth : !!p.auth }));
  const single = config.proxies.length === 0 && items.length === 1;
  await send(
    { cmd: 'import', items, autoLogin },
    single ? 'home' : 'pool',
    single ? 'Saved. Turn on Browser proxy to start.' : 'Saved in this browser.',
  );
};
let loginId;
function openLogin(p, using) {
  if (using)
    return ask(
      'Forget session login?',
      'Smol will stop answering login prompts for this proxy. Your browser may still remember a successful login until restart.',
      'Forget',
      () => send({ cmd: 'session', id: p.id, auth: null }),
    );
  loginId = p.id;
  $('sessionHost').textContent =
    p.id + (p.scheme === 'http' ? ' · HTTP sends your proxy login without encryption.' : '');
  $('sessionError').hidden = true;
  $('sessionDialog').showModal();
}
$('sessionDialog').onclose = () => $('sessionForm').reset();
$('sessionCancel').onclick = () => $('sessionDialog').close();
$('sessionForm').onsubmit = async (e) => {
  e.preventDefault();
  try {
    const auth = ProxyImport.login($('sessionUser').value, $('sessionPass').value);
    if (!(await allowLogin())) throw Error('access');
    if (!$('sessionDialog').open) return;
    $('sessionDialog').close();
    await send({ cmd: 'session', id: loginId, auth }, null, 'Session login enabled.');
  } catch (err) {
    $('sessionError').textContent = importErrors[err.message] || needAccess;
    $('sessionError').hidden = false;
  }
};
const results = {
  passed: 'Passed',
  failed: 'Couldn’t connect',
  login: 'Check login or IP access',
  certificate: 'TLS connection failed',
  timeout: 'Timed out',
  unavailable: 'Check helper unavailable',
};
function testItems(indexes) {
  if (testing || !indexes.length) return;
  if (indexes.length > 1 && draft.some((p) => p.metered)) return;
  const login = indexes.some((i) => draft[i].auth);
  ask(
    'Test ' + countLabel(indexes.length) + '?',
    'The optional Linux helper contacts www.gstatic.com once through each selected proxy. This uses data and may cost money.' +
      (login ? ' Supplied logins go to those proxies. HTTP sends them unencrypted.' : '') +
      ' Open tabs keep their current connection.',
    'Test now',
    () => runTests(indexes),
  );
}
$('testAll').onclick = () => {
  if (!testing) return testItems(draft.map((_, i) => i));
  stopTests = true;
  $('testAll').disabled = true;
  $('reviewStatus').textContent = 'Stopping after this check…';
};
async function runTests(indexes) {
  const all = $('testAll');
  testing = true;
  stopTests = false;
  $('testGuide').hidden = true;
  const locked = [
    $('back'),
    $('saveProxies'),
    $('editImport'),
    ...document.querySelectorAll('.testOne'),
  ];
  for (const el of locked) el.disabled = true;
  all.textContent = 'Stop';
  let checked = 0,
    passed = 0;
  try {
    for (const i of indexes) {
      if (stopTests) break;
      $('reviewStatus').textContent = 'Testing ' + (checked + 1) + ' of ' + indexes.length + '…';
      const response = await request({ cmd: 'check', item: draft[i], confirmed: true });
      if (response.error === 'no_bridge') {
        $('testGuide').hidden = false;
        $('reviewStatus').textContent = 'Helper unavailable. You can still save.';
        return;
      }
      if (!results[response.result]) throw Error('check');
      $('result' + i).textContent = results[response.result];
      $('result' + i).dataset.ok = String(response.result === 'passed');
      if (response.result === 'passed') passed++;
      checked++;
    }
    $('reviewStatus').textContent =
      (stopTests ? 'Stopped. ' : '') +
      passed +
      ' of ' +
      checked +
      ' passed. Save keeps the whole list.';
  } catch {
    $('reviewStatus').textContent = 'Test failed. Check the helper or save without testing.';
  } finally {
    testing = false;
    for (const el of locked) el.disabled = false;
    all.textContent = 'Test all';
    all.disabled = false;
  }
}
boot();
