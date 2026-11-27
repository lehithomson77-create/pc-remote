"""Load the gateway's JSON config file."""
import json

REQUIRED = ["password_hash", "pc_ip", "pc_mac", "vnc_password", "helper_secret", "session_secret"]

DEFAULT_SHORTCUTS = [
    {"id": "lock", "label": "Lock", "confirm": False},
    {"id": "sleep", "label": "Sleep", "confirm": True},
    {"id": "restart", "label": "Restart", "confirm": True},
    {"id": "shutdown", "label": "Shut down", "confirm": True},
    {"id": "minecraft", "label": "Start Minecraft server", "confirm": False},
]

DEFAULTS = {
    "vnc_port": 5900,
    "helper_port": 8765,
    "listen_host": "127.0.0.1",
    "listen_port": 8080,
    "wol_broadcast": "255.255.255.255",
}


def load_config(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    for key in REQUIRED:
        if not data.get(key):
            raise ValueError(f"config is missing '{key}' — run setup again")
    cfg = {**DEFAULTS, **data}
    cfg.setdefault("shortcuts", [dict(s) for s in DEFAULT_SHORTCUTS])
    return cfg
