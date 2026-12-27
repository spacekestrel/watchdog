# SPDX-License-Identifier: MPL-2.0
"""Isolated WebDriver checks. Never attach to a running browser or use its profile."""

import base64
import contextlib
import http.client
import http.server
import json
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "native"))
import install

OUT = Path(os.environ["WD_BUILDS"]).resolve()
TEST = Path(os.environ["WD_TEST"]).resolve()
BROWSERS = {
    "chrome": (
        os.environ.get("CHROMEDRIVER", TEST / "chromedriver-linux64/chromedriver"),
        os.environ.get("CHROME", TEST / "chrome-linux64/chrome"),
    ),
    "firefox": (
        os.environ.get("GECKODRIVER", "/snap/firefox/current/usr/lib/firefox/geckodriver"),
        os.environ.get("FIREFOX", "/snap/firefox/current/usr/lib/firefox/firefox"),
    ),
}


def available():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def fixture_tls(work, server):
    """A test-only CA so both browsers can verify our HTTPS proxy and destination."""

    def run(*cmd):
        subprocess.run(["openssl", *cmd], cwd=work, capture_output=True, check=True)

    run(
        "req",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-days",
        "1",
        "-subj",
        "/CN=Smol test root",
        "-addext",
        "basicConstraints=critical,CA:TRUE",
        "-keyout",
        "ca.key",
        "-out",
        "ca.pem",
    )
    run(
        "req",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-subj",
        "/CN=test.wd.invalid",
        "-keyout",
        "test.key",
        "-out",
        "test.csr",
    )
    (work / "test.ext").write_text(
        "subjectAltName=DNS:test.wd.invalid,IP:127.0.0.1\nbasicConstraints=CA:FALSE\nextendedKeyUsage=serverAuth\n"
    )
    run(
        "x509",
        "-req",
        "-in",
        "test.csr",
        "-CA",
        "ca.pem",
        "-CAkey",
        "ca.key",
        "-CAcreateserial",
        "-days",
        "1",
        "-extfile",
        "test.ext",
        "-out",
        "test.pem",
    )
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(work / "test.pem", work / "test.key")

    def choose_certificate(sock, name, context):
        if name == "test.wd.invalid":
            sock.context = ctx

    server.socket.context.set_servername_callback(choose_certificate)
    return ctx


def trust_fixture(home, profile, kind):
    assert home.name == "tester home" and profile.is_relative_to(home)
    dbs = [profile] if kind == "firefox" else [home / ".pki/nssdb", home / ".local/share/pki/nssdb"]
    for db in dbs:
        db.mkdir(parents=True, exist_ok=True)
        assert db.resolve().is_relative_to(home)

        def certutil(*args, db=db):
            subprocess.run(
                [os.environ.get("CERTUTIL", "certutil"), "-d", "sql:" + str(db), *args],
                check=True,
                cwd=home,
                env={"HOME": str(home), "PATH": os.environ["PATH"]},
            )

        certutil("-N", "--empty-password")
        certutil("-A", "-t", "C,,", "-n", "Watchdog fixture", "-i", str(home.parent / "ca.pem"))


class Browser:
    def req(self, path, body=None, method=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        c.request(
            method or ("POST" if body is not None else "GET"),
            self.sid + path,
            json.dumps(body) if body is not None else None,
            {"Content-Type": "application/json"},
        )
        r = c.getresponse()
        data = json.loads(r.read())["value"]
        c.close()
        if r.status >= 400:
            raise RuntimeError(str(data)[:700])
        return data

    def js(self, code, *args, async_=False):
        return self.req("/execute/" + ("async" if async_ else "sync"), dict(script=code, args=args))

    def go(self, url):
        self.req("/url", dict(url=url))

    def call(self, msg):
        return self.js(
            "const done=arguments[1]; (globalThis.browser||chrome).runtime.sendMessage(arguments[0]).then(done,e=>done({err:e.message}));",
            msg,
            async_=True,
        )

    def wait(self, condition, timeout=12):
        deadline = time.monotonic() + timeout
        while not self.js("return !!(" + condition + ")"):
            if time.monotonic() > deadline:
                raise TimeoutError(
                    (condition, self.js("return document.body.innerText.slice(0,600)"))
                )
            time.sleep(0.15)

    def firefox_login_consent(self, allow):
        # Use the actual Firefox consent dialog in this isolated WebDriver profile.
        assert self.kind == "firefox"
        self.req("/moz/context", {"context": "chrome"})
        try:
            dialog = "document.getElementById('addon-webext-permissions-notification')"
            self.wait(f"{dialog}?.getBoundingClientRect().width && !{dialog}.button.disabled")
            assert "Watchdog Smol" in self.js(f"return {dialog}.textContent")
            button = "button" if allow else "secondaryButton"
            self.js(f"{dialog}.{button}.click()")
        finally:
            self.req("/moz/context", {"context": "content"})

    def shot(self, name):
        time.sleep(0.21)
        sizes = self.js(
            "return [document.body.scrollWidth, document.body.clientWidth, document.body.scrollHeight]"
        )
        assert sizes[0] <= sizes[1], (name, sizes)
        if sizes[2] > 600:
            print("Scroll height", name, sizes[2], flush=True)
        body = self.req("/element", {"using": "css selector", "value": "body"})
        shot = self.req("/element/" + next(iter(body.values())) + "/screenshot")
        (TEST / (self.kind + "-" + name + ".png")).write_bytes(base64.b64decode(shot))

    def launch(self, stack, kind, home, *, trust_tls=True):
        self.port = available()
        self.sid = ""
        self.kind = kind
        env = {
            k: v
            for k, v in os.environ.items()
            if k
            in [
                "DISPLAY",
                "XAUTHORITY",
                "LANG",
                "PATH",
                "LD_LIBRARY_PATH",
                "DBUS_SESSION_BUS_ADDRESS",
                "XDG_RUNTIME_DIR",
            ]
        }
        profile = (
            home / ".config/google-chrome-for-testing"
            if kind == "chrome"
            else home / "profile-firefox"
        )
        profile.mkdir(exist_ok=True)
        if trust_tls:
            trust_fixture(home, profile, kind)
        (home / ".config").mkdir(exist_ok=True)
        env.update(
            HOME=str(home),
            SSL_CERT_FILE=str(home.parent / "cert.pem"),
            XDG_CONFIG_HOME=str(home / ".config"),
            XDG_CACHE_HOME=str(home / ".cache"),
            XDG_DATA_HOME=str(home / ".local/share"),
            TMPDIR=str(profile),
            MOZ_NO_REMOTE="1",
            GDK_BACKEND="x11",
            GTK_A11Y="none",
            NO_AT_BRIDGE="1",
        )
        driver, exe = map(str, BROWSERS[kind])
        log = stack.enter_context((TEST / (kind + "-driver.log")).open("w"))
        args = (
            ["--port=" + str(self.port)]
            if kind == "chrome"
            else ["--port", str(self.port), "--allow-system-access"]
        )
        proc = stack.enter_context(
            subprocess.Popen([driver, *args], env=env, cwd=home, stdout=log, stderr=log)
        )
        stack.callback(proc.terminate)
        for _ in range(60):
            try:
                self.req("/status")
                break
            except OSError:
                time.sleep(0.1)
        if kind == "chrome":
            options = [
                "--user-data-dir=" + str(profile),
                "--no-first-run",
                "--disable-sync",
                "--disable-background-networking",
                "--disable-component-update",
                "--disable-default-apps",
                "--disable-extensions-except=" + str(OUT / "chrome"),
                "--load-extension=" + str(OUT / "chrome"),
                "--window-size=760,870",
                "--disable-gpu",
                "--host-resolver-rules=MAP *.wd.invalid 127.0.0.1, MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1",
                "--disable-dev-shm-usage",
            ]
            caps = {"goog:chromeOptions": dict(binary=exe, args=options)}
            self.url = "chrome-extension://" + install.CHROME + "/popup.html"
        else:
            uuid = "4d74b0b6-3ee8-48ad-b74a-b8def25ada12"
            prefs = {
                "extensions.webextensions.uuids": json.dumps({install.GECKO: uuid}),
                "extensions.allowPrivateBrowsingByDefault": True,
                "network.proxy.type": 0,
                "network.dns.localDomains": "test.wd.invalid,direct.wd.invalid,sub.test.wd.invalid",
                "network.captive-portal-service.enabled": False,
                "network.connectivity-service.enabled": False,
                "network.trr.mode": 5,
                "app.update.auto": False,
                "browser.shell.checkDefaultBrowser": False,
                "browser.newtabpage.enabled": False,
                "extensions.update.enabled": False,
            }
            caps = {
                "moz:firefoxOptions": dict(
                    binary=exe, args=["-no-remote", "-profile", str(profile)], prefs=prefs
                )
            }
            self.url = "moz-extension://" + uuid + "/popup.html"
        session = self.req("/session", {"capabilities": {"alwaysMatch": caps}})
        self.sid = "/session/" + session["sessionId"]

        def shutdown():
            with contextlib.suppress(Exception):
                self.req("", method="DELETE")

        stack.callback(shutdown)
        print(kind, session["capabilities"]["browserVersion"], flush=True)
        self.req("/timeouts", {"pageLoad": 12000, "script": 45000})
        if kind == "firefox":
            print(
                "Temporary add-on",
                self.req(
                    "/moz/addon/install",
                    dict(
                        path=str(OUT / "watchdog-smol-firefox.zip"),
                        temporary=True,
                        allowPrivateBrowsing=True,
                    ),
                ),
                flush=True,
            )
        self.go(self.url)
        assert self.js("return document.title") == "Watchdog Smol"
        self.wait("document.querySelector('h1')")
        assert self.js("return document.querySelector('h1').textContent") == "Watchdog smol"
        assert (
            self.js("return (globalThis.browser||chrome).runtime.getManifest().name")
            == "Watchdog Smol – Proxy Manager"
        )
        assert self.js("""
            const title = document.querySelector('h1'), tag = title.querySelector('sup');
            const style = getComputedStyle(tag);
            return parseFloat(style.fontSize) < parseFloat(getComputedStyle(title).fontSize)
                && style.verticalAlign === 'super' && style.color === 'rgb(255, 178, 88)'
                && document.body.scrollWidth <= document.body.clientWidth;
        """)

    def click(self, action, key=None, timeout=15):
        sel = f'[data-action="{action}"]' + (f'[data-id="{key}"]' if key is not None else "")
        self.wait(
            f'document.querySelector({json.dumps(sel)}) && document.querySelector("#popup").getAttribute("aria-busy")!=="true"'
        )
        self.js("document.querySelector(arguments[0]).click()", sel)
        self.wait('document.querySelector("#popup").getAttribute("aria-busy")!=="true"', timeout)

    def move(self, selector):
        x, y = self.js(
            "const r=document.querySelector(arguments[0]).getBoundingClientRect();return [Math.floor(r.x+r.width/2),Math.floor(r.y+r.height/2)]",
            selector,
        )
        self.req(
            "/actions",
            {
                "actions": [
                    dict(
                        type="pointer",
                        id="mouse",
                        parameters={"pointerType": "mouse"},
                        actions=[
                            dict(type="pointerMove", x=x, y=y, duration=50, origin="viewport")
                        ],
                    )
                ]
            },
        )

    def key(self, key):
        self.req(
            "/actions",
            {
                "actions": [
                    dict(
                        type="key",
                        id="keys",
                        actions=[dict(type="keyDown", value=key), dict(type="keyUp", value=key)],
                    )
                ]
            },
        )

    def check_hint(self, key, text):
        self.wait("!document.querySelector('#tooltip').hidden")
        # A toolbar popup can notify the extension of a resize just for showing help.
        self.js("window.dispatchEvent(new Event('resize'))")
        assert self.js(
            """
            const owner = document.querySelector('[aria-describedby=tooltip]');
            const tip = document.querySelector('[role=tooltip]');
            const r = tip.getBoundingClientRect(), box = document.querySelector('#popup').getBoundingClientRect();
            const btn = owner.getBoundingClientRect();
            return !document.querySelector('#dialog').open && !owner.title && !owner.hasAttribute('aria-haspopup')
              && owner.dataset.id === arguments[0] && tip.textContent.includes(arguments[1])
              && r.left >= box.left && r.right <= box.right && r.top >= box.top && r.bottom <= box.bottom
              && (r.top >= btn.bottom || r.bottom <= btn.top);
        """,
            key,
            text,
        )

    def settings(self):
        return self.js(
            "const done=arguments[0]; (globalThis.browser||chrome).proxy.settings.get({}).then(done,e=>done({err:e.message}));",
            async_=True,
        )


def check_toolbar_help(b):
    """Exercise the actual toolbar panel, not just popup.html in a tab."""
    b.js("""
        const api = globalThis.browser || chrome;
        document.querySelector('#head h1').addEventListener('click', () => api.action.openPopup(),
            {once: true});
    """)
    title = b.req("/element", {"using": "css selector", "value": "#head h1"})
    b.req("/element/" + next(iter(title.values())) + "/click", {})
    panel = "(globalThis.browser || chrome).extension.getViews({type:'popup'})[0]"
    b.wait(f"{panel}?.document.querySelector('[data-action=add]')")
    b.js(f"{panel}.document.querySelector('[data-action=add]').click()")
    # A toolbar view can exist while Firefox is still sizing and focusing it.
    # Hover only once the destination has finished sliding into place.
    b.wait(f"""(() => {{
        const d = {panel}?.document;
        return d?.querySelector('.hint[data-id=meter]') &&
            d.querySelector('#screen').getAnimations().length === 0;
    }})()""")
    b.js(f"""
        const w = {panel};
        w.document.querySelector('.hint[data-id=meter]').dispatchEvent(
            new w.PointerEvent('pointerenter', {{pointerType:'mouse'}}));
        w.dispatchEvent(new w.Event('resize'));
    """)
    b.wait(f"{panel}?.document.querySelector('#tooltip:not([hidden])')?.offsetHeight > 0", 3)
    b.js(f"const w = {panel}; w.dispatchEvent(new w.Event('resize'))")
    time.sleep(0.2)
    assert b.js(f"""
        const w = {panel}, d = w.document, tip = d.querySelector('#tooltip');
        return !tip.hidden && tip.offsetHeight > 0 && tip.textContent.includes('charges for data')
            && !d.querySelector('#dialog').open && !d.querySelector('#meter').checked;
    """)
    b.js(f"{panel}.close()")
    b.wait(f"!{panel}")
    print("Toolbar help survives popup resize notifications", flush=True)


def check_refresh(b, *, library=False):
    if library:
        group_input(b, "#query", "SOCKS5")
        assert b.js("return document.querySelectorAll('#pcRows button').length") == 1
    else:
        assert not b.js("return document.querySelector('#query, #pcRows, [data-action=pc-fast]')")
    assert b.js("""
        const button=document.querySelector('[data-action=pc-refresh]');
        button.focus();
        button.click();
        const icon=button.querySelector('svg');
        return button.dataset.state==='running' && button.getAttribute('aria-disabled')==='true' &&
          getComputedStyle(icon).animationName==='refresh-spin';
    """)
    b.wait("document.querySelector('[data-action=pc-refresh][data-state=done]')")
    if library:
        assert b.js(
            "return document.querySelector('#query').value==='SOCKS5' && document.querySelectorAll('#pcRows button').length===1"
        )
    assert b.js("return document.activeElement.dataset.action==='pc-refresh'")
    b.wait("document.querySelector('[data-action=pc-refresh]').textContent==='Refresh'")


def shelves(b):
    return b.js("return [...document.querySelectorAll('.shelfToggle')].map(el=>el.dataset.id)")


def check_saved_group(b, group_id):
    assert b.js(
        """
        const row = document.activeElement;
        const screen = document.querySelector('#screen');
        const box = screen.getBoundingClientRect(), r = row.getBoundingClientRect();
        return screen.dataset.view === 'library' && !document.querySelector('#dialog').open
            && row.dataset.id === arguments[0] && r.height > 0
            && r.top >= box.top - 1 && r.bottom <= box.bottom + 1;
    """,
        group_id,
    )


def group_input(b, selector, text):
    b.js(
        """
        const input = document.querySelector(arguments[0]);
        input.value = arguments[1];
        input.dispatchEvent(new Event('input', {bubbles:true}));
    """,
        selector,
        text,
    )


def check_group_bar(b, visible, can_save=False):
    assert b.js(
        """
        const bar = document.querySelector('#groupBar');
        const save = bar.querySelector('.primary');
        const box = bar.getBoundingClientRect();
        return (box.height > 0) === arguments[0] && !save.disabled === arguments[1]
            && (!arguments[0] || (box.bottom <= 600 && box.top >=
                document.querySelector('#screen').getBoundingClientRect().bottom - 1
                && bar.scrollWidth <= bar.clientWidth));
    """,
        visible,
        can_save,
    )


def open_group_menu(b):
    b.js("document.querySelector('[popovertarget=groupMenu]').click()")
    b.wait("document.querySelector('#groupMenu:popover-open')")
    assert b.js("""
        const panel = document.querySelector('#groupMenu').getBoundingClientRect();
        const box = document.querySelector('#popup').getBoundingClientRect();
        return panel.left >= box.left && panel.right <= box.right && panel.height > 0
            && panel.top >= box.top && panel.bottom <= box.bottom;
    """)


def desktop_groups(b, home):
    click = b.click
    before = b.call(dict(cmd="read"))
    current = before["live"]["selected"]["id"]
    click("add")
    b.wait("document.querySelector('#raw')")
    assert b.js("""
        return [...document.querySelectorAll('[data-action=method]')].map(e=>e.textContent)
    """) == ["Paste", "File", "Manual"]
    click("back")
    b.wait("document.querySelector('#pcRows')")
    # An unrelated search in Proxies must not hide a newly created group.
    b.js(
        "const q=document.querySelector('#query');q.value='unmatched-list';q.dispatchEvent(new Event('input',{bubbles:true}))"
    )
    click("groups")
    check_group_bar(b, False)
    assert b.js("return !document.querySelector('#groupMenu')")
    group_input(b, "#query", "SOCKS5")
    check_group_bar(b, False)
    group_input(b, "#deskName", "Streaming")
    check_group_bar(b, True)
    assert b.js("return document.querySelectorAll('[data-action=desk-add]').length") == 1
    click("desk-add")
    assert b.js("return document.querySelector('[data-action=save-desktop]').disabled")
    b.js(
        "const q=document.querySelector('#query');q.value='';q.dispatchEvent(new Event('input',{bubbles:true}))"
    )
    assert b.js("return document.querySelectorAll('[data-action=desk-remove]').length") == 1
    click("desk-add")
    check_group_bar(b, True, True)
    b.shot("desktop-group")
    click("desk-remove")
    click("desk-bulk")
    assert b.js("return document.querySelectorAll('[data-action=desk-remove]').length") == 3
    click("desk-clear")
    click("desk-bulk")
    click("desk-mode", "manual")
    assert b.js("return document.querySelector('#deskName').value") == "Streaming"
    ids = b.js(
        "return [...document.querySelectorAll('[data-action=desk-up]')].map(b=>b.dataset.id)"
    )
    click("desk-up", ids[1])
    ids[0], ids[1] = ids[1], ids[0]
    while ids[0] != current:
        click("desk-up", current)
        i = ids.index(current)
        ids[i - 1], ids[i] = ids[i], ids[i - 1]
    b.shot("desktop-order")
    click("save-desktop")
    saved = b.call(dict(cmd="read"))
    assert saved["desktopGroups"][0]["members"] == ids
    assert saved["live"]["activeGroup"] is None and saved["config"] == before["config"]
    assert saved["live"]["selected"]["id"] == current
    check_saved_group(b, saved["desktopGroups"][0]["id"])
    b.shot("desktop-saved")
    group_id = saved["desktopGroups"][0]["id"]
    click("edit-desktop", group_id)
    assert b.js("return document.querySelector('#head h1').textContent") == "Edit group"
    assert b.js("return document.querySelector('#deskName').value") == "Streaming"
    assert b.js("""
        const selectors = ['#deskName','[data-action=desk-mode]','#priorities','#query',
           '#deskChoices','[popovertarget=groupMenu]'];
        return selectors.every(sel=>document.querySelector(sel)?.getBoundingClientRect().bottom<=600)
            && document.querySelector('#screen').dataset.view==='desktopEditor'
            && !document.querySelector('[data-action=desk-next], [data-action=edit-desktop], .groupState, [data-action=group-setup]');
    """)
    check_group_bar(b, False)
    assert b.js("return !document.querySelector('#groupMenu:popover-open')")
    open_group_menu(b)
    b.shot("desktop-menu")
    b.key("\ue00c")
    b.wait("!document.querySelector('#groupMenu:popover-open')")
    check_group_bar(b, False)
    group_input(b, "#deskName", "New name")
    check_group_bar(b, True, True)
    group_input(b, "#deskName", "Streaming")
    check_group_bar(b, False)
    click("desk-up", ids[1])
    check_group_bar(b, True, True)
    click("desk-down", ids[1])
    check_group_bar(b, False)
    click("desk-remove", ids[-1])
    b.shot("desktop-edit")
    group_input(b, "#query", "SOCKS5")
    group_input(b, "#deskName", "Discard this edit")
    click("desk-mode", "fast")
    click("discard-group")
    check_group_bar(b, False)
    assert b.js("""
        return document.querySelector('#deskName').value === 'Streaming'
            && document.querySelector('#query').value === 'SOCKS5'
            && document.querySelector('[data-action=desk-mode][aria-pressed=true]').dataset.id === 'manual'
            && document.querySelectorAll('[data-action=desk-remove]').length === 3;
    """)
    click("desk-mode", "fast")
    check_group_bar(b, True, True)
    click("back")
    assert b.js("return document.querySelector('#dialog').open")
    click("close")
    check_group_bar(b, True, True)
    click("back")
    click("confirm")
    assert b.call(dict(cmd="read"))["desktopGroups"] == saved["desktopGroups"]

    # Omit group support in the disposable test installation to emulate an older bridge.
    bridge = install.bridge_dir(home) / "bridge.py"
    assert home.name == "tester home" and bridge.resolve().is_relative_to(home)
    original = bridge.read_bytes()
    assert original == (BASE / "native/bridge.py").read_bytes()
    try:
        bridge.write_bytes(original.replace(b"groupSupport=", b"legacySupport="))
        click("pc-refresh")
        b.wait("document.querySelector('[data-action=group-setup]')")
        assert b.js(
            "return document.querySelector('#groupGuide').hidden && document.querySelector('[data-action=use-desktop]').disabled"
        )
        b.wait("document.querySelector('[data-action=pc-refresh] span').textContent==='Refresh'")
        b.shot("desktop-update")
        click("edit-desktop", group_id)
        click("desk-remove", ids[-1])
        click("desk-mode", "fast")
        assert b.js(
            "return document.querySelector('[data-action=save-desktop]:enabled') && !document.querySelector('#groupGuide')"
        )
        b.shot("desktop-fast")
        click("desk-add", ids[-1])
        click("desk-mode", "manual")
        check_group_bar(b, False)
        click("back")
        assert b.call(dict(cmd="read"))["desktopGroups"] == saved["desktopGroups"]
        click("group-setup")
        assert b.js("""
            return !document.querySelector('#groupGuide').hidden && !document.querySelector('#dialog').open
                && document.querySelector('#cmd').value.includes('--allow-control')
        """)
        click("group-setup")
        assert b.js("return document.querySelector('#groupGuide').hidden")
    finally:
        bridge.write_bytes(original)
    click("pc-refresh")
    b.wait("document.querySelector('[data-action=use-desktop]:enabled')")
    click("use-desktop")
    assert b.js("return document.querySelector('#dialog').getBoundingClientRect().bottom<=600")
    click("close")
    assert b.call(dict(cmd="read"))["live"]["activeGroup"] is None
    click("use-desktop")
    click("confirm", timeout=45)
    b.wait("document.querySelector('[data-action=stop-desktop]')")
    b.wait("document.querySelector('#notice').hidden")
    assert b.js(
        "return document.querySelector('[data-action=stop-desktop]').getAttribute('aria-checked')==='true'"
    )
    b.shot("desktop-active")
    active = b.call(dict(cmd="read"))
    assert active["live"]["activeGroup"]["members"] == ids
    assert active["live"]["selected"]["id"] == current and active["config"] == before["config"]
    assert shelves(b) == ["app", "desktopGroups"]
    click("edit-desktop", group_id)
    assert b.js("return document.querySelector('#head h1').textContent") == "Group details"
    assert b.js(
        "return document.querySelector('#deskName').readOnly && !document.querySelector('#groupMenu, #groupBar button')"
    )
    assert not b.js("return document.querySelector('[data-action=stop-desktop]')")
    click("back")
    click("stop-desktop")
    click("close")
    assert b.call(dict(cmd="read"))["live"]["activeGroup"]["id"] == group_id
    click("stop-desktop")
    click("confirm")
    click("edit-desktop", group_id)
    b.js("document.querySelector('#deskName').value='Travel'")
    click("desk-remove", ids[-1])
    click("desk-mode", "fast")
    click("save-desktop")
    check_saved_group(b, group_id)
    changed = b.call(dict(cmd="read"))
    assert changed["desktopGroups"] == [
        dict(id=group_id, name="Travel", members=ids[:-1], auto=True)
    ]
    assert changed["live"]["activeGroup"] is None and changed["live"]["selected"]["id"] == current
    click("edit-desktop", group_id)
    open_group_menu(b)
    click("delete-desktop")
    click("close")
    assert b.call(dict(cmd="read"))["desktopGroups"] == changed["desktopGroups"]
    open_group_menu(b)
    click("delete-desktop")
    click("confirm")
    assert not b.call(dict(cmd="read"))["desktopGroups"]
    b.wait("document.querySelector('#pcRows')")
    assert b.js("return document.querySelectorAll('.shelf').length") == 1
    print("Desktop group creation, shared activation, stop, edit and delete passed", flush=True)


def companion(b, home):
    result = b.call({"cmd": "read"})
    if not result.get("live", {}).get("ok"):
        print(
            b.js(
                "const cb=arguments[0]; chrome.runtime.sendNativeMessage('io.github.spacekestrel.watchdog_connect',{action:'status'}).then(d=>cb(d.state),e=>cb(e.message))",
                async_=True,
            ),
            flush=True,
        )
        raise AssertionError("No bridge")
    orig = b.settings()
    assert not result["config"]["enabled"]
    assert (
        b.call(dict(cmd="desktop", request=dict(action="auto", enabled=False))).get("error")
        == "confirm"
    )
    b.wait("document.querySelector('#power')")
    assert "Smol is paused" in b.js("return document.body.innerText")
    b.shot("off")
    click = b.click
    click("settings")
    b.shot("settings")
    assert "Quick guide" not in b.js("return document.body.innerText")
    click("pc")
    b.wait("document.querySelector('[data-action=follow]')")
    b.shot("app-settings")
    b.js("document.querySelector('#screen').focus()")
    b.key("\ue004")  # Tab into the first help button.
    b.check_hint("pc", "Follow Watchdog")
    b.key("\ue00c")  # Escape dismisses help without navigating.
    assert b.js(
        "return document.querySelector('#tooltip').hidden && document.activeElement.dataset.id==='pc'"
    )
    b.js(
        "document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'?',bubbles:true}))"
    )
    b.check_hint("pc", "Follow Watchdog")
    b.key("\ue004")
    assert b.js("return document.querySelector('#tooltip').hidden")
    check_refresh(b)
    click("home")
    b.call(dict(cmd="rule", how="only", host="test.wd.invalid"))
    click("power")
    assert b.js("return !document.querySelector('#dialog').open")
    on = b.call(dict(cmd="read"))
    time.sleep(0.45)
    b.shot("companion")
    assert on.get("level") == "controlled_by_this_extension", on.get("error")
    b.go(f"https://test.wd.invalid:{available()}/success")
    assert b.js("return document.body.innerText.trim()") == "Success"
    b.go(b.url)
    b.call(dict(cmd="scope", value="all"))
    b.go(b.url)
    b.wait("document.querySelector('.routeName')?.textContent.includes('Portugal')")
    time.sleep(0.4)
    b.shot("connected")
    assert b.js("return document.querySelector('[data-action=library]').textContent") == "Proxies"
    click("library")
    b.wait("document.querySelector('[data-action=fold][data-id=app][aria-expanded=true]')")
    assert b.js("return document.querySelector('#head h1').textContent") == "Proxies"
    assert b.js("return document.querySelectorAll('.shelf').length") == 1
    assert b.js("""
        return [...document.querySelectorAll('#head button')].map(e => e.dataset.action)
    """) == ["back", "groups", "add"]
    assert not b.js("return document.querySelector('#screen [data-action=add]')")
    assert b.js("return document.querySelectorAll('#pcRows button').length") == 3
    assert (
        b.js("return document.querySelector('#pcRows button').getAttribute('aria-current')")
        == "true"
    )
    b.shot("linked-library")
    b.move(".hint[data-id=appServers]")
    b.check_hint("appServers", "confirm")
    b.move("h1")
    b.wait("document.querySelector('#tooltip').hidden")
    assert b.js("return document.querySelectorAll('#pcRows button').length") == 3
    # ChromeDriver moves the pointer out during element capture. Capture tap help instead.
    click("help", "appServers")
    b.check_hint("appServers", "confirm")
    b.shot("inline-help")
    b.js("document.querySelector('[data-action=pc-server]:enabled').click()")
    b.wait("document.querySelector('#dialog').open")
    assert b.js("return document.querySelector('#tooltip').hidden")
    assert "every app" in b.js("return document.querySelector('#dialog').innerText")
    click("close")
    check_refresh(b, library=True)
    b.js(
        "const q=document.querySelector('#query');q.value='';q.dispatchEvent(new Event('input',{bubbles:true}))"
    )
    click("fold", "app")
    assert not b.js("return document.querySelector('#pcRows')")
    assert not b.call(dict(cmd="read"))["config"]["proxies"]
    click("fold", "app")
    assert b.js("return document.querySelectorAll('#pcRows button').length") == 3
    assert b.call(dict(cmd="read"))["live"]["selected"]["id"] == on["live"]["selected"]["id"]
    desktop_groups(b, home)
    click("back")
    b.call(dict(cmd="scope", value="listed"))
    click("change")
    b.wait("document.querySelectorAll('[data-action=pc-server]').length===3")
    b.shot("servers")
    b.js("document.querySelector('[data-action=pc-server]:enabled').click()")
    b.wait("document.querySelector('#dialog').open")
    click("close")
    assert b.call(dict(cmd="read"))["live"]["selected"]["id"] == on["live"]["selected"]["id"]
    click("back")
    click("settings")
    click("pc")
    for wanted in [False, True]:
        # A standby check can briefly hold the test monitor's switch lock.
        for _ in range(3):
            click("pc-auto")
            click("confirm")
            actual = b.call(dict(cmd="read"))["live"]["auto"]
            notice = b.js("return document.querySelector('#notice').innerText")
            if actual is wanted or "Watchdog is busy" not in notice:
                break
            time.sleep(0.5)
        assert actual is wanted, (wanted, actual, notice)
    click("home")
    click("change")
    click("pc-fast")
    assert b.js("return document.querySelector('#country').options[0].text") == "Any country"
    b.shot("hop")
    assert "192 MiB" in b.js("return document.querySelector('#dialog').textContent")
    click("close")
    click("pc-fast")
    b.js("const s=document.querySelector('#strategy');s.value='first';s.dispatchEvent(new Event('change'))")
    assert "first working" in b.js("return document.querySelector('#estimate').textContent")
    assert "every app" in b.js("return document.querySelector('#dialog').textContent")
    b.shot("confirm")
    click("confirm", timeout=40)
    assert b.call(dict(cmd="read"))["live"]["selected"]["id"] != on["live"]["selected"]["id"]

    print("Companion page through Watchdog, cancel, confirmed hop passed", flush=True)
    b.call(dict(cmd="rule", how="reset", host="test.wd.invalid"))
    assert b.call(dict(cmd="rule", how="never", host="example.org"))["config"]["rules"]
    assert b.call(dict(cmd="rule", how="reset", host="example.org"))["config"]["rules"] == []
    new = b.call(dict(cmd="enable", on=False))
    assert (
        new["level"] != "controlled_by_this_extension" and b.settings()["value"] == orig["value"]
    ), (orig, b.settings())
    print("Browser toggle, site exceptions and original setting restore passed", flush=True)
    if os.environ.get("WD_TEST_GUI") == "1":
        # Only in the dedicated test D-Bus session and Xvfb display.
        if b.js("return !!document.querySelector('[data-action=home]')"):
            click("home")
        click("settings")
        click("pc")
        click("launch")

        subprocess.run(
            ["gdbus", "wait", "--session", "--timeout", "8", "io.github.spacekestrel.Watchdog.Gui"],
            check=True,
            timeout=10,
        )
        print("Watchdog GUI registered on the private test bus", flush=True)

    # Both lists are available. Only Groups needs a source choice, and saving
    # either kind returns to the same library without applying a route.
    b.go(b.url)
    click("library")
    click("add")
    b.js("document.querySelector('#raw').value='127.0.0.1:8001#One\\n127.0.0.1:8002#Two'")
    click("review")
    click("save-list")
    click("library")
    assert shelves(b) == ["app", "servers"]
    click("groups")
    b.shot("group-source")
    click("new-desktop")
    click("desk-bulk")
    click("save-desktop")
    check_saved_group(b, b.call(dict(cmd="read"))["desktopGroups"][0]["id"])
    assert shelves(b) == ["app", "servers", "desktopGroups"]
    click("groups")
    click("make-group")
    check_group_bar(b, False)
    group_input(b, "#groupName", "Browser backups")
    for item in b.call(dict(cmd="read"))["config"]["proxies"]:
        click("include", item["id"])
    click("save-group")
    browser_group = b.call(dict(cmd="read"))["config"]["groups"][0]
    check_saved_group(b, browser_group["id"])
    assert shelves(b) == ["app", "servers", "desktopGroups", "groups"]
    click("edit", browser_group["id"])
    check_group_bar(b, False)
    click("unpick")
    check_group_bar(b, True)
    click("discard-group")
    check_group_bar(b, False)
    click("order", "manual")
    check_group_bar(b, True, True)
    click("lower")
    group_input(b, "#groupName", "Browser only")
    b.shot("browser-edit")
    click("save-group")
    updated = b.call(dict(cmd="read"))["config"]["groups"][0]
    assert updated["name"] == "Browser only" and not updated["auto"]
    assert updated["members"] == browser_group["members"][::-1]
    click("edit", updated["id"])
    check_group_bar(b, False)
    open_group_menu(b)
    click("delete")
    click("confirm")
    assert not b.call(dict(cmd="read"))["config"]["groups"]
    assert len(b.call(dict(cmd="read"))["config"]["proxies"]) == 2
    assert not b.call(dict(cmd="read"))["config"]["enabled"]
    assert b.settings()["value"] == orig["value"]
    print("Direct import and both group sources below the proxies passed", flush=True)


class Responder(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if ".wd.invalid" not in self.headers.get("Host", ""):
            self.send_error(404)
            return
        body = self.server.name.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


class Socks(Responder):
    def handle(self):
        if self.rfile.read(1) != b"\x05":
            return
        n = self.rfile.read(1)[0]
        self.rfile.read(n)
        self.wfile.write(b"\x05\x00")
        header = self.rfile.read(4)
        if not header:
            return
        size = {1: 4, 4: 16}.get(header[3])
        self.rfile.read(size if size else self.rfile.read(1)[0])
        self.rfile.read(2)
        self.wfile.write(b"\x05\x00\x00\x01\x7f\x00\x00\x01\x00\x00")
        super().handle()


def popup_features(b):
    move = b.move
    click = b.click
    image = "return document.querySelector('.mainAction canvas').toDataURL()"
    move("h1")
    time.sleep(0.25)
    first = b.js(image)
    time.sleep(0.3)
    assert first == b.js(image)
    move(".mainAction")
    time.sleep(0.85)
    assert first != b.js(image)
    b.shot("paw")
    move("h1")
    time.sleep(0.12)
    assert first == b.js(image)
    b.js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'r'}))")
    b.wait("document.querySelector('#options')")
    click("back")
    click("backups")
    b.shot("backups")
    click("back")
    click("inspect")
    b.shot("inspect")
    assert "Cloudflare" in b.js("return document.querySelector('#screen').textContent")
    assert b.js("return !!document.querySelector('[data-action=recheck]')")
    click("back")
    click("settings")
    click("keys")
    assert not b.call(dict(cmd="read"))["config"]["keys"]
    click("keys")
    click("privacy")
    click("protect")
    click("close")
    assert not b.call(dict(cmd="read"))["config"].get("allowDirect")
    click("protect")
    click("confirm")
    assert b.call(dict(cmd="read"))["config"]["allowDirect"]
    click("protect")
    assert not b.call(dict(cmd="read"))["config"]["allowDirect"]
    if os.environ.get("WD_TEST_LOGIN"):
        target = b.req("/element", {"using": "css selector", "value": "[data-action=rtc]"})
        b.req("/element/" + next(iter(target.values())) + "/click", {})
        if b.kind == "firefox":
            b.firefox_login_consent(True)
        b.wait("document.querySelector('[data-action=rtc]').getAttribute('aria-checked')==='true'")
        assert b.call(dict(cmd="read"))["rtc"]
        click("rtc")
        assert not b.call(dict(cmd="read"))["rtc"]
    b.shot("privacy")
    click("back")
    click("activity")
    click("log")
    text = b.js("return document.querySelector('#logText').value")
    assert "Connection changed" in text and "wd.invalid" not in text and "127.0.0.1" not in text
    click("close")
    click("clear-log")
    assert not b.call(dict(cmd="read"))["events"]
    click("home")
    print("Hover, shortcuts, inspection, privacy and redacted activity passed", flush=True)


def transfer_settings(b):
    click = b.click
    click("settings")
    click("transferPage")
    click("export-list")
    text = b.js("return document.querySelector('#exported').value")
    assert "@" not in text and len(text.splitlines()) == 5
    click("close")
    click("transfer")
    b.wait("document.querySelector('#settingsText')")
    blob = b.js("return document.querySelector('#settingsText').value")
    assert "127.0.0.1" not in blob and "Cloud" in blob
    b.js("document.querySelector('#settingsText').value='{}'")
    click("restore-data")
    b.wait("!document.querySelector('#problem').hidden")
    b.js("document.querySelector('#settingsText').value=arguments[0]", blob)
    click("restore-data")
    b.wait("document.querySelector('#modalHeading')?.textContent.includes('Replace')")
    click("confirm")
    b.wait("document.querySelector('#power')")
    config = b.call(dict(cmd="read"))["config"]
    assert not config["enabled"] and config["groups"][0]["name"] == "Cloud"
    # Restore materializes legacy relative rules. Reset once for legacy auth coverage.
    b.call(dict(cmd="rule", host="test.wd.invalid", how="only"))
    print("Address export and validated settings transfer passed", flush=True)


def separate_tabs(b, port, ids):
    # Browser tabs use the same test host. The owner closes before the remaining tab reloads.
    def select(handle):
        b.req("/window", {"handle": handle})

    def visit(handle, route):
        select(handle)
        b.go(f"http://test.wd.invalid:{port}/temp-{time.monotonic_ns()}")
        result = b.js("return document.body.innerText.trim()")
        assert result == route, (b.kind, route, result)
        select(main)

    main = b.req("/window")
    owner = b.req("/window/new", {"type": "tab"})["handle"]
    other = b.req("/window/new", {"type": "tab"})["handle"]
    assert b.call(dict(cmd="route", scope="all", id=ids[0], enable=True))["config"]["enabled"]
    visit(owner, "PROXY_A")
    owner_id = b.js(
        """
        const done=arguments[0];
        (globalThis.browser||chrome).tabs.query({url:'http://test.wd.invalid/*'}).then(t=>done(t[0]?.id))
    """,
        async_=True,
    )
    result = b.call(
        dict(cmd="route", scope="tab", host="test.wd.invalid", tabId=owner_id, id=ids[1])
    )
    assert result.get("temps"), result.get("error")
    visit(owner, "PROXY_B")
    visit(other, "PROXY_A" if b.kind == "firefox" else "PROXY_B")
    select(owner)
    b.req("/window", method="DELETE")
    select(main)
    time.sleep(0.5)
    assert not b.call(dict(cmd="read"))["temps"]
    visit(other, "PROXY_A")
    select(other)
    b.req("/window", method="DELETE")
    select(main)
    b.call(dict(cmd="enable", on=False))
    print("Temporary route, second tab scope, cleanup on close passed", flush=True)


def standalone(b, stack, ctx, home, env):
    def serve(name):
        s = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), Socks if name == "SOCKS" else Responder
        )
        s.name = name
        if name == "HTTPS":
            s.socket = ctx.wrap_socket(s.socket, server_side=True)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        stack.callback(s.server_close)
        stack.callback(s.shutdown)
        return s.server_port

    direct = serve("DIRECT")
    one, two = serve("PROXY_A"), serve("PROXY_B")
    socks = serve("SOCKS")
    secure = serve("HTTPS")
    dead = available()

    click = b.click

    def check(host, expected):
        time.sleep(0.28)
        u = f"http://{host}.wd.invalid:{direct}/test-{time.monotonic_ns()}"
        try:
            b.go(u)
            value = b.js("return document.body.innerText.trim().slice(0,100)")
        except RuntimeError as err:
            if (
                "error page" not in str(err).lower()
                and "neterror" not in str(err).lower()
                and "ERR_PROXY" not in str(err)
            ):
                raise
            print("Test navigation", str(err)[:155], flush=True)
            value = "network error"
        print(host, expected, "observed", value[:45], flush=True)
        if expected == "FAILED":
            assert value not in ["PROXY_A", "PROXY_B", "SOCKS", "DIRECT", "HTTPS"], value
        else:
            assert value == expected, (value, expected)
        b.go(b.url)
        b.wait("document.querySelector('#power')")

    original = b.settings()
    # Reset just this disposable profile to cover first run without the companion.
    b.js(
        "const done=arguments[0];(globalThis.browser||chrome).storage.local.clear().then(()=>done(true))",
        async_=True,
    )
    b.go(b.url)
    b.wait("document.querySelector('[data-action=onboard-pc]')")
    check_toolbar_help(b)
    assert b.call(dict(cmd="enable", on=True))["error"] == "no_bridge"
    assert b.settings()["value"] == original["value"]
    b.shot("choose")
    click("onboard-pc")
    assert b.js("return document.querySelector('#cmd').value") == "python3 -IB native/install.py"
    b.shot("setup")
    click("pc-refresh")
    assert b.js(
        "return document.querySelector('[data-action=pc-refresh]').dataset.state==='failed'"
    )
    click("back")
    click("add")
    b.shot("import")
    click("help", "meter")
    b.check_hint("meter", "charges for data")
    b.js(
        "document.querySelector('h2').dispatchEvent(new PointerEvent('pointerdown', {bubbles:true, pointerType:'touch'}))"
    )
    assert b.js("return document.querySelector('#tooltip').hidden")
    assert not b.js("return document.querySelector('#meter').checked")

    def paste(text):
        b.js(
            "const f=document.querySelector('#raw');f.value=arguments[0];f.dispatchEvent(new Event('input',{bubbles:true}))",
            text,
        )
        click("review")

    paste("example.org:8080\nbad")
    b.wait("document.querySelector('#addError').textContent.includes('Line 2')")
    b.shot("fix-address")
    assert not b.call(dict(cmd="read"))["config"]["proxies"]
    paste("socks5://example:dummysecret@proxy.example.org:1080")
    assert b.js(
        "return document.querySelector('#addError').textContent.includes('Watchdog')&&!document.body.innerText.includes('dummysecret')"
    )
    click("method", "file")
    b.shot("file")
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "list.txt"
        path.write_text("https://proxy.example.org:8080")
        field = b.req("/element", {"using": "css selector", "value": "#upload"})
        b.req(
            "/element/" + next(iter(field.values())) + "/value",
            {"text": str(path), "value": list(str(path))},
        )
        b.wait("document.querySelector('#filename').textContent.includes('File loaded')")
        click("review")
        assert "HTTPS" in b.js("return document.body.innerText")
        click("back")
        assert "File loaded" in b.js("return document.querySelector('#filename').textContent")
        click("review")
        assert "proxy.example.org:8080" in b.js("return document.body.textContent")
        click("back")
    click("method", "manual")
    b.shot("manual")
    b.js(
        "for(const [id,value] of Object.entries({host:'gateway.example.org',port:'8080',user:'fixtureuser',pass:'fakepass'}))document.getElementById(id).value=value;document.querySelector('#meter').click()"
    )
    click("review")
    b.shot("residential")
    assert b.js(
        "return !document.querySelector('[data-action=trials]')&&!document.body.innerText.includes('fakepass')&&!document.body.innerText.includes('fixtureuser')"
    )
    click("trial", 0)
    click("close")
    click("back")
    assert b.js("""
        return document.querySelector('#pass').value === 'fakepass' &&
            document.querySelector('#user').value === 'fixtureuser' &&
            document.querySelector('#meter').checked && !document.body.innerHTML.includes('fakepass')
    """)
    b.js("document.querySelector('#meter').checked=false")
    click("method", "paste")
    b.js(
        """
        const data=new DataTransfer();
        data.items.add(new File([arguments[0]],'list.csv',{type:'text/csv'}));
        document.getElementById('raw').dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:data}))
    """,
        "port,host,type,username,password\n8000,gateway.example.org,https,fixtureuser,fakepass\n8080,backup.example.org,http,,\n1080,socks.example.org,socks5,,",
    )
    b.wait("document.querySelector('#filename')?.textContent.includes('File loaded')")
    click("review")
    assert b.js(
        "return document.querySelectorAll('[data-action=trial]').length===3&&!document.body.innerText.includes('fakepass')&&!document.body.innerText.includes('fixtureuser')"
    )
    b.shot("preview")
    click("trial", 1)
    # A single proxy with no credentials starts its test directly.
    b.wait(
        "document.querySelector('#dialog').open && document.querySelector('#cmd')?.value.includes('--checks-only')"
    )
    assert not b.call(dict(cmd="read"))["config"]["proxies"]
    click("close")
    click("back")

    # Check the real native host against a local proxy that requires a login.
    # It always refuses the CONNECT and never forwards traffic.
    class Challenge(Responder):
        def do_GET(self):
            if (
                self.headers.get("Proxy-Authorization")
                == "Basic " + base64.b64encode(b"sample:abc:123").decode()
            ):
                return super().do_GET()
            self.do_CONNECT()

        def do_CONNECT(self):
            self.server.seen.append(self.headers.get("Proxy-Authorization"))
            self.send_response(407)
            self.send_header("Proxy-Authenticate", 'Basic realm="Smol"')
            self.end_headers()

    fixture = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Challenge)
    fixture.seen = []
    fixture.name = "AUTH"
    threading.Thread(target=fixture.serve_forever, daemon=True).start()
    stack.callback(fixture.server_close)
    stack.callback(fixture.shutdown)
    install_cmd = [sys.executable, "-IB", BASE / "native/install.py", "--checks-only"]
    subprocess.run(
        [
            *install_cmd,
            "--browser",
            "google-chrome-for-testing" if b.kind == "chrome" else "firefox",
        ],
        cwd=home,
        env=env,
        check=True,
    )
    click("method", "paste")
    paste(f"127.0.0.1:{fixture.server_port}:sample:abc:123")
    assert not fixture.seen
    click("trial", 0)
    if b.kind == "chrome":
        # Firefox deliberately omits plain HTTP credentials.
        click("confirm")
    b.wait("document.querySelector('#screen').textContent.includes('Login needed')")
    expected_login = "Basic " + base64.b64encode(b"sample:abc:123").decode()
    assert fixture.seen == [None if b.kind == "firefox" else expected_login]
    if b.kind == "firefox":
        assert b.js("return !document.querySelector('[data-action=auto-login]')")
    # Use a TLS-protected challenge for the actual browser session sign-in.
    secured = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Challenge)
    secured.socket = ctx.wrap_socket(secured.socket, server_side=True)
    secured.seen = []
    secured.name = "AUTH"
    threading.Thread(target=secured.serve_forever, daemon=True).start()
    stack.callback(secured.server_close)
    stack.callback(secured.shutdown)
    assert b.settings()["value"] == original["value"]
    subprocess.run([*install_cmd, "--remove"], cwd=home, env=env, check=True)
    click("back")
    click("method", "paste")
    paste(f"127.0.0.1:{one}#Orchid")
    click("save-list")
    b.wait("document.querySelector('.routeName')?.textContent.includes('Orchid')")
    assert b.js("return document.querySelector('#power').getAttribute('aria-checked')==='false'")
    b.shot("saved")
    click("library")
    assert b.js("return document.querySelectorAll('.shelf').length") == 1
    assert b.js("return document.querySelector('[data-action=fold]').dataset.id") == "servers"
    click("groups")
    b.wait("document.querySelector('#notice').textContent.includes('two proxies')")
    click("add")
    b.wait("document.querySelector('#raw')")
    paste(
        f"http://127.0.0.1:{two}#Violet\nsocks5://127.0.0.1:{socks}#Lagoon\n127.0.0.1:{dead}#Unreachable\nhttps://127.0.0.1:{secure}#Lemon"
    )
    click("save-list")
    b.wait("document.querySelectorAll('[data-action=details]').length===5")
    b.shot("standalone-servers")
    assert (
        b.call(dict(cmd="add", text="http://user:pass@bad.example:8888", protocol="http"))["error"]
        == "credentials"
    )
    ids = [p["id"] for p in b.call(dict(cmd="read"))["config"]["proxies"]]
    click("details", ids[0])
    click("rename")
    b.js("document.querySelector('#region').value='FR'")
    click("confirm")
    click("back")
    click("groups")
    b.js("document.querySelector('#groupName').value='Cloud'")
    click("order", "manual")
    click("include", ids[1])
    click("include", ids[3])
    click("higher", ids[3])
    b.shot("group")
    click("save-group")
    group = b.call(dict(cmd="read"))["config"]["groups"][0]
    assert group["members"] == [ids[3], ids[1]]
    check_saved_group(b, group["id"])
    assert shelves(b) == ["servers", "groups"]
    click("use-picked", group["id"])
    b.wait("document.querySelector('.destinations')")
    click("back")
    click("back")
    click("settings")
    click("websites")
    click("site-new")
    b.js("document.querySelector('#newSite').value='https://test.wd.invalid/path?query'")
    click("confirm")
    click("choose", group["id"])
    b.js(
        "const t=document.querySelector('#tester');t.value='sub.test.wd.invalid';t.dispatchEvent(new Event('input',{bubbles:true}))"
    )
    assert "Cloud" in b.js("return document.querySelector('#testSummary').textContent")
    b.shot("rules")
    click("home")
    click("power")
    assert b.js("return !document.querySelector('#dialog').open")
    time.sleep(0.35)
    b.shot("standalone")
    click("change")
    b.shot("picker")
    click("choose", ids[1])
    click("apply", "all")
    click("undo")
    assert b.call(dict(cmd="read"))["config"]["selected"] == ids[0]
    assert b.call(dict(cmd="mode", value="companion"))["error"] == "active"
    assert b.call(dict(cmd="remove", id=ids[0]))["error"] == "in_use"
    popup_features(b)
    check("test", "PROXY_B")
    check("sub.test", "PROXY_B")
    check("direct", "PROXY_A")
    assert b.call(dict(cmd="route", scope="site", host="sub.test.wd.invalid", id=ids[2]))["config"][
        "enabled"
    ]
    check("sub.test", "SOCKS")
    b.call(dict(cmd="rule", host="test.wd.invalid", how="only"))
    check("test", "PROXY_A")
    check("sub.test", "PROXY_A")
    check("direct", "DIRECT")

    b.call(dict(cmd="rule", host="sub.test.wd.invalid", how="never"))
    check("sub.test", "DIRECT")
    assert b.call(dict(cmd="pick", id=ids[1]))["config"]["selected"] == ids[1]
    check("test", "PROXY_B")
    assert b.call(dict(cmd="pick", id=ids[2]))["config"]["selected"] == ids[2]
    check("test", "SOCKS")
    assert b.call(dict(cmd="pick", id=ids[4]))["config"]["selected"] == ids[4]
    check("test", "HTTPS")
    assert b.call(dict(cmd="pick", id=ids[3]))["config"]["selected"] == ids[3]
    assert b.call(dict(cmd="fallback", on=True))["config"]["fallback"]
    check("test", "PROXY_A")
    assert not b.call(dict(cmd="fallback", on=False))["config"]["fallback"]
    check("test", "FAILED")
    b.call(dict(cmd="enable", on=False))
    assert b.settings()["value"] == original["value"]
    check("test", "DIRECT")
    transfer_settings(b)
    b.go("about:blank")
    b.go(b.url + "#import")
    b.wait("document.querySelector('#raw')")
    b.js("document.querySelector('#meter').click()")
    paste(f"https://sample:abc%3A123@127.0.0.1:{secured.server_port}")
    granted = bool(os.environ.get("WD_TEST_LOGIN"))
    if granted:
        click("auto-login")
    save = b.req("/element", {"using": "css selector", "value": "[data-action=save-list]"})
    b.req("/element/" + next(iter(save.values())) + "/click", {})
    if b.kind == "firefox" and granted:
        b.firefox_login_consent(False)
        b.wait("document.querySelector('#notice').textContent.includes('Login permission')")
        assert len(b.call({"cmd": "read"})["config"]["proxies"]) == 5
        assert not b.call({"cmd": "read"})["signedIn"]
        b.req("/element/" + next(iter(save.values())) + "/click", {})
        b.firefox_login_consent(True)
    b.wait("document.querySelectorAll('[data-action=details]').length===6")
    result = b.call({"cmd": "read"})
    assert "abc:123" not in json.dumps(result)
    last = result["config"]["proxies"][-1]
    assert last["metered"] and last["login"] and (last["id"] in result["signedIn"]) == granted
    assert not b.js("return document.getElementById('raw')")
    click("use-picked", last["id"])
    click("apply", "all")
    assert "charge" in b.js("return document.querySelector('#dialog').textContent")
    click("close")
    if granted:
        assert b.call(dict(cmd="pick", id=last["id"]))["config"]["selected"] == last["id"]
        assert b.call(dict(cmd="enable", on=True))["config"]["enabled"]
        check("test", "AUTH")
        b.call(dict(cmd="enable", on=False))
        b.go(b.url)
        click("library")
    else:
        click("back")
    click("details", last["id"])
    click("login")
    if granted:
        click("confirm")
        assert not b.call({"cmd": "read"})["signedIn"]
        separate_tabs(b, direct, ids)
    else:
        b.shot("session")
        click("close")
    assert b.settings()["value"] == original["value"]

    print(
        "Standalone add, protected routing, subdomains, bypass, selection, SOCKS, fallback, failure and restore passed",
        flush=True,
    )


def exercise(work, state, call, start_provider, url, env, server):
    import proxy_pool

    endpoints, inbounds = proxy_pool.listeners(work)
    start_provider("pool", inbounds)
    call(
        "setup",
        "--name",
        "lab",
        "--file",
        "-",
        secret="\n".join([endpoints[k] for k in ["SecureAuth", "SocksAuth", "WebOpen"]]),
    )
    home = Path(env["HOME"])
    assert home == work / "tester home"
    ctx = fixture_tls(work, server)
    failed = 0
    for kind in sys.argv[1:] or BROWSERS:
        try:
            subprocess.run(
                [
                    sys.executable,
                    "-IB",
                    BASE / "native/install.py",
                    "--allow-control",
                    "--browser",
                    "google-chrome-for-testing" if kind == "chrome" else "firefox",
                ],
                cwd=home,
                env=env,
                check=True,
            )
            with contextlib.ExitStack() as stack:
                b = Browser()
                b.launch(stack, kind, home)
                companion(b, home)
                subprocess.run(
                    [sys.executable, "-IB", BASE / "native/install.py", "--remove"],
                    cwd=home,
                    env=env,
                    check=True,
                )
                standalone(b, stack, ctx, home, env)
        except Exception:
            failed = 1
            traceback.print_exc()
            print((TEST / (kind + "-driver.log")).read_text()[-450:])
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    sys.path.insert(0, str(BASE.parent / "tests/integration"))
    import local

    with tempfile.TemporaryDirectory() as work:
        if os.environ.get("WD_TEST_LOGIN") and (len(sys.argv) == 1 or "chrome" in sys.argv[1:]):
            # Only Chrome needs a separate fixture with the optional host permission pre-granted.
            import shutil

            src, OUT = OUT, Path(work) / "login-test"
            shutil.copytree(src / "chrome", OUT / "chrome")
            if len(sys.argv) == 1 or "firefox" in sys.argv[1:]:
                shutil.copyfile(
                    src / "watchdog-smol-firefox.zip", OUT / "watchdog-smol-firefox.zip"
                )
            manifest = OUT / "chrome/manifest.json"
            m = json.loads(manifest.read_text())
            m["host_permissions"] = m.pop("optional_host_permissions")
            m["permissions"].extend(m.pop("optional_permissions"))
            manifest.write_text(json.dumps(m))
        local.run(
            Path(work), Path(os.environ["WD_XRAY"]).resolve(), dashboard=exercise, native=True
        )
