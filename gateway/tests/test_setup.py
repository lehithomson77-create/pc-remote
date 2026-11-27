import json

import pytest

from pcremote_gateway import auth, setup
from pcremote_gateway.config import load_config


def test_build_config_round_trip(tmp_path):
    cfg = setup.build_config(password="hunter22", pc_ip="192.168.1.50", pc_mac="AA-BB-CC-DD-EE-FF",
                             vnc_password="vncpass1", helper_secret="sek", public_host="pcremote.tail1.ts.net")
    assert auth.verify_password("hunter22", cfg["password_hash"])
    assert cfg["pc_mac"] == "aa:bb:cc:dd:ee:ff"
    assert len(cfg["session_secret"]) >= 32
    p = tmp_path / "config.json"
    p.write_text(json.dumps(cfg))
    loaded = load_config(str(p))
    assert loaded["public_host"] == "pcremote.tail1.ts.net"


@pytest.mark.parametrize("field,value,msg", [
    ("password", "12345", "at least 6"),
    ("pc_ip", "999.1.1.1", "IP"),
    ("pc_mac", "nope", "MAC"),
    ("vnc_password", "toolongvnc", "8 characters"),
    ("helper_secret", "", "secret"),
])
def test_build_config_validation(field, value, msg):
    args = dict(password="hunter22", pc_ip="192.168.1.50", pc_mac="aa:bb:cc:dd:ee:ff",
                vnc_password="vncpass1", helper_secret="sek", public_host="")
    args[field] = value
    with pytest.raises(ValueError, match=msg):
        setup.build_config(**args)


def test_tailscale_host_parsing():
    assert setup.parse_tailscale_host('{"Self": {"DNSName": "pcremote.tail1.ts.net."}}') == "pcremote.tail1.ts.net"
    assert setup.parse_tailscale_host("not json") == ""
