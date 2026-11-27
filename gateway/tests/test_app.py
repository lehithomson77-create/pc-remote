import asyncio
import base64
import json
import os
import struct

import pytest

from pcremote_gateway import auth, websocket
from pcremote_gateway.app import Gateway

PASSWORD = "letmein123"


def make_cfg(vnc_port):
    return {
        "password_hash": auth.hash_password(PASSWORD),
        "pc_ip": "127.0.0.1",
        "pc_mac": "aa:bb:cc:dd:ee:ff",
        "vnc_password": "vncpw",
        "helper_secret": "hs",
        "session_secret": "ss",
        "vnc_port": vnc_port,
        "helper_port": 1,
        "listen_host": "127.0.0.1",
        "listen_port": 0,
        "wol_broadcast": "255.255.255.255",
        "shortcuts": [{"id": "lock", "label": "Lock", "confirm": False}],
    }


async def raw(port, data: bytes) -> bytes:
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(data)
    await w.drain()
    out = await asyncio.wait_for(r.read(), 5)
    w.close()
    return out


async def request(port, method, path, body=None, cookie=None, headers=None):
    hdrs = {"Host": f"127.0.0.1:{port}", "Connection": "close"}
    payload = b""
    if body is not None:
        payload = json.dumps(body).encode()
        hdrs["Content-Type"] = "application/json"
    hdrs["Content-Length"] = str(len(payload))
    if cookie:
        hdrs["Cookie"] = cookie
    hdrs.update(headers or {})
    head = f"{method} {path} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in hdrs.items()) + "\r\n"
    resp = await raw(port, head.encode() + payload)
    head_part, _, body_part = resp.partition(b"\r\n\r\n")
    lines = head_part.decode().split("\r\n")
    status = int(lines[0].split()[1])
    rh = {}
    for line in lines[1:]:
        k, _, v = line.partition(":")
        rh.setdefault(k.strip().lower(), []).append(v.strip())
    return status, rh, body_part


class Env:
    def __init__(self, tmp_path):
        self.tmp_path = tmp_path
        self.woken = []
        self.ran = []

    async def __aenter__(self):
        # Fake VNC server: echoes bytes back.
        async def echo(r, w):
            try:
                while data := await r.read(65536):
                    w.write(data)
                    await w.drain()
            finally:
                w.close()

        self.vnc = await asyncio.start_server(echo, "127.0.0.1", 0)
        vnc_port = self.vnc.sockets[0].getsockname()[1]
        static = self.tmp_path / "static"
        static.mkdir()
        (static / "index.html").write_text("<h1>PC Remote</h1>")
        (static / "app.js").write_text("console.log(1)")
        (self.tmp_path / "secret.txt").write_text("nope")

        async def runner(cfg, sid):
            self.ran.append(sid)
            return True, "done"

        self.gw = Gateway(make_cfg(vnc_port), str(static), wake=lambda mac, bc: self.woken.append(mac),
                          shortcut_runner=runner)
        self.server = await self.gw.start("127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *a):
        self.server.close()
        self.vnc.close()

    async def login(self):
        status, h, _ = await request(self.port, "POST", "/api/login", {"password": PASSWORD})
        assert status == 200
        return h["set-cookie"][0].split(";")[0]


def run(coro):
    return asyncio.run(coro)


def test_login_wrong_then_lockout(tmp_path):
    async def go():
        async with Env(tmp_path) as e:
            for _ in range(5):
                s, _, _ = await request(e.port, "POST", "/api/login", {"password": "nope"})
                assert s == 401
            s, _, body = await request(e.port, "POST", "/api/login", {"password": PASSWORD})
            assert s == 429
            assert "Try again" in json.loads(body)["error"]
    run(go())


def test_login_sets_secure_cookie(tmp_path):
    async def go():
        async with Env(tmp_path) as e:
            s, h, _ = await request(e.port, "POST", "/api/login", {"password": PASSWORD})
            assert s == 200
            c = h["set-cookie"][0]
            assert c.startswith("pcr_session=")
            for flag in ("HttpOnly", "Secure", "SameSite=Strict", "Max-Age=2592000"):
                assert flag in c
    run(go())


def test_login_requires_json(tmp_path):
    async def go():
        async with Env(tmp_path) as e:
            s, _, _ = await request(e.port, "POST", "/api/login", None,
                                    headers={"Content-Type": "application/x-www-form-urlencoded"})
            assert s == 415
    run(go())


def test_cross_origin_post_rejected(tmp_path):
    async def go():
        async with Env(tmp_path) as e:
            s, _, _ = await request(e.port, "POST", "/api/login", {"password": PASSWORD},
                                    headers={"Origin": "https://evil.example"})
            assert s == 403
    run(go())


def test_status_requires_login(tmp_path):
    async def go():
        async with Env(tmp_path) as e:
            s, _, _ = await request(e.port, "GET", "/api/status")
            assert s == 401
            s, _, _ = await request(e.port, "GET", "/api/status", cookie="pcr_session=123.bad")
            assert s == 401
    run(go())


def test_status_session_wake_shortcut(tmp_path):
    async def go():
        async with Env(tmp_path) as e:
            c = await e.login()
            s, _, body = await request(e.port, "GET", "/api/status", cookie=c)
            data = json.loads(body)
            assert s == 200 and data["pc_on"] is True
            assert data["shortcuts"][0]["id"] == "lock"
            s, _, body = await request(e.port, "GET", "/api/session", cookie=c)
            assert json.loads(body)["vnc_password"] == "vncpw"
            s, _, _ = await request(e.port, "POST", "/api/wake", {}, cookie=c)
            assert s == 200 and e.woken == ["aa:bb:cc:dd:ee:ff"]
            s, _, _ = await request(e.port, "POST", "/api/shortcut", {"id": "lock"}, cookie=c)
            assert s == 200 and e.ran == ["lock"]
            s, _, _ = await request(e.port, "POST", "/api/shortcut", {"id": "rm -rf"}, cookie=c)
            assert s == 404
    run(go())


def test_status_pc_off(tmp_path):
    async def go():
        async with Env(tmp_path) as e:
            c = await e.login()
            e.vnc.close()
            await e.vnc.wait_closed()
            s, _, body = await request(e.port, "GET", "/api/status", cookie=c)
            assert json.loads(body)["pc_on"] is False
    run(go())


def test_logout_clears_cookie(tmp_path):
    async def go():
        async with Env(tmp_path) as e:
            c = await e.login()
            s, h, _ = await request(e.port, "POST", "/api/logout", {}, cookie=c)
            assert s == 200 and "Max-Age=0" in h["set-cookie"][0]
    run(go())


def test_static_and_traversal(tmp_path):
    async def go():
        async with Env(tmp_path) as e:
            s, _, body = await request(e.port, "GET", "/")
            assert s == 200 and b"PC Remote" in body
            s, h, _ = await request(e.port, "GET", "/static/app.js")
            assert s == 200 and "javascript" in h["content-type"][0]
            s, _, _ = await request(e.port, "GET", "/static/../secret.txt")
            assert s == 404
            s, _, _ = await request(e.port, "GET", "/static/%2e%2e/secret.txt")
            assert s == 404
            s, _, _ = await request(e.port, "GET", "/nothing")
            assert s == 404
    run(go())


def test_malformed_and_oversized(tmp_path):
    async def go():
        async with Env(tmp_path) as e:
            out = await raw(e.port, b"garbage\r\n\r\n")
            assert out.startswith(b"HTTP/1.1 400")
            out = await raw(e.port, b"POST /api/login HTTP/1.1\r\nContent-Length: 999999\r\n\r\n")
            assert out.startswith(b"HTTP/1.1 413")
            out = await raw(e.port, b"POST /api/login HTTP/1.1\r\nContent-Length: abc\r\n\r\n")
            assert out.startswith(b"HTTP/1.1 400")
            # server still alive
            s, _, _ = await request(e.port, "GET", "/")
            assert s == 200
    run(go())


async def ws_connect(port, cookie, origin=None):
    r, w = await asyncio.open_connection("127.0.0.1", port)
    key = base64.b64encode(os.urandom(16)).decode()
    hdr = (f"GET /websockify HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
           f"Sec-WebSocket-Protocol: binary\r\n")
    if cookie:
        hdr += f"Cookie: {cookie}\r\n"
    if origin:
        hdr += f"Origin: {origin}\r\n"
    w.write((hdr + "\r\n").encode())
    await w.drain()
    head = await asyncio.wait_for(r.readuntil(b"\r\n\r\n"), 5)
    return r, w, head.decode(), key


def test_websocket_proxy_echo(tmp_path):
    async def go():
        async with Env(tmp_path) as e:
            c = await e.login()
            r, w, head, key = await ws_connect(e.port, c, origin=f"http://127.0.0.1:{e.port}")
            assert head.startswith("HTTP/1.1 101")
            assert websocket.accept_key(key) in head
            assert "Sec-WebSocket-Protocol: binary" in head
            w.write(websocket.encode_frame(websocket.OP_BINARY, b"hello vnc", mask=True))
            await w.drain()
            _, op, payload = await asyncio.wait_for(websocket.read_frame(r), 5)
            assert op == websocket.OP_BINARY and payload == b"hello vnc"
            # ping -> pong
            w.write(websocket.encode_frame(websocket.OP_PING, b"p", mask=True))
            await w.drain()
            _, op, payload = await asyncio.wait_for(websocket.read_frame(r), 5)
            assert op == websocket.OP_PONG and payload == b"p"
            # big frame (>65535, 64-bit length)
            big = os.urandom(70000)
            w.write(websocket.encode_frame(websocket.OP_BINARY, big, mask=True))
            await w.drain()
            got = b""
            while len(got) < len(big):
                _, op, payload = await asyncio.wait_for(websocket.read_frame(r), 5)
                got += payload
            assert got == big
            w.close()
    run(go())


def test_websocket_requires_login_and_origin(tmp_path):
    async def go():
        async with Env(tmp_path) as e:
            _, w, head, _ = await ws_connect(e.port, None)
            assert head.startswith("HTTP/1.1 401")
            w.close()
            c = await e.login()
            _, w, head, _ = await ws_connect(e.port, c, origin="https://evil.example")
            assert head.startswith("HTTP/1.1 403")
            w.close()
    run(go())


def test_websocket_pc_off_closes(tmp_path):
    async def go():
        async with Env(tmp_path) as e:
            c = await e.login()
            e.vnc.close()
            await e.vnc.wait_closed()
            r, w, head, _ = await ws_connect(e.port, c)
            assert head.startswith("HTTP/1.1 101")
            _, op, payload = await asyncio.wait_for(websocket.read_frame(r), 5)
            assert op == websocket.OP_CLOSE
            assert struct.unpack("!H", payload[:2])[0] == 1011
            w.close()
    run(go())
