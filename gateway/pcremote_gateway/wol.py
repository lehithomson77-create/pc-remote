"""Wake-on-LAN magic packet."""
import re
import socket


def magic_packet(mac: str) -> bytes:
    hexstr = re.sub(r"[:\-\.]", "", mac or "")
    if not re.fullmatch(r"[0-9a-fA-F]{12}", hexstr):
        raise ValueError(f"not a valid MAC address: {mac!r}")
    return b"\xff" * 6 + bytes.fromhex(hexstr) * 16


def send_wol(mac: str, broadcast: str = "255.255.255.255", port: int = 9) -> None:
    packet = magic_packet(mac)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        # Send a few times; UDP can drop packets.
        for _ in range(3):
            s.sendto(packet, (broadcast, port))
