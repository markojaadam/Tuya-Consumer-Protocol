"""In-memory paho replacement shared by the MQTT transport tests."""

import sys
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest


class FakeMessageInfo:
    rc = 0

    def wait_for_publish(self, timeout=None):
        pass

    def is_published(self):
        return True


class FakeClient:
    suback = [1]
    # Assigned by the transport, as on a real paho client.
    on_connect: Any
    on_subscribe: Any

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.calls = []
        self.subscriptions = []
        self.unsubscribed = []
        self.auth = None
        self.published = None
        self.running = False

    def username_pw_set(self, *args):
        self.auth = args

    def tls_set_context(self, ctx):
        self.calls.append("tls")

    def reconnect_delay_set(self, **kwargs):
        pass

    def connect(self, *args, **kwargs):
        self.calls.append("connect")

    def loop_start(self):
        self.running = True
        self.on_connect(self, None, None, 0, None)
        for _topic, mid in list(self.subscriptions):
            self.on_subscribe(self, None, mid, self.suback, None)

    def subscribe(self, topic, qos):
        mid = len(self.subscriptions) + 1
        self.subscriptions.append((topic, mid))
        return 0, mid

    def unsubscribe(self, topic):
        self.unsubscribed.append(topic)

    def publish(self, topic, data, qos, retain):
        self.published = (topic, data, qos, retain)
        return FakeMessageInfo()

    def disconnect(self):
        self.calls.append("disconnect")

    def loop_stop(self):
        self.running = False


@pytest.fixture
def fake_paho(monkeypatch):
    fake: Any = ModuleType("paho.mqtt.client")
    fake.CallbackAPIVersion = SimpleNamespace(VERSION2=object())
    fake.MQTTv311 = object()
    fake.MQTT_ERR_SUCCESS = 0
    fake.Client = type("Client", (FakeClient,), {})
    paho: Any = ModuleType("paho")
    mqtt: Any = ModuleType("paho.mqtt")
    paho.mqtt, mqtt.client = mqtt, fake
    monkeypatch.setitem(sys.modules, "paho", paho)
    monkeypatch.setitem(sys.modules, "paho.mqtt", mqtt)
    monkeypatch.setitem(sys.modules, "paho.mqtt.client", fake)
    return fake
