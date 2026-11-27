"""PC Remote helper for Windows: runs shortcut commands sent by the Raspberry Pi.

Only accepts requests from the Pi's IP address with the shared secret, and only
runs the fixed commands below. Run hidden at login with:  pythonw pcremote_helper.py
"""
import hmac
import json
import logging
import os
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "helper_config.json")

COMMANDS = {
    "lock": (["rundll32.exe", "user32.dll,LockWorkStation"], "PC locked"),
    "sleep": (["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], "PC is going to sleep"),
    "restart": (["shutdown", "/r", "/t", "5"], "Restarting in 5 seconds"),
    "shutdown": (["shutdown", "/s", "/t", "5"], "Shutting down in 5 seconds"),
}


def default_runner(argv, cwd):
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if argv[0] != "cmd" else 0
    subprocess.Popen(argv, cwd=cwd, creationflags=flags)


def handle_run(client_ip, secret_header, body, cfg, runner=default_runner):
    """Decide what to do with a /run request. Returns (http_status, json_payload)."""
    if client_ip != cfg["allowed_ip"]:
        return 403, {"error": "Not allowed from this address"}
    if not secret_header or not hmac.compare_digest(str(secret_header), cfg["secret"]):
        return 403, {"error": "Wrong secret"}
    try:
        data = json.loads(body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return 400, {"error": "Invalid JSON"}
    if not isinstance(data, dict):
        return 400, {"error": "Invalid JSON"}
    sid = data.get("id")

    if sid == "minecraft":
        path = cfg.get("minecraft_path") or ""
        if not path:
            return 400, {"error": "Set minecraft_path in helper_config.json on your PC first"}
        if not os.path.isfile(path):
            return 400, {"error": f"Minecraft server file not found: {path}"}
        argv, cwd, message = ["cmd", "/c", "start", "Minecraft Server", path], os.path.dirname(path), \
            "Minecraft server starting"
    elif sid in COMMANDS:
        (argv, message), cwd = COMMANDS[sid], None
    else:
        return 404, {"error": "Unknown shortcut"}

    try:
        runner(list(argv), cwd)
    except OSError as e:
        return 500, {"error": f"Couldn't run it: {e}"}
    logging.info("ran shortcut %s", sid)
    return 200, {"ok": True, "message": message}


def make_handler(cfg):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path != "/run":
                return self.reply(404, {"error": "Not found"})
            try:
                length = min(int(self.headers.get("Content-Length", "0")), 4096)
            except ValueError:
                return self.reply(400, {"error": "Bad Content-Length"})
            body = self.rfile.read(length)
            status, payload = handle_run(self.client_address[0], self.headers.get("X-PCRemote-Secret"),
                                         body, cfg)
            self.reply(status, payload)

        def reply(self, status, payload):
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, fmt, *args):
            logging.info("%s %s", self.client_address[0], fmt % args)

    return Handler


def main():
    logging.basicConfig(filename=os.path.join(HERE, "helper.log"), level=logging.INFO,
                        format="%(asctime)s %(message)s")
    try:
        with open(CONFIG_PATH, encoding="utf-8-sig") as f:  # tolerate BOM from PowerShell
            cfg = json.load(f)
        for key in ("secret", "allowed_ip"):
            if not cfg.get(key):
                raise ValueError(f"helper_config.json is missing '{key}'")
    except (OSError, ValueError) as e:
        logging.error("can't start: %s", e)
        sys.exit(f"PC Remote helper can't start: {e}")
    server = ThreadingHTTPServer(("0.0.0.0", int(cfg.get("port", 8765))), make_handler(cfg))
    logging.info("helper listening on port %s, allowing %s", cfg.get("port", 8765), cfg["allowed_ip"])
    server.serve_forever()


if __name__ == "__main__":
    main()
