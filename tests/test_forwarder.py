# SPDX-License-Identifier: MPL-2.0
"""Exercise the built-in proxy against loopback peers without running Xray."""

import asyncio
import base64
import functools
import json
import unittest
from unittest.mock import patch

import onboard
import runtime

LOCAL = "127.0.0.1"
LOGIN = (b"lan", b"secret")
REQUEST = b"CONNECT target.invalid:443 HTTP/1.1\r\n\r\n"
SOCKS_OK = b"\x05\x00\x00\x01" + bytes(6)
HTTP_OK = b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: 2\r\n\r\nOK"


class Forwarding(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.catalog = onboard.catalog()
        self.requests = []
        self.timeout = await self.enterAsyncContext(asyncio.timeout(5))

    async def listen(self, handler):
        server = await self.enterAsyncContext(await asyncio.start_server(handler, LOCAL, 0))
        return server.sockets[0].getsockname()[1]

    async def connect(self, protocol="http", auth=None, upstream="http", handler=None):
        port = await self.listen(handler or self.provider)
        profile = self.catalog["build"](f"{upstream}://user:pass@{LOCAL}:{port}")[1]
        self.proxy = runtime.Forwarder(profile)
        callback = functools.partial(self.proxy.handle, protocol, auth)
        reader, writer = await asyncio.open_connection(LOCAL, await self.listen(callback))
        self.addAsyncCleanup(writer.wait_closed)
        self.addCleanup(writer.close)
        return reader, writer

    async def provider(self, reader, writer):
        try:
            head = await reader.readuntil(b"\r\n\r\n")
            self.requests.append(head)
            if head.startswith(b"CONNECT "):
                writer.write(b"HTTP/1.1 200 OK\r\n\r\n")
                while data := await reader.read(16384):
                    writer.write(data)
                    await writer.drain()
            else:
                self.requests.append(await reader.readexactly(4))
                writer.write(HTTP_OK)
        finally:
            writer.close()

    async def test_connect_auth_and_stream(self):
        reader, writer = await self.connect()
        data = bytes(range(256)) * 1024
        writer.write(REQUEST + data)
        self.assertIn(b"200", await reader.readuntil(b"\r\n\r\n"))
        self.assertEqual(await reader.readexactly(len(data)), data)
        self.assertEqual(self.proxy.stats, dict(uplink=len(data), downlink=len(data)))
        self.assertIn(b"CONNECT target.invalid:443", self.requests[0])
        self.assertIn(b"Proxy-Authorization: Basic dXNlcjpwYXNz", self.requests[0])

    async def test_http_request_one_body_only(self):
        reader, writer = await self.connect(auth=LOGIN)
        writer.write(
            b"POST http://target.invalid/post?q=true HTTP/1.1\r\n"
            b"Host: unrelated.invalid\r\nProxy-Authorization: Basic "
            + base64.b64encode(b"lan:secret")
            + b"\r\nContent-Length: 4\r\n\r\ndata"
            + REQUEST
        )
        self.assertEqual(await reader.read(), HTTP_OK)
        head, body = self.requests
        self.assertIn(b"POST http://target.invalid/post?q=true HTTP/1.1", head)
        self.assertIn(b"Host: target.invalid\r\n", head)
        self.assertNotIn(b"unrelated", head)
        self.assertNotIn(base64.b64encode(b"lan:secret"), head)
        self.assertEqual(head.lower().count(b"proxy-authorization:"), 1)
        self.assertEqual(body, b"data")

    async def test_socks_login_to_http_tunnel_ipv6(self):
        reader, writer = await self.connect("socks", LOGIN)
        writer.write(b"\x05\x02\x00\x02\x01\x03lan\x06secret")
        self.assertEqual(await reader.readexactly(4), b"\x05\x02\x01\x00")
        writer.write(b"\x05\x01\x00\x04" + bytes(15) + b"\x01\x01\xbbhello")
        self.assertEqual(await reader.readexactly(15), SOCKS_OK + b"hello")
        self.assertIn(b"CONNECT [::1]:443", self.requests[0])

    async def test_http_via_socks_remote_dns_and_chunked_upload(self):
        async def socks(reader, writer):
            try:
                self.requests.append(await reader.readexactly(3))
                writer.write(b"\x05\x02")
                self.requests.append(await reader.readexactly(11))
                writer.write(b"\x01\x00")
                self.requests.append(await reader.readexactly(21))
                writer.write(SOCKS_OK)
                self.requests.append(await reader.readuntil(b"\r\n\r\n"))
                self.requests.append(await reader.readuntil(b"0\r\n\r\n"))
                writer.write(HTTP_OK)
            finally:
                writer.close()

        reader, writer = await self.connect(upstream="socks5", handler=socks)
        chunks = b"4\r\ndata\r\n0\r\n\r\n"
        writer.write(
            b"PUT http://target.invalid/x HTTP/1.1\r\nProxy-Authorization: Basic private\r\n"
            b"Transfer-Encoding: chunked\r\n\r\n" + chunks
        )
        self.assertEqual(await reader.read(), HTTP_OK)
        hello, creds, target, head, body = self.requests
        self.assertEqual(hello, b"\x05\x01\x02")
        self.assertEqual(creds, b"\x01\x04user\x04pass")
        self.assertEqual(target, b"\x05\x01\x00\x03\x0etarget.invalid\x00P")
        self.assertTrue(head.startswith(b"PUT /x HTTP/1.1\r\n"))
        self.assertNotIn(b"proxy-authorization", head.lower())
        self.assertEqual(body, chunks)

    async def test_auth_required_and_udp_rejected(self):
        for protocol, auth, request, response in (
            ("http", LOGIN, REQUEST, b"HTTP/1.1 407"),
            ("socks", LOGIN, b"\x05\x01\x00", b"\x05\xff"),
            ("socks", LOGIN, b"\x05\x01\x02\x01\x03lan\x03bad", b"\x05\x02\x01\x01"),
            ("socks", None, b"\x05\x01\x00\x05\x03\x00", b"\x05\x00\x05\x07"),
        ):
            reader, writer = await self.connect(protocol, auth)
            writer.write(request)
            self.assertTrue((await reader.read()).startswith(response))
        self.assertFalse(self.requests)

    async def test_failed_proxy_does_not_connect_directly(self):
        async def refuse(reader, writer):
            await reader.readuntil(b"\r\n\r\n")
            writer.write(b"HTTP/1.1 403 Forbidden\r\n\r\n")
            writer.close()

        port = await self.listen(self.provider)
        reader, writer = await self.connect(handler=refuse)
        with patch("asyncio.open_connection", wraps=asyncio.open_connection) as opened:
            writer.write(f"CONNECT {LOCAL}:{port} HTTP/1.1\r\n\r\n".encode())
            self.assertIn(b"502", await reader.read())
            opened.assert_awaited_once()
            self.assertNotEqual(opened.await_args.args[1], port)

    async def test_local_traffic_counters(self):
        reader, writer = await self.connect("dokodemo-door")
        self.proxy.stats.update(uplink=19, downlink=71)
        writer.write(b"GET /debug/vars HTTP/1.1\r\n\r\n")
        await reader.readuntil(b"\r\n\r\n")
        data = json.loads(await reader.read())
        self.assertEqual(data, {"stats": {"outbound": {"proxy": {"uplink": 19, "downlink": 71}}}})
        self.assertFalse(self.requests)
