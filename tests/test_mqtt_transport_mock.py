"""Offline smoke-test of MQTT transport using an in-memory paho replacement."""
from __future__ import annotations

from types import ModuleType, SimpleNamespace
import sys

from tuya_consumer import MQTTEndpoint, TuyaMQTTClient, TuyaSession, decode_frame, encode_frame


def test_mocked_mqtt_connect_subscribe_inbound_and_publish(monkeypatch):
    fake = ModuleType("paho.mqtt.client")
    fake.CallbackAPIVersion = SimpleNamespace(VERSION2=object())
    fake.MQTTv311 = object()
    fake.MQTT_ERR_SUCCESS = 0

    class FakeMessageInfo:
        rc = 0
        def wait_for_publish(self, timeout=None):
            pass
        def is_published(self):
            return True

    class FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.calls = []
            self.subscriptions = []
        def username_pw_set(self, *args):
            self.calls.append("auth")
        def tls_set_context(self, ctx):
            self.calls.append("tls")
        def reconnect_delay_set(self, **kwargs):
            pass
        def connect(self, *args, **kwargs):
            self.calls.append("connect")
        def loop_start(self):
            self.on_connect(self, None, None, 0, None)
            for mid in [mid for _topic, mid in self.subscriptions]:
                self.on_subscribe(self, None, mid, [1], None)
        def subscribe(self, topic, qos):
            mid = len(self.subscriptions) + 1
            self.subscriptions.append((topic, mid))
            return 0, mid
        def publish(self, topic, data, qos, retain):
            self.published = (topic, data, qos, retain)
            return FakeMessageInfo()
        def disconnect(self):
            self.calls.append("disconnect")
        def loop_stop(self):
            self.calls.append("stop")

    fake.Client = FakeClient
    monkeypatch.setitem(sys.modules, "paho", ModuleType("paho"))
    monkeypatch.setitem(sys.modules, "paho.mqtt", ModuleType("paho.mqtt"))
    monkeypatch.setitem(sys.modules, "paho.mqtt.client", fake)

    session = TuyaSession(
        sid="dummy-sid", ecode="dummy-ecode", device_id="a" * 44,
        api_url="https://a1.tuyaeu.com/api.json", country_code="1",
    )
    key = "0123456789abcdef"
    updates = []
    client = TuyaMQTTClient(
        session, MQTTEndpoint("m1.example.invalid", 8883, "uid"),
        on_update=lambda dev_id, frame: updates.append((dev_id, frame.message)),
    )
    client.subscribe_device("beok", key)
    client.connect(timeout=0.2)
    assert client._mqtt.subscriptions[0][0] == "smart/mb/in/beok"
    message = SimpleNamespace(
        topic="smart/mb/in/beok",
        payload=encode_frame(local_key=key, sequence=23, origin=1, protocol=4,
                             data={"dps": {"3": 235}}),
    )
    client._mqtt.on_message(client._mqtt, None, message)
    assert updates[0] == ("beok", {"data": {"dps": {"3": 235}}, "protocol": 4,
                                   "t": updates[0][1]["t"]})

    sequence, origin = client.set_dps("beok", {"3": 215}, timeout=0.1)
    topic, payload, qos, retain = client._mqtt.published
    frame = decode_frame(payload, key)
    assert (topic, qos, retain) == ("smart/mb/out/beok", 1, False)
    assert frame.sequence == sequence == 3
    assert frame.origin == origin
    assert frame.message["data"] == {"dps": {"3": 215}}
    client.close()
