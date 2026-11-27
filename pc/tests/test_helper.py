import json

import pcremote_helper as h

CFG = {"secret": "abc", "allowed_ip": "192.168.1.20", "port": 8765, "minecraft_path": ""}


def call(body, ip="192.168.1.20", secret="abc", cfg=CFG):
    calls = []
    status, payload = h.handle_run(ip, secret, json.dumps(body).encode() if isinstance(body, dict) else body,
                                   cfg, lambda argv, cwd: calls.append((argv, cwd)))
    return status, payload, calls


def test_wrong_ip():
    s, _, calls = call({"id": "lock"}, ip="10.0.0.9")
    assert s == 403 and not calls


def test_wrong_secret():
    s, _, calls = call({"id": "lock"}, secret="nope")
    assert s == 403 and not calls
    s, _, calls = call({"id": "lock"}, secret=None)
    assert s == 403 and not calls


def test_unknown_id():
    s, _, calls = call({"id": "format c:"})
    assert s == 404 and not calls


def test_bad_json():
    s, _, calls = call(b"{not json")
    assert s == 400 and not calls
    s, _, calls = call(b"[1,2]")
    assert s == 400 and not calls


def test_lock_runs_configured_command():
    s, payload, calls = call({"id": "lock"})
    assert s == 200
    assert calls == [(["rundll32.exe", "user32.dll,LockWorkStation"], None)]
    assert payload["message"]


def test_shutdown_and_restart():
    assert call({"id": "shutdown"})[2][0][0] == ["shutdown", "/s", "/t", "5"]
    assert call({"id": "restart"})[2][0][0] == ["shutdown", "/r", "/t", "5"]


def test_minecraft_without_path():
    s, payload, calls = call({"id": "minecraft"})
    assert s == 400 and not calls
    assert "minecraft_path" in payload["error"]


def test_minecraft_missing_file(tmp_path):
    cfg = {**CFG, "minecraft_path": str(tmp_path / "nope.bat")}
    s, _, calls = call({"id": "minecraft"}, cfg=cfg)
    assert s == 400 and not calls


def test_minecraft_with_path(tmp_path):
    bat = tmp_path / "start.bat"
    bat.write_text("echo hi")
    cfg = {**CFG, "minecraft_path": str(bat)}
    s, _, calls = call({"id": "minecraft"}, cfg=cfg)
    assert s == 200
    argv, cwd = calls[0]
    assert argv[-1] == str(bat) and cwd == str(tmp_path)


def test_runner_failure():
    def boom(argv, cwd):
        raise OSError("nope")
    s, payload = h.handle_run("192.168.1.20", "abc", b'{"id":"lock"}', CFG, boom)
    assert s == 500 and "nope" in payload["error"]
