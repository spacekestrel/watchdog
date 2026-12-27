// SPDX-License-Identifier: MPL-2.0
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const Core = require('../web/core.js');

// A WebDriver tab showing popup.html has no website hostname. Exercise the
// same renderer with a normal active site and each browser's temporary scope.
function popup(firefox, inspect = () => {}) {
  const api = { runtime: { getBrowserInfo: firefox ? () => ({}) : undefined } };
  const ctx = vm.createContext({
    Core,
    headingHelp: (title) => title,
    recentImports: [],
    performance,
    browser: api,
    chrome: api,
    matchMedia: () => ({ matches: true }),
    window: { addEventListener() {} },
  });
  for (const script of ['routes', 'popup', 'artwork', 'selection', 'preferences']) {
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
    inspect(ctx);
    return ctx.home();
  };
}

for (const firefox of [false, true]) {
  test(
    (firefox ? 'Firefox' : 'Chrome') + ' keeps the browser default separate from this site and Hop',
    async () => {
      let ctx;
      const home = popup(firefox, (context) => {
        ctx = context;
      });
      const proxy = Core.parseLine('https://one.example.org:5124', 'https', 'Paris');
      home({
        ...Core.initial(),
        mode: 'standalone',
        selected: proxy.id,
        enabled: true,
        proxies: [proxy],
        rules: [{ host: 'example.org', id: 'direct' }],
      });
      assert.match(ctx.settings(), /data-action="connections"/);
      assert.doesNotMatch(
        ctx.settings(),
        /set-default|saved-default|Connect directly|Follow Watchdog Desktop/,
      );
      assert.match(ctx.connections(), /example.org still connects directly because of a rule/);
      assert.match(ctx.connections(), /data-action="saved-default"[^>]*aria-current="true"/);
      assert.doesNotMatch(ctx.pick(), /Add proxy|Connect directly|Follow Watchdog Desktop/);
      assert.equal(ctx.rules().includes('Just this tab'), firefox);
      const forSite = vm.runInContext(
        "destination = {type:'site', host:'example.org'}; pick()",
        ctx,
      );
      assert.match(forSite, /Connect directly/);
      assert.match(forSite, /Add proxy/);
      assert.equal(
        ctx.browserConnections('direct', '', true).includes('Follow Watchdog Desktop'),
        false,
      );
      let request;
      ctx.send = async (m) => {
        request = m;
      };
      ctx.draw = () => {};
      ctx.toast = () => {};
      await vm.runInContext(
        "view = 'connections'; destination = null; actions['set-default']('direct')",
        ctx,
      );
      assert.equal(request.cmd, 'route');
      assert.equal(request.scope, 'all');
      assert.equal(request.id, 'direct');
      assert.equal(request.enable, false);
    },
  );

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
      assert.match(saved, />Rule for example.org</);
      assert.match(saved, />Smol is on</);
      const temp = home(config, [{ id: 'direct', tabId: 5, host: 'shop.example.org' }]);
      assert.match(temp, />This site skips the proxy</);
      assert.match(temp, firefox ? />This tab only</ : />Temporary site</);
      assert.match(temp, /aria-checked="true"/);
      const direct = home({ ...config, rules: [] });
      assert.match(direct, />This site skips the proxy</);
      assert.match(direct, />Default connection</);
      const paused = home({ ...config, enabled: false });
      assert.match(paused, />Smol is paused</);
      assert.doesNotMatch(paused, /This site uses/);
      const missing = home({ ...config, mode: 'companion', scope: 'all', rules: [] });
      assert.match(missing, />Check Watchdog Desktop</);
      assert.doesNotMatch(missing, /This site skips the proxy/);
    },
  );

  test(
    (firefox ? 'Firefox' : 'Chrome') +
      ' explains the real scope and clears the displayed parent rule',
    async () => {
      let ctx;
      const home = popup(firefox, (context) => {
        ctx = context;
      });
      const proxy = Core.parseLine('https://one.example.org:5124', 'https', 'Paris');
      home({
        ...Core.initial(),
        mode: 'standalone',
        selected: proxy.id,
        enabled: true,
        proxies: [proxy],
        rules: [{ host: 'example.org', id: 'direct' }],
      });
      ctx.id = proxy.id;
      const options = vm.runInContext('selection = id; applyTo()', ctx);
      assert.match(options, firefox ? /Just this tab/ : /shop.example.org in every tab/);
      assert.match(options, /Make it my default/);
      const direct = vm.runInContext("selection = 'direct'; applyTo()", ctx);
      assert.match(direct, /Sites may see your usual IP/);
      assert.equal(direct.includes('data-id="tab"'), firefox);
      // Test the request before the UI redraw. No confirmation should be required.
      let request;
      ctx.send = async (m) => {
        request = m;
      };
      ctx.go = () => {};
      ctx.toast = () => {};
      await ctx.inheritChoice();
      assert.equal(request.cmd, 'route');
      assert.equal(request.scope, 'site');
      assert.equal(request.host, 'example.org');
      assert.equal(request.id, null);
    },
  );
}
