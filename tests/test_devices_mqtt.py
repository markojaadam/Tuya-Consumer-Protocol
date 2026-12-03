import hashlib

import pytest

from tuya_consumer import MQTTEndpoint, make_client_id, mqtt_password
from tuya_consumer.devices import _homes, _local_key


def test_mqtt_credentials():
    assert mqtt_password("abc") == hashlib.md5(b"abc").hexdigest()[8:24]
    cid = make_client_id("a" * 44, "myuid", "PY123")
    assert cid.startswith("com.tuya.smart_mb_" + "a" * 44)
    assert cid.endswith("_PY123")
    assert MQTTEndpoint.from_user_info({"domain": {"mobileMqttsUrl": "mqtt.example.test", "mqttsPort": 8883}, "id": "uid"}) == MQTTEndpoint("mqtt.example.test", 8883, "uid")


def test_home_device_parse():
    assert _homes({"result": [{"gid": 2}, {"gid": 9}, {}]}) == [2, 9]
    assert _local_key({"result": [{"devId": "mydev", "localKey": "1" * 16}]}, "mydev") == "1" * 16
    assert _local_key({"result": [{"devId": "other", "localKey": "1" * 16}]}, "mydev") is None
    with pytest.raises(ValueError):
        _local_key({"result": [{"devId": "mydev", "localKey": "<REDACTED>"}]}, "mydev")
