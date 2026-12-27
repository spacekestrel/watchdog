// SPDX-License-Identifier: MPL-2.0
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const Core = require('../web/core.js');

// A WebDriver tab showing popup.html has no website hostname. Exercise the
// same renderer with a normal active site and each browser's temporary scope.
function popup(firefox) {
  const api = { runtime: { getBrowserInfo: firefox ? () => ({}) : undefined } };
  const ctx = vm.createContext({
    Core,
    browser: api,
    chrome: api,
    matchMedia: () => ({ matches: true }),
    window: { addEventListener() {} },
  });
  for (const script of ['routes', 'popup', 'artwork', 'selection']) {
    vm.runInContext(fs.readFileSync(require.resolve('../web/' + script + '.js'), 'utf8'), ctx);
  }
  vm.runInContext("active = {id: 5, host:'shop.example.org'}", ctx);
  return (config, temps = []) => {
    ctx.setData({
      config,
      temps,
      events: [],
      level: 'controlled_by_this_extension',
      live: { error: 'no_bridge' },
    });
    return ctx.home();
  };
}

for (const firefox of [false, true]) {
  test(
    (firefox ? 'Firefox' : 'Chrome') + ' distinguishes the global switch from the site route',
    () => {
      const home = popup(firefox);
      const p = Core.parseLine('https://one.example.org:5124', 'https', 'Paris');
      const config = {
        ...Core.initial(),
        mode: 'standalone',
        scope: 'listed',
        selected: p.id,
        enabled: true,
        proxies: [p],
        rules: [{ host: 'example.org', id: p.id }],
      };
      const saved = home(config);
      assert.match(saved, />This site uses Paris</);
      assert.match(saved, />Saved for example.org</);
      assert.match(saved, />Smol enabled</);
      const temp = home(config, [{ id: 'direct', tabId: 5, host: 'shop.example.org' }]);
      assert.match(temp, />This site connects directly</);
      assert.match(temp, firefox ? />This tab only</ : />Temporary site</);
      assert.match(temp, /aria-checked="true"/);
      const direct = home({ ...config, rules: [] });
      assert.match(direct, />This site connects directly</);
      assert.match(direct, />Browser default</);
      const paused = home({ ...config, enabled: false });
      assert.match(paused, />Smol paused</);
      assert.doesNotMatch(paused, /This site uses/);
      const missing = home({ ...config, mode: 'companion', scope: 'all', rules: [] });
      assert.match(missing, />Check the Watchdog app</);
      assert.doesNotMatch(missing, /This site connects directly/);
    },
  );
}
