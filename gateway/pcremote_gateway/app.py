"""The gateway: login, status, wake, shortcuts, static files and the VNC WebSocket proxy."""
import asyncio
import logging
import mimetypes
import os
import time
from urllib.parse import urlsplit

from . import auth, websocket
from .httpserver import HTTPError, build_response, json_response, read_request
from .shortcuts import run_shortcut
from .status import is_pc_on
from .wol import send_wol

log = logging.getLogger("pcremote")
COOKIE = "pcr_session"
SESSION_DAYS = 30

mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("image/svg+xml", ".svg")


class Gateway:
    def __init__(self, cfg: dict, static_dir: str, clock=time.time, wake=send_wol,
                 shortcut_runner=run_shortcut, limiter=None):
        self.cfg = cfg
        self.static_dir = os.path.realpath(static_dir)
        self.clock = clock
        self.wake = wake
        self.shortcut_runner = shortcut_runner
        self.limiter = limiter or auth.LoginLimiter()
        self.shortcut_ids = {s["id"] for s in cfg["shortcuts"]}

    async def start(self, host: str, port: int):
        return await asyncio.start_server(self.handle, host, port)

    # ---- connection loop -------------------------------------------------
    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        try:
            while True:
                try:
                    req = await read_request(reader)
                except HTTPError as e:
                    writer.write(json_response(e.status, {"error": e.message}))
                    await writer.drain()
                    return
                if req is None:
                    return
                if req.path == "/websockify":
                    await self.handle_websocket(req, reader, writer)
                    return
                try:
                    resp = await self.route(req)
                except HTTPError as e:
                    resp = (e.status, {"error": e.message}, [])
                if isinstance(resp, bytes):
                    out = resp  # prebuilt (static file); ends connection
                    writer.write(out)
                    await writer.drain()
                    if not req.keep_alive:
                        return
                    continue
                status, data, headers = resp
                writer.write(json_response(status, data, headers, keep_alive=req.keep_alive))
                await writer.drain()
                if not req.keep_alive:
                    return
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        except Exception:  # never let one bad connection kill the server
            log.exception("error handling connection")
        finally:
            writer.close()

    # ---- helpers ---------------------------------------------------------
    def logged_in(self, req) -> bool:
        return auth.check_session(self.cfg["session_secret"], req.cookies.get(COOKIE, ""), self.clock())

    def require_login(self, req):
        if not self.logged_in(req):
            raise HTTPError(401, "Please log in")

    def origin_ok(self, req) -> bool:
        origin = req.headers.get("origin")
        if not origin:
            return True
        netloc = urlsplit(origin).netloc.lower()
        allowed = {req.headers.get("host", "").lower(), req.headers.get("x-forwarded-host", "").lower(),
                   (self.cfg.get("public_host") or "").lower()}
        allowed.discard("")
        if netloc in allowed:
            return True
        log.warning("rejected request from origin %s (allowed: %s)", origin, allowed)
        return False

    def check_post(self, req):
        if not self.origin_ok(req):
            raise HTTPError(403, "Wrong origin")
        if not req.headers.get("content-type", "").startswith("application/json"):
            raise HTTPError(415, "Expected JSON")

    def cookie_header(self, value: str, max_age: int):
        return ("Set-Cookie", f"{COOKIE}={value}; Path=/; Max-Age={max_age}; HttpOnly; Secure; SameSite=Strict")

    # ---- routes ----------------------------------------------------------
    async def route(self, req):
        m, p = req.method, req.path
        if m == "GET" and p in ("/", "/index.html"):
            return self.static_file("index.html", keep_alive=req.keep_alive)
        if m == "GET" and p.startswith("/static/"):
            return self.static_file(p[len("/static/"):], keep_alive=req.keep_alive)
        if p.startswith("/api/"):
            if m == "POST":
                self.check_post(req)
            handler = {
                ("POST", "/api/login"): self.api_login,
                ("POST", "/api/logout"): self.api_logout,
                ("GET", "/api/status"): self.api_status,
                ("GET", "/api/session"): self.api_session,
                ("POST", "/api/wake"): self.api_wake,
                ("POST", "/api/shortcut"): self.api_shortcut,
            }.get((m, p))
            if handler:
                return await handler(req)
        raise HTTPError(404)

    async def api_login(self, req):
        if self.limiter.locked():
            minutes = max(1, round((self.limiter.locked_until - self.limiter.clock()) / 60))
            raise HTTPError(429, f"Too many wrong tries. Try again in {minutes} min.")
        password = str(req.json().get("password", ""))
        ok = await asyncio.to_thread(auth.verify_password, password, self.cfg["password_hash"])
        if not ok:
            self.limiter.record_failure()
            log.warning("failed login")
            raise HTTPError(401, "Wrong password")
        self.limiter.reset()
        token = auth.make_session(self.cfg["session_secret"], self.clock(), SESSION_DAYS)
        return 200, {"ok": True}, [self.cookie_header(token, SESSION_DAYS * 86400)]

    async def api_logout(self, req):
        return 200, {"ok": True}, [self.cookie_header("", 0)]

    async def api_status(self, req):
        self.require_login(req)
        on = await is_pc_on(self.cfg["pc_ip"], self.cfg["vnc_port"], timeout=1.0)
        return 200, {"pc_on": on, "shortcuts": self.cfg["shortcuts"]}, []

    async def api_session(self, req):
        self.require_login(req)
        return 200, {"vnc_password": self.cfg["vnc_password"]}, [("Cache-Control", "no-store")]

    async def api_wake(self, req):
        self.require_login(req)
        try:
            self.wake(self.cfg["pc_mac"], self.cfg.get("wol_broadcast", "255.255.255.255"))
        except (OSError, ValueError) as e:
            log.error("wake failed: %s", e)
            raise HTTPError(500, f"Couldn't send the wake signal: {e}")
        log.info("sent wake-on-lan")
        return 200, {"ok": True}, []

    async def api_shortcut(self, req):
        self.require_login(req)
        sid = req.json().get("id")
        if sid not in self.shortcut_ids:
            raise HTTPError(404, "Unknown shortcut")
        ok, message = await self.shortcut_runner(self.cfg, sid)
        if not ok:
            raise HTTPError(502, message)
        return 200, {"ok": True, "message": message}, []

    def static_file(self, rel: str, keep_alive: bool) -> bytes:
        full = os.path.realpath(os.path.join(self.static_dir, rel))
        if not full.startswith(self.static_dir + os.sep) or not os.path.isfile(full):
            raise HTTPError(404)
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype == "application/json":
            ctype += "; charset=utf-8"
        with open(full, "rb") as f:
            body = f.read()
        return build_response(200, body, ctype, [("Cache-Control", "no-cache")], keep_alive)

    # ---- websocket proxy -------------------------------------------------
    async def handle_websocket(self, req, reader, writer):
        if req.headers.get("upgrade", "").lower() != "websocket" or "sec-websocket-key" not in req.headers:
            writer.write(json_response(400, {"error": "Expected WebSocket"}))
            await writer.drain()
            return
        if not self.logged_in(req):
            writer.write(json_response(401, {"error": "Please log in"}))
            await writer.drain()
            return
        if not self.origin_ok(req):
            writer.write(json_response(403, {"error": "Wrong origin"}))
            await writer.drain()
            return
        lines = ["HTTP/1.1 101 Switching Protocols", "Upgrade: websocket", "Connection: Upgrade",
                 f"Sec-WebSocket-Accept: {websocket.accept_key(req.headers['sec-websocket-key'])}"]
        offered = [p.strip() for p in req.headers.get("sec-websocket-protocol", "").split(",") if p.strip()]
        if offered:
            lines.append(f"Sec-WebSocket-Protocol: {'binary' if 'binary' in offered else offered[0]}")
        writer.write(("\r\n".join(lines) + "\r\n\r\n").encode())
        await writer.drain()

        try:
            pc_r, pc_w = await asyncio.wait_for(
                asyncio.open_connection(self.cfg["pc_ip"], self.cfg["vnc_port"]), 3)
        except (OSError, asyncio.TimeoutError):
            writer.write(websocket.close_frame(1011, "PC is off"))
            await writer.drain()
            return

        async def browser_to_pc():
            while True:
                _, op, payload = await websocket.read_frame(reader)
                if op in (websocket.OP_BINARY, websocket.OP_TEXT, websocket.OP_CONT):
                    pc_w.write(payload)
                    await pc_w.drain()
                elif op == websocket.OP_PING:
                    writer.write(websocket.encode_frame(websocket.OP_PONG, payload))
                    await writer.drain()
                elif op == websocket.OP_CLOSE:
                    writer.write(websocket.encode_frame(websocket.OP_CLOSE, payload[:2]))
                    await writer.drain()
                    return

        async def pc_to_browser():
            while data := await pc_r.read(65536):
                writer.write(websocket.encode_frame(websocket.OP_BINARY, data))
                await writer.drain()
            writer.write(websocket.close_frame(1000, "PC closed the connection"))
            await writer.drain()

        tasks = [asyncio.create_task(browser_to_pc()), asyncio.create_task(pc_to_browser())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            pc_w.close()
