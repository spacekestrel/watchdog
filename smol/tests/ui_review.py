# SPDX-License-Identifier: MPL-2.0
"""Reproduce the 12 UI review cases with a temporary profile and 31 fictional servers."""

import contextlib
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import browser

# Simulate a busy app except when replacing an active group in the local snapshot.
HOST = b"""#!/usr/bin/python3 -IB
import json, struct, sys
from pathlib import Path
size, = struct.unpack('=I', sys.stdin.buffer.read(4))
request = json.loads(sys.stdin.buffer.read(size))
path = Path(__file__).with_name('snapshot.json')
active = json.loads(path.read_bytes()).get('activeGroup')
if request == {'action':'status'}:
    msg = path.read_bytes()
elif request['action'] == 'serverGroup' and active and request['expected'] == active['id']:
    data = json.loads(path.read_bytes())
    data['activeGroup'] = request['group']
    path.write_text(json.dumps(data))
    msg = json.dumps({'ok':True}).encode()
else:
    msg = json.dumps({'error':'busy'}).encode()
sys.stdout.buffer.write(struct.pack('=I',len(msg)) + msg)
"""


def snapshot(home, group=None, auto=True, controls=True):
    countries = ["DE", "PL", "NL", "PL", "FR", "JP", "US", "GB"]
    rows = [
        dict(
            cc=countries[i % 8],
            id=f"{0x10AC1 + i * 15471:05x}" + "0" * 19,
            ms=[276, 1941, 574, 842, 238, 1043, 362, 157][i % 8] + i // 8,
            protocol="VLESS / TCP",
            selected=i == 1,
            ready=i in (0, 2, 3),
            blocked=False,
            metered=False,
        )
        for i in range(31)
    ]
    data = dict(
        ok=True,
        groupSupport=True,
        activeGroup=group,
        port=23451,
        controls=controls,
        auto=auto,
        cc="PL",
        state="verified",
        standby=3,
        ms=1941,
        rates=None,
        trend=[],
        selected=rows[1],
        servers=rows,
        total=len(rows),
    )
    path = browser.install.bridge_dir(home) / "snapshot.json"
    assert path.is_relative_to(home)
    path.write_text(json.dumps(data))


def review(b, home):
    click = b.click

    def fill(selector, value):
        browser.group_input(b, selector, value)

    def text(selector="body"):
        return b.js("return document.querySelector(arguments[0]).innerText", selector)

    def count(selector):
        return b.js("return document.querySelectorAll(arguments[0]).length", selector)

    def reopen():
        b.go(b.url)
        b.wait("document.querySelector('#power')")

    def read():
        return b.call({"cmd": "read"})

    def check_ports(selector):
        assert b.js(
            """
            const rows = [...document.querySelectorAll(arguments[0] + ' .endpoint')];
            return rows.length >= 3 && ['8001','8002','8003'].every(port =>
              rows.some(el => {
                const end = el.lastElementChild.getBoundingClientRect();
                return el.textContent === 'proxy.example.org:' + port && end.width > 0 &&
                  end.right <= el.closest('.cell').getBoundingClientRect().right;
              }));
        """,
            selector,
        ), selector

    def power():
        before = read()["config"]["enabled"]
        click("power")
        assert not count("dialog[open]")
        assert read()["config"]["enabled"] is not before
        assert b.js("return document.querySelector('#power').ariaChecked") == str(not before).lower()

    def rule(host):
        click("site-new")
        fill("#newSite", host)
        click("confirm")
        assert not count("[data-action=pc-server], [data-action=pc-fast]")

    assert len(read()["live"]["servers"]) == 31
    original = b.settings()["value"]
    power()
    assert read()["config"]["enabled"]
    b.shot("one-click-on")
    click("backups")
    assert "Watchdog Desktop" in text() and "If all proxies fail" in text()
    assert not count("[data-action=pc]") and count("[data-action=privacy]") == 1
    assert text().count("Standby") == 3 and "In use" in text()
    b.shot("desktop-backups")
    click("back")
    power()
    assert b.settings()["value"] == original
    power()
    click("change")
    assert not count("[data-action=add], [data-id=direct], [data-id=app], [data-action=pc]")
    assert "connects" not in text() and "Connect directly" not in text()
    assert "every app using Watchdog Desktop" in text() and "Test & switch" in text()
    assert b.js("const s=document.querySelector('#screen'); return s.scrollHeight <= s.clientHeight")
    b.shot("hop")
    assert count("[data-action=pc-fast]") and count("#pcRows button") == 4
    click("all-servers")
    assert count("#pcRows button") == 31
    fill("#query", "Germany")
    assert count("#pcRows button") == 4 and "Watchdog Desktop servers" in text()
    b.shot("hop-germany")
    click("pc-fast")
    assert b.js("return document.querySelector('#country').value") == "DE"
    b.shot("test-and-switch")
    assert "192 MiB" in text("#estimate")
    fill("#count", "5")
    assert "320 MiB" in text("#estimate")
    fill("#count", "9")
    assert count("[data-action=confirm]:disabled")
    click("close")
    click("pc-server")
    assert not count("dialog[open]") and "busy" in text("#notice")
    click("back")
    click("settings")
    assert "Watchdog Desktop" in text("[data-action=pc]")
    title = "How " + ("Firefox" if b.kind == "firefox" else "Chrome") + " connects"
    assert title in text("[data-action=connections]")
    assert not count("[data-action=set-default], [data-action=saved-default]")
    assert "Follow Watchdog Desktop" not in text() and "Connect directly" not in text()
    b.shot("settings")
    click("connections")
    assert title in text("h2") and not count("[data-action=websites]")
    assert "Follow Watchdog Desktop" in text() and "Connect directly" in text()
    assert "Sites may see your usual IP" in text()
    assert count("[data-action=set-default][data-id=app].selected") == 1
    b.shot("connections")
    current = read()["live"]["selected"]["id"]
    click("set-default", "direct")
    assert count("[data-action=set-default][data-id=direct].selected") == 1
    assert not count("dialog[open]") and read()["config"]["scope"] == "listed"
    click("undo")
    assert count("[data-action=set-default][data-id=app].selected") == 1
    click("set-default", "direct")
    click("set-default", "app")
    assert read()["live"]["selected"]["id"] == current and read()["config"]["scope"] == "all"
    click("back")
    assert count("[data-action=connections]") == 1 and not count("[data-action=set-default]")
    click("pc")
    assert "Following Watchdog Desktop" in text() and not count("#query, #pcRows, [data-action=follow]")
    b.shot("following")
    click("home")
    click("library")
    assert "New group" in text("#head")
    click("groups")
    fill("#deskName", "Europe")
    click("desk-add")
    click("desk-add")
    b.js("document.activeElement.blur()")
    b.shot("desktop-dirty31")
    click("desk-mode", "manual")
    b.shot("desktop-manual31")
    click("desk-mode", "fast")
    click("desk-add")
    click("save-desktop")
    group = read()["desktopGroups"][0]
    assert not count(".deskGroupRow .i-edit")
    assert count(".deskGroupRow button") == 2
    b.shot("saved-list31")
    click("use-desktop")
    assert not count("dialog[open]") and "busy" in text("#notice")
    assert count('[data-action=use-desktop][aria-checked=false]:enabled') == 1
    # Replace an existing Watchdog group in one click, without first turning it off.
    snapshot(home, dict(group, id="d" + "0" * 32, members=group["members"][:2]))
    reopen()
    click("library")
    assert count("[data-action=stop-desktop]") == 1
    click("use-desktop", group["id"])
    assert not count("dialog[open]")
    assert read()["live"]["activeGroup"]["id"] == group["id"]
    assert count('[data-action=stop-desktop][aria-checked=true]') == 1
    b.shot("group-switched")
    click("edit-desktop")
    assert "Group details" in text("#head")
    assert b.js("return document.querySelector('#deskName').readOnly")
    click("back")
    click("back")
    click("backups")
    assert text().count("Europe") == 1 and not count(".deskGroupRow")
    assert "Poland" in text(".deskRow") and "In use" in text(".deskRow")
    assert "Backup 1" in text() and "Backup 2" in text()
    b.shot("active-backups")
    snapshot(home, group, auto=False)
    reopen()
    assert "Auto-switch paused" in text(".backupCard")
    click("backups")
    assert "Europe selected" in text() and count("[data-action=pc-auto]") == 1
    assert "Backup 2" in text() and not count("[role=switch]")
    b.shot("paused-backups")
    click("pc-auto")
    assert not count("dialog[open]") and "busy" in text("#notice")
    snapshot(home)
    reopen()
    power()
    assert b.settings()["value"] == original
    assert not read()["config"]["enabled"]
    frame = "return document.querySelector('.mainAction canvas').toDataURL()"
    color = "return getComputedStyle(document.querySelector('.mainAction canvas')).filter"
    idle = b.js(frame)
    b.move(".mainAction")
    b.wait("document.querySelector('.mainAction').matches(':hover')")
    time.sleep(0.7)
    assert b.js(color) == "grayscale(1)" and b.js(frame) == idle
    assert b.js("return getComputedStyle(document.querySelector('.mainAction')).filter") == "none"
    b.shot("one-click-paused")
    b.move("h1")
    power()
    assert b.js(color) == "none"
    b.move(".mainAction")
    b.wait("document.querySelector('.mainAction').matches(':hover')")
    time.sleep(0.7)
    assert b.js(frame) != idle
    b.move("h1")
    power()
    assert b.settings()["value"] == original
    print(
        "Hop, shared scope, group controls, backup order, pause and Watchdog Desktop settings passed", flush=True
    )

    # Start again from a never-enabled profile so there is no remembered port.
    b.js(
        """
        const done = arguments[0], api = globalThis.browser || chrome;
        Promise.all([api.storage.local.clear(), api.storage.session.clear()]).then(() => done(true));
    """,
        async_=True,
    )
    reopen()
    click("library")
    click("add")
    fill("#raw", "https://fixture:dummysecret@proxy.example.org:9000")
    click("review")
    click("back")
    assert b.js("""
        return !document.querySelector('#masked').hidden &&
           document.querySelector('#raw').value.includes('dummysecret') &&
           !document.body.innerHTML.includes('dummysecret')
    """)
    reopen()
    click("library")
    click("add")
    assert not b.js("return document.querySelector('#raw').value")
    entries = "\n".join(f"proxy.example.org:{port}" for port in (8001, 8002, 8003))
    fill("#raw", entries)
    fill("#type", "socks5")
    click("review")
    check_ports("#screen")
    click("back")
    assert b.js("return document.querySelector('#raw').value") == entries
    assert b.js("return document.querySelector('#type').value") == "socks5"
    b.shot("review-return")
    click("review")
    click("save-list")
    saved = read()["config"]
    assert saved["mode"] == "standalone" and not saved["enabled"]
    assert saved["proxies"][0]["scheme"] == "socks5"
    assert b.settings()["value"] == original
    for _ in range(2):
        click("library")
        assert count("#pcRows button") == 4
        check_ports("#items")
        reopen()
    click("change")
    check_ports("#options")
    assert not count("[data-action=add], [data-action=choose][data-id=direct], [data-action=choose][data-id=app]")
    fill("#query", "8002")
    assert count("#options .choice") == 1 and ":8002" in text()
    b.shot("find-port")
    click("back")
    click("library")
    click("fold", "app")
    b.shot("same-host")
    click("back")
    print(
        "Draft restoration, clearing, port identity and standalone link detection passed",
        flush=True,
    )

    click("settings")
    assert not count("[data-action=set-default], [data-action=saved-default]")
    click("connections")
    assert "Smol is paused" in text() and count("[data-action=saved-default].selected")
    b.shot("connections-saved")
    click("set-default", "direct")
    assert not read()["config"]["enabled"] and b.settings()["value"] == original
    click("saved-default")
    assert not count("[data-action=pc-server], [data-id=app], [data-id=direct]")
    click("choose", saved["selected"])
    assert count("[data-action=saved-default].selected") and not read()["config"]["enabled"]
    click("back")
    click("websites")
    rule("example.org")
    fill("#query", "unmatched")
    click("add")
    fill("#raw", "https://tokyo.example.org:9090")
    fill("#alias", "Tokyo")
    click("review")
    click("back")
    assert b.js("return document.querySelector('#alias').value") == "Tokyo"
    click("review")
    click("save-list")
    assert "Use Tokyo for example.org" in text(".newChoice")
    assert not read()["config"]["rules"] and not count("[data-action=pc-server]")
    b.shot("use-for-site")
    click("back")
    assert not read()["config"]["rules"] and read()["config"]["selected"] == saved["selected"]
    rule("example.org")
    click("add")
    fill("#raw", "paris.example.org:8123")
    fill("#alias", "Paris")
    click("review")
    click("save-list")
    click("choose")
    after = read()["config"]
    assert after["rules"][0]["host"] == "example.org"
    assert after["rules"][0]["id"] == after["proxies"][-1]["id"]
    assert after["selected"] == saved["selected"] and not after["enabled"]
    fill("#tester", "example.org")
    assert text("#testSummary").count("Paris") == 1
    assert "when Smol resumes" in text("#testSummary")
    click("home")
    power()
    click("inspect")
    assert text().count("proxy.example.org:8001") == 1
    assert "First-choice server" in text() and "Not checked" in text()
    b.shot("inspect")
    # The fixture has no optional testing tool. Go straight to setup, with no confirmation.
    click("recheck")
    b.wait("document.querySelector('#dialog').open && document.querySelector('#cmd')?.value.includes('--checks-only')")
    click("close")
    click("back")
    click("settings")
    click("connections")
    click("set-default", "direct")
    assert not count("dialog[open]") and count("[data-action=undo]")
    assert read()["config"]["rules"] == after["rules"]
    assert count("[data-action=set-default][data-id=direct].selected") == 1
    click("back")
    assert not count("[data-action=set-default]") and count("[data-action=connections]") == 1
    click("back")
    assert "Smol is on" in text("#power") and "skip the proxy" in text(".routeContext")
    assert "Default connection" in text(".routeContext")
    b.shot("direct")
    click("backups")
    assert "Create group" in text() and "Choose a group" not in text()
    click("make-group")
    check_ports("#members")
    click("include")
    click("include")
    browser.check_group_bar(b, True, False)
    assert "Enter a group name" in text("#groupBar")
    b.shot("group-required")
    fill("#groupName", "Private")
    browser.check_group_bar(b, True, True)
    click("save-group")
    group_id = read()["config"]["groups"][0]["id"]
    click("back")
    assert "Private" in text() and not count("[data-action=change]")
    click("use-picked", group_id)
    click("apply", "all")
    click("settings")
    click("websites")
    for host in ("one.example.org", "two.example.org"):
        rule(host)
        click("choose", group_id)
    fill("#tester", "example.org")
    assert text("#testSummary") == "example.org would use Paris."
    b.shot("rule-preview")
    click("remove-site", "one.example.org")
    assert not count("dialog[open]")
    assert not any(rule["host"] == "one.example.org" for rule in read()["config"]["rules"])
    click("undo")
    assert any(rule["host"] == "one.example.org" for rule in read()["config"]["rules"])
    click("home")
    click("library")
    usage = text("[data-action=edit]")
    assert "Default connection" in usage and "Used on 2 sites" in usage
    assert "Use for" in text() and not count("[data-action=edit] [role=switch]")
    fill("#query", "Private")
    b.shot("assigned")
    click("back")
    click("settings")
    click("activity")
    log = text("#screen")
    assert "Website → Browser group" in log and "Default connection → Direct connection" in log
    assert all(value not in log for value in ("example.org", "dummysecret", "Paris", "Private"))
    b.shot("activity")
    click("home")
    power()
    assert b.settings()["value"] == original
    print(
        "Picker return, rule preview, direct route, browser groups, inspection and activity passed",
        flush=True,
    )

    # Reopen at a narrow width with a read-only link and a long, labeled hostname.
    snapshot(home, controls=False)
    click("library")
    click("add")
    host = "long-name-for-a-residential-provider-gateway.example.org"
    fill("#raw", "https://" + host + ":54321")
    fill("#alias", "London")
    click("review")
    click("save-list")
    b.js("""
        const frame = document.createElement('iframe');
        frame.width = '320';
        frame.height = '600';
        frame.src = location.href;
        document.body.replaceChildren(frame);
    """)
    frame = b.req("/element", {"using": "css selector", "value": "iframe"})
    b.req("/frame", {"id": frame})
    b.wait("document.querySelector('#power')")
    click("library")
    assert not count("[data-action=pc-server]:enabled")
    assert count("[data-action=unlock]")
    assert "Watchdog Desktop servers" in text()
    b.shot("narrow-desktop")
    assert b.js("const h = document.querySelector('.shelfTitle'); return h.scrollWidth <= h.clientWidth")
    fill("#query", "54321")
    assert b.js(
        """
        const p = document.querySelector('.endpoint');
        const end = p.lastElementChild.getBoundingClientRect();
        const head = document.querySelector('#head');
        return p.textContent === arguments[0] + ':54321' &&
            p.firstElementChild.scrollWidth > p.firstElementChild.clientWidth &&
            end.right <= p.closest('.cell').getBoundingClientRect().right &&
            head.scrollWidth <= head.clientWidth && document.body.clientWidth <= 320;
    """,
        host,
    )
    b.shot("narrow")
    click("back")
    click("change")
    assert not count("[data-action=pc-fast], [data-action=pc-server]:enabled")
    assert count("[data-action=unlock]")
    b.req("/frame", {"id": None})
    print("Narrow layout, long address and read-only Watchdog Desktop passed", flush=True)


def run(kind):
    with contextlib.ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        home = root / "tester home"
        target = "firefox" if kind == "firefox" else "google-chrome-for-testing"
        for path, data, mode in browser.install.files(home, True, [target]):
            assert path.is_relative_to(home)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(HOST if path.name == "bridge.py" else data)
            path.chmod(mode)
        snapshot(home)
        b = browser.Browser()
        b.launch(stack, kind, home, trust_tls=False)
        review(b, home)


if __name__ == "__main__":
    for kind in sys.argv[1:] or browser.BROWSERS:
        run(kind)
