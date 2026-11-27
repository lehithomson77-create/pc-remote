import asyncio
import json
import socket

import pytest

from pcremote_gateway import auth, config, status, wol


def test_password_round_trip():
    stored = auth.hash_password("correct horse")
    assert auth.verify_password("correct horse", stored)
    assert not auth.verify_password("wrong", stored)


def test_verify_password_bad_stored_value():
    assert not auth.verify_password("x", "garbage")


def test_limiter_locks_after_five_and_unlocks_after_900s():
    now = [1000.0]
    lim = auth.LoginLimiter(clock=lambda: now[0])
    for _ in range(4):
        lim.record_failure()
    assert not lim.locked()
    lim.record_failure()
    assert lim.locked()
    now[0] += 899
    assert lim.locked()
    now[0] += 2
    assert not lim.locked()


def test_limiter_reset():
    lim = auth.LoginLimiter()
    for _ in range(3):
        lim.record_failure()
    lim.reset()
    for _ in range(4):
        lim.record_failure()
    assert not lim.locked()


def test_session_valid_expired_tampered():
    secret = "s3cret"
    tok = auth.make_session(secret, now=1000, days=30)
    assert auth.check_session(secret, tok, now=1001)
    assert not auth.check_session(secret, tok, now=1000 + 31 * 86400)
    assert not auth.check_session("other", tok, now=1001)
    assert not auth.check_session(secret, tok[:-1] + ("A" if tok[-1] != "A" else "B"), now=1001)
    assert not auth.check_session(secret, "", now=1001)
    assert not auth.check_session(secret, "nodot", now=1001)


def test_magic_packet():
    pkt = wol.magic_packet("AA:BB:CC:DD:EE:FF")
    assert len(pkt) == 102
    assert pkt[:6] == b"\xff" * 6
    assert pkt[6:12] == bytes.fromhex("aabbccddeeff")
    assert wol.magic_packet("aa-bb-cc-dd-ee-ff") == pkt


@pytest.mark.parametrize("bad", ["", "zz:bb:cc:dd:ee:ff", "aa:bb:cc", "aabbccddeeff00"])
def test_magic_packet_bad_mac(bad):
    with pytest.raises(ValueError):
        wol.magic_packet(bad)


def test_is_pc_on():
    async def run():
        server = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        on = await status.is_pc_on("127.0.0.1", port, timeout=1.0)
        server.close()
        await server.wait_closed()
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        closed_port = s.getsockname()[1]
        s.close()
        off = await status.is_pc_on("127.0.0.1", closed_port, timeout=1.0)
        return on, off

    assert asyncio.run(run()) == (True, False)


def test_load_config_defaults(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"password_hash": "h", "pc_ip": "192.168.1.5", "pc_mac": "aa:bb:cc:dd:ee:ff",
                             "vnc_password": "v", "helper_secret": "x", "session_secret": "y"}))
    cfg = config.load_config(str(p))
    assert cfg["vnc_port"] == 5900
    assert cfg["helper_port"] == 8765
    assert cfg["listen_port"] == 8080
    assert [s["id"] for s in cfg["shortcuts"]] == ["lock", "sleep", "restart", "shutdown", "minecraft"]


def test_load_config_missing_key(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"pc_ip": "1.2.3.4"}))
    with pytest.raises(ValueError, match="password_hash"):
        config.load_config(str(p))
