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
import zipfile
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

    def shot(self, name):
        sizes = self.js(
            "return [document.body.scrollWidth, document.body.clientWidth, document.body.scrollHeight]"
        )
        assert sizes[0] <= sizes[1], (name, sizes)
        if sizes[2] > 596:
            print("Scroll height", name, sizes[2], flush=True)
        body = self.req("/element", {"using": "css selector", "value": "body"})
        shot = self.req("/element/" + next(iter(body.values())) + "/screenshot")
        (TEST / (self.kind + "-" + name + ".png")).write_bytes(base64.b64decode(shot))

    def launch(self, stack, kind, home):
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
        assert self.js("return document.querySelector('h1').textContent") == "Watchdog smol"
        assert (
            self.js("return (globalThis.browser||chrome).runtime.getManifest().name")
            == "Watchdog Smol – Proxy Manager"
        )
        assert self.js("""
            const title = document.querySelector('h1'), tag = title.querySelector('span');
            const style = getComputedStyle(tag);
            return parseFloat(style.fontSize) < parseFloat(getComputedStyle(title).fontSize)
                && style.verticalAlign === 'super' && style.color === 'rgb(255, 178, 88)'
                && document.body.scrollWidth <= document.body.clientWidth;
        """)

    def settings(self):
        return self.js(
            "const done=arguments[0]; (globalThis.browser||chrome).proxy.settings.get({}).then(done,e=>done({err:e.message}));",
            async_=True,
        )


def companion(b):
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
    b.wait(
        "document.getElementById('enabled').disabled===false && document.querySelector('#server').textContent.includes('Portugal')"
    )
    assert b.js("return document.getElementById('status').textContent") == "Browser proxy off"
    b.shot("off")
    b.js("document.getElementById('help').click()")
    assert b.js(
        "return document.querySelector('#guide').open && document.querySelector('#tips').innerText.includes('every app')"
    )
    b.shot("help")
    b.js("document.getElementById('gotIt').click()")
    b.call(dict(cmd="rule", how="only", host="test.wd.invalid"))
    b.js("document.getElementById('enabled').click(); document.getElementById('accept').click()")
    b.wait("!document.querySelector('main').inert")
    on = b.call(dict(cmd="read"))
    time.sleep(0.45)
    b.shot("companion")
    assert on.get("level") == "controlled_by_this_extension", on.get("error")
    # The disposable provider redirects to the HTTPS fixture. Nothing is listening
    # directly at this destination port. Only the Watchdog path can return Success.
    b.go(f"https://test.wd.invalid:{available()}/success")
    assert b.js("return document.body.innerText.trim()") == "Success"
    b.go(b.url)
    b.wait("document.getElementById('server').textContent.includes('Portugal')")
    b.js("document.getElementById('servers').click()")
    b.wait("document.querySelectorAll('#entries button').length===3")
    b.shot("servers")
    b.js("document.querySelector('#entries button:enabled').click()")
    assert b.js("return document.getElementById('prompt').open")
    b.js("document.getElementById('cancel').click();document.getElementById('back').click()")
    assert b.call(dict(cmd="read"))["live"]["selected"]["id"] == on["live"]["selected"]["id"]
    for wanted in [False, True]:
        b.js("document.getElementById('auto').click()")
        assert b.js("return document.getElementById('prompt').open")
        b.js("document.getElementById('accept').click()")
        b.wait("!document.querySelector('main').inert")
        assert b.call(dict(cmd="read"))["live"]["auto"] is wanted
    b.js("document.getElementById('hop').click()")
    assert b.js("return document.querySelector('#country').options[0].text") == "Any country"
    b.js("const s=document.querySelector('#strategy');s.value='fast';s.onchange()")
    assert "192 MiB" in b.js("return document.querySelector('#cost').textContent")
    b.shot("hop")
    b.js(
        "const s=document.querySelector('#strategy');s.value='first';s.onchange();document.getElementById('hopForm').requestSubmit()"
    )
    assert b.js("return document.getElementById('prompt').open")
    assert "every app" in b.js("return document.querySelector('#detail').textContent")
    b.shot("confirm")
    b.js("document.getElementById('accept').click()")
    b.wait("!document.querySelector('main').inert", 40)
    assert b.call(dict(cmd="read"))["live"]["selected"]["id"] != on["live"]["selected"]["id"], b.js(
        "return document.getElementById('notice').textContent"
    )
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
        b.js("document.getElementById('launch').click()")
        b.wait("!document.querySelector('main').inert")
        subprocess.run(
            ["gdbus", "wait", "--session", "--timeout", "8", "io.github.spacekestrel.Watchdog.Gui"],
            check=True,
            timeout=10,
        )
        print("Watchdog GUI registered on the private test bus", flush=True)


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

    def click(key):
        b.js("document.getElementById(arguments[0]).click()", key)
        b.wait("!document.querySelector('main').inert")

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
        b.wait('document.querySelector("#mode").textContent==="Standalone"')

    original = b.settings()
    b.call(dict(cmd="scope", value="all"))
    b.go(b.url)
    b.wait("!document.getElementById('choose').hidden")
    assert b.call(dict(cmd="enable", on=True))["error"] == "no_bridge"
    assert b.settings()["value"] == original["value"]
    b.shot("choose")
    click("companion")
    b.wait("!document.getElementById('setup').hidden")
    assert (
        b.js("return document.getElementById('command').textContent")
        == "python3 -IB native/install.py"
    )
    b.shot("setup")
    click("allowControl")
    assert b.js("return document.getElementById('command').textContent.endsWith('--allow-control')")
    click("retry")
    b.wait("!document.getElementById('setupResult').hidden")
    click("back")
    click("standalone")
    b.wait("document.getElementById('mode').textContent==='Standalone'")
    b.wait("!document.getElementById('import').hidden")
    b.shot("import")
    assert b.js("return !document.querySelector('#pasteFormats').open")
    b.js("document.querySelector('#pasteFormats summary').click()")
    assert b.js("return document.querySelector('#pasteFormats').open")
    b.shot("formats")
    b.js("document.querySelector('#pasteFormats summary').click()")
    b.js(
        "document.querySelector('#addresses').value='example.org:8080\\nbad';document.querySelector('#addForm').requestSubmit()"
    )
    b.wait("document.querySelector('#addError').textContent.includes('Line 2')")
    b.shot("fix-address")
    assert not b.call(dict(cmd="read"))["config"]["proxies"]
    b.js(
        "document.querySelector('#addresses').value='socks5://example:dummysecret@proxy.example.org:1080';document.querySelector('#addForm').requestSubmit()"
    )
    assert b.js(
        "return document.querySelector('#addError').textContent.includes('Companion')&&!document.body.innerText.includes('dummysecret')"
    )
    b.js("document.querySelector('#addError button').click()")
    assert b.js(
        "return document.querySelector('#guide').open && document.querySelector('#tips').textContent.includes('Standalone')"
    )
    click("gotIt")
    click("fileMode")
    b.shot("file")
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "list.txt"
        path.write_text("https://proxy.example.org:8080")
        field = b.req("/element", {"using": "css selector", "value": "#file"})
        b.req(
            "/element/" + next(iter(field.values())) + "/value",
            {"text": str(path), "value": list(str(path))},
        )
        b.wait("document.querySelector('#fileCaption').textContent.includes('TXT loaded')")
        click("previewProxies")
        assert b.js("return document.querySelector('#previewRows').textContent.includes('HTTPS')")
        click("back")
    click("manualMode")
    b.shot("manual")
    b.js(
        "for(const [id,value] of Object.entries({proxyHost:'gateway.example.org',proxyPort:'8080',proxyUser:'fixtureuser',proxyPass:'fakepass'}))document.getElementById(id).value=value"
    )
    click("residential")
    click("previewProxies")
    b.shot("residential")
    assert b.js(
        "return document.getElementById('testAll').hidden&&!document.body.innerText.includes('fakepass')&&!document.body.innerText.includes('fixtureuser')"
    )
    b.js("document.querySelector('.testOne').click()")
    click("cancel")
    assert b.js("return document.getElementById('testGuide').hidden")
    click("editImport")
    click("residential")
    click("pasteMode")
    b.js(
        """
    let data=new DataTransfer();
    data.items.add(new File([arguments[0]],'list.csv',{type:'text/csv'}));
    document.getElementById('addresses').dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:data}))
    """,
        "port,host,type,username,password\n8000,gateway.example.org,https,fixtureuser,fakepass\n8080,backup.example.org,http,,\n1080,socks.example.org,socks5,,",
    )
    b.wait("document.querySelector('#fileCaption').textContent.includes('CSV loaded')")
    click("previewProxies")
    assert b.js(
        "return document.querySelectorAll('.testOne').length===3&&!document.body.innerText.includes('fakepass')&&!document.body.innerText.includes('fixtureuser')"
    )
    b.shot("preview")
    click("testAll")
    b.shot("confirm-test")
    click("accept")
    b.wait("!document.querySelector('#testGuide').hidden")
    assert not b.call(dict(cmd="read"))["config"]["proxies"]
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
    click("pasteMode")
    b.js(
        "document.querySelector('#addresses').value=arguments[0];document.querySelector('#addForm').requestSubmit()",
        f"127.0.0.1:{fixture.server_port}:sample:abc:123",
    )
    assert not fixture.seen
    b.js("document.querySelector('.testOne').click()")
    click("accept")
    b.wait("document.querySelector('#result0').textContent.includes('Check login')")
    assert fixture.seen == ["Basic " + base64.b64encode(b"sample:abc:123").decode()]
    assert b.settings()["value"] == original["value"]
    subprocess.run([*install_cmd, "--remove"], cwd=home, env=env, check=True)
    click("back")
    click("pasteMode")
    b.js(
        "document.querySelector('#addresses').value=arguments[0];document.querySelector('#addForm').requestSubmit()",
        f"127.0.0.1:{one}#Orchid",
    )
    click("saveProxies")
    b.wait(
        "!document.getElementById('home').hidden && document.getElementById('server').textContent==='Orchid'"
    )
    assert not b.js("return document.getElementById('enabled').checked")
    assert b.js("return document.getElementById('routing').classList.contains('ready')")
    b.shot("saved")
    click("hop")
    b.js(
        "document.querySelector('#addresses').value=arguments[0];document.querySelector('#addForm').requestSubmit()",
        f"http://127.0.0.1:{two}#Violet\nsocks5://127.0.0.1:{socks}#Lagoon\n127.0.0.1:{dead}#Unreachable\nhttps://127.0.0.1:{secure}#Lemon",
    )
    click("saveProxies")
    b.wait("document.querySelectorAll('.pick').length===5")
    b.shot("standalone-servers")
    click("back")
    assert (
        b.call(dict(cmd="add", text="http://user:pass@bad.example:8888", protocol="http"))["error"]
        == "credentials"
    )
    click("sites")
    b.js(
        "const scope=document.querySelector('#scope');scope.value='listed';scope.dispatchEvent(new Event('change'))"
    )
    b.wait("!document.querySelector('main').inert")
    assert b.call(dict(cmd="read"))["config"]["scope"] == "listed"
    click("back")
    click("enabled")
    b.wait("!document.getElementById('rules').hidden")
    assert not b.call(dict(cmd="read"))["config"]["enabled"]
    b.js(
        "document.getElementById('domain').value='https://test.wd.invalid/path?query';document.getElementById('ruleForm').requestSubmit()"
    )
    b.wait("document.querySelector('#domains').textContent.includes('test.wd.invalid')")
    assert b.js("return document.querySelector('#domain').value") == "test.wd.invalid"
    assert b.js(
        "return document.querySelector('#rulePreview').textContent.includes('Would use proxy')"
    )
    b.shot("rules")
    click("back")
    click("enabled")
    click("accept")
    b.wait("document.querySelector('#enabled').checked")
    b.shot("standalone")
    click("sites")
    b.js(
        "document.querySelector('#domain').value='test.wd.invalid';document.querySelector('button[value=never]').click()"
    )
    assert b.js("return document.querySelector('#prompt').open")
    click("cancel")
    assert b.call(dict(cmd="read"))["config"]["rules"][0]["proxy"]
    click("back")
    assert b.call(dict(cmd="mode", value="companion"))["error"] == "active"
    awaitState = b.call(dict(cmd="read"))
    ids = [p["id"] for p in awaitState["config"]["proxies"]]
    assert b.call(dict(cmd="remove", id=ids[0]))["error"] == "in_use"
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
    b.go("about:blank")
    b.go(b.url + "#import")
    b.wait("!document.getElementById('import').hidden")
    click("residential")
    b.js(
        "document.querySelector('#addresses').value=arguments[0];document.querySelector('#addForm').requestSubmit()",
        f"127.0.0.1:{fixture.server_port}:sample:abc:123",
    )
    granted = bool(os.environ.get("WD_TEST_LOGIN"))
    if granted:
        click("autoLogin")
    save = b.req("/element", {"using": "css selector", "value": "#saveProxies"})
    b.req("/element/" + next(iter(save.values())) + "/click", {})
    b.wait("document.querySelectorAll('.pick').length===6")
    result = b.call({"cmd": "read"})
    assert "abc:123" not in json.dumps(result)
    last = result["config"]["proxies"][-1]
    assert last["metered"] and last["login"] and (last["id"] in result["signedIn"]) == granted
    assert not b.js("return document.getElementById('addresses').value")
    b.js("document.querySelectorAll('.pick')[5].click()")
    b.wait("!document.querySelector('main').inert")
    click("enabled")
    assert "charge" in b.js("return document.querySelector('#detail').textContent")
    click("cancel")
    if granted:
        assert b.call(dict(cmd="enable", on=True))["config"]["enabled"]
        check("test", "AUTH")
        b.call(dict(cmd="enable", on=False))
        click("servers")
        b.js("document.querySelector('.signin').click()")
        click("accept")
        assert not b.call({"cmd": "read"})["signedIn"]
    else:
        click("servers")
        b.js("document.querySelector('.signin').click()")
        b.shot("session")
        click("sessionCancel")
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
                companion(b)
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
        if os.environ.get("WD_TEST_LOGIN"):
            # Separate test-only copy with the optional host permission pre-granted.
            # The normal suite always uses the unmodified, optional-permission builds.
            import shutil

            src, OUT = OUT, Path(work) / "login-test"
            for kind in BROWSERS:
                shutil.copytree(src / kind, OUT / kind)
                manifest = OUT / kind / "manifest.json"
                m = json.loads(manifest.read_text())
                m["host_permissions"] = m.pop("optional_host_permissions")
                manifest.write_text(json.dumps(m))
            with zipfile.ZipFile(OUT / "watchdog-smol-firefox.zip", "w") as archive:
                for file in (OUT / "firefox").iterdir():
                    archive.write(file, file.name)
        local.run(
            Path(work), Path(os.environ["WD_XRAY"]).resolve(), dashboard=exercise, native=True
        )
