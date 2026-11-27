"""Interactive setup that writes the gateway config.

    sudo python3 -m pcremote_gateway.setup --out /opt/pcremote/config.json
"""
import argparse
import getpass
import ipaddress
import json
import os
import secrets
import subprocess

from . import auth
from .wol import magic_packet


def build_config(password, pc_ip, pc_mac, vnc_password, helper_secret, public_host) -> dict:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters")
    try:
        ipaddress.IPv4Address(pc_ip)
    except ValueError:
        raise ValueError(f"'{pc_ip}' isn't a valid IP address")
    try:
        mac_bytes = magic_packet(pc_mac)[6:12]
    except ValueError:
        raise ValueError(f"'{pc_mac}' isn't a valid MAC address")
    if not vnc_password or len(vnc_password) > 8:
        raise ValueError("VNC password must be 1-8 characters (a VNC limit)")
    if not helper_secret:
        raise ValueError("Helper secret is required (setup-pc.ps1 shows it)")
    return {
        "password_hash": auth.hash_password(password),
        "pc_ip": pc_ip,
        "pc_mac": ":".join(f"{b:02x}" for b in mac_bytes),
        "vnc_password": vnc_password,
        "helper_secret": helper_secret,
        "session_secret": secrets.token_urlsafe(32),
        "public_host": public_host,
    }


def parse_tailscale_host(status_json: str) -> str:
    try:
        return json.loads(status_json)["Self"]["DNSName"].rstrip(".")
    except (ValueError, KeyError, TypeError, AttributeError):
        return ""


def detect_public_host() -> str:
    try:
        out = subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    return parse_tailscale_host(out)


def ask(prompt, validate=None, secret=False):
    while True:
        value = (getpass.getpass if secret else input)(prompt).strip()
        try:
            if validate:
                validate(value)
            return value
        except ValueError as e:
            print(f"  {e}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/opt/pcremote/config.json")
    args = ap.parse_args()
    print("PC Remote setup — run setup-pc.ps1 on your PC first; it shows the IP, MAC and secret.\n")

    def check_pw(v):
        if len(v) < 8:
            raise ValueError("At least 8 characters, please")

    while True:
        password = ask("Choose your app password (8+ characters): ", check_pw, secret=True)
        if ask("Type it again: ", secret=True) == password:
            break
        print("  Those didn't match, try again.")
    pc_ip = ask("PC IP address: ", lambda v: ipaddress.IPv4Address(v))
    pc_mac = ask("PC MAC address: ", magic_packet)
    def check_vnc(v):
        if not 0 < len(v) <= 8:
            raise ValueError("1-8 characters")

    def check_required(v):
        if not v:
            raise ValueError("Required")

    vnc_password = ask("TightVNC password (same as on the PC, max 8 characters): ", check_vnc, secret=True)
    helper_secret = ask("Helper secret (from setup-pc.ps1): ", check_required)
    public_host = detect_public_host()
    if public_host:
        print(f"Your app address will be: https://{public_host}")

    cfg = build_config(password, pc_ip, pc_mac, vnc_password, helper_secret, public_host)
    existing_shortcuts = None
    if os.path.exists(args.out):
        try:
            with open(args.out, encoding="utf-8") as f:
                existing_shortcuts = json.load(f).get("shortcuts")
        except (OSError, ValueError):
            pass
    if existing_shortcuts:
        cfg["shortcuts"] = existing_shortcuts
    fd = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    print(f"\nSaved {args.out}")


if __name__ == "__main__":
    main()
