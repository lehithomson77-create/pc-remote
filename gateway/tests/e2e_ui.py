"""Browser check of the web UI with a stub noVNC. Run: python3 gateway/tests/e2e_ui.py
Not collected by pytest (needs Playwright + Chromium)."""
import asyncio
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from playwright.async_api import async_playwright  # noqa: E402

from pcremote_gateway import auth  # noqa: E402
from pcremote_gateway.app import Gateway  # noqa: E402

STATIC = os.path.join(os.path.dirname(__file__), "..", "static")
STUB_RFB = """
export default class RFB extends EventTarget {
  constructor(target, url, opts) {
    super();
    this.ws = new WebSocket(url, opts.wsProtocols);
    this.ws.binaryType = "arraybuffer";
    const c = document.createElement("canvas"); c.width = 800; c.height = 450;
    c.style.cssText = "width:100%;height:100%;background:#235";
    target.appendChild(c);
    window.__creds = opts.credentials;
    this.ws.onopen = () => this.dispatchEvent(new CustomEvent("connect"));
    this.ws.onclose = (e) => this.dispatchEvent(new CustomEvent("disconnect", {detail: {clean: e.wasClean}}));
  }
  sendKey(sym, code, down) { this.ws.send(new TextEncoder().encode("K" + sym.toString(16) + (down === false ? "u" : "") + ";")); }
  sendCtrlAltDel() { this.ws.send(new TextEncoder().encode("CAD;")); }
  disconnect() { this.ws.close(); }
}
"""
STUB_KEYSYM = "export default { lookup(u) { return u; } };"


async def main():
    tmp = tempfile.mkdtemp()
    static = os.path.join(tmp, "static")
    shutil.copytree(STATIC, static)
    os.makedirs(os.path.join(static, "novnc/core/input"))
    open(os.path.join(static, "novnc/core/rfb.js"), "w").write(STUB_RFB)
    open(os.path.join(static, "novnc/core/input/keysymdef.js"), "w").write(STUB_KEYSYM)

    received = bytearray()

    async def vnc(r, w):
        while data := await r.read(65536):
            received.extend(data)

    s = __import__("socket").socket()
    s.bind(("127.0.0.1", 0))
    vnc_port = s.getsockname()[1]
    s.close()
    vnc_server = {}

    def wake(mac, bc):
        async def start():
            vnc_server["s"] = await asyncio.start_server(vnc, "127.0.0.1", vnc_port)
        asyncio.get_running_loop().create_task(start())

    ran = []

    async def runner(cfg, sid):
        ran.append(sid)
        return True, f"{sid} sent"

    cfg = {"password_hash": auth.hash_password("pw12345"), "pc_ip": "127.0.0.1", "pc_mac": "aa:bb:cc:dd:ee:ff",
           "vnc_password": "vncpw", "helper_secret": "h", "session_secret": "s", "vnc_port": vnc_port,
           "helper_port": 1, "shortcuts": [{"id": "lock", "label": "Lock", "confirm": False},
                                           {"id": "shutdown", "label": "Shut down", "confirm": True}]}
    gw = Gateway(cfg, static, wake=wake, shortcut_runner=runner)
    server = await gw.start("127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    base = f"http://localhost:{port}/"

    async with async_playwright() as p:
        browser = await p.chromium.launch()
        ctx = await browser.new_context(**p.devices["iPhone 13"])
        page = await ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(base)
        await page.wait_for_selector("#login:not([hidden])")
        await page.screenshot(path="/home/claude/ui-1-login.png")
        await page.fill("#password", "wrong")
        await page.tap("#login button")
        await page.wait_for_function("document.getElementById('login-error').textContent.includes('Wrong')")
        await page.fill("#password", "pw12345")
        await page.tap("#login button")
        await page.wait_for_selector("#wake-btn:not([hidden])")
        assert "off" in await page.text_content("#status-title")
        await page.screenshot(path="/home/claude/ui-2-off.png")
        await page.tap("#wake-btn")
        await page.wait_for_selector("#remote:not([hidden])", timeout=15000)
        await page.wait_for_function("window.__creds && window.__creds.password === 'vncpw'")
        await page.wait_for_timeout(500)
        await page.tap('[data-act="esc"]')
        await page.tap('[data-act="keyboard"]')
        await page.keyboard.type("hi")
        await page.keyboard.press("Backspace")
        await page.keyboard.press("Enter")
        await page.tap('[data-act="cad"]')
        await page.wait_for_timeout(500)
        got = received.decode()
        print("VNC received:", got)
        for expect in ("Kff1b;", "K68;", "K69;", "Kff08;", "Kff0d;", "CAD;"):
            assert expect in got, expect
        await page.tap('[data-act="shortcuts"]')
        await page.wait_for_selector("#sheet:not([hidden])")
        await page.screenshot(path="/home/claude/ui-3-shortcuts.png")
        await page.tap("#sheet-items button >> text=Lock")
        await page.wait_for_function("document.getElementById('toast').textContent.includes('lock sent')")
        await page.tap('[data-act="shortcuts"]')
        await page.tap("#sheet-items button >> text=Shut down")
        await page.wait_for_selector("#sheet-title >> text=Shut down?")
        await page.tap("#sheet-items button.danger")
        await page.wait_for_timeout(500)
        assert ran == ["lock", "shutdown"], ran
        await page.screenshot(path="/home/claude/ui-4-remote.png")
        await page.tap('[data-act="menu"]')
        await page.tap("#sheet-items button >> text=Log out")
        await page.wait_for_selector("#login:not([hidden])")
        assert not errors, errors
        await browser.close()
    server.close()
    print("E2E OK")


asyncio.run(main())
