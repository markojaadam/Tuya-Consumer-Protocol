import hashlib

import pytest

from tuya_consumer import MQTTEndpoint, TuyaProtocolError, make_client_id, mqtt_password
from tuya_consumer.devices import _devices, _home_ids, _match_key


def test_mqtt_credentials():
    assert mqtt_password("abc") == hashlib.md5(b"abc").hexdigest()[8:24]
    cid = make_client_id("a" * 44, "myuid", "PY123")
    assert cid.startswith("com.tuya.smart_mb_" + "a" * 44)
    assert cid.endswith("_PY123")
    assert MQTTEndpoint.from_user_info(
        {
            "domain": {"mobileMqttsUrl": "mqtt.example.test", "mqttsPort": 8883},
            "id": "uid",
        }
    ) == MQTTEndpoint("mqtt.example.test", 8883, "uid")


def test_home_device_parse():
    assert _home_ids({"result": [{"gid": 2}, {"gid": 9}, {"gid": 2}, {}]}) == [2, 9]
    found = _devices(
        {
            "result": [
                {
                    "devId": "mydev",
                    "localKey": "1" * 16,
                    "name": "Thermostat",
                    "productId": "p1",
                },
                {"devId": "nokey", "localKey": "<REDACTED>"},
                {},
            ]
        },
        7,
    )
    assert [(d.dev_id, d.home_id, d.name, d.product_id) for d in found] == [
        ("mydev", 7, "Thermostat", "p1"),
        ("nokey", 7, None, None),
    ]
    assert "1" * 16 not in repr(found)
    assert _match_key(found, "mydev") == "1" * 16
    with pytest.raises(TuyaProtocolError):
        _match_key(found, "nokey")
    assert _match_key(found, "absent") is None
