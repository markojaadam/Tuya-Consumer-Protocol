"""Offline tests of the MQTT transport."""

from types import SimpleNamespace
from typing import Any

import pytest

from tuya_consumer import (
    MQTTEndpoint,
    TuyaConnectionError,
    TuyaDecryptError,
    TuyaMQTTClient,
    TuyaSession,
    decode_frame,
    encode_frame,
    mqtt_password,
)

KEY = "0123456789abcdef"


def make_session(**changes):
    fields: dict[str, Any] = {
        "sid": "dummy-sid",
        "ecode": "dummy-ecode",
        "device_id": "a" * 44,
        "api_url": "https://a1.tuyaeu.com/api.json",
        "country_code": "1",
    }
    return TuyaSession(**{**fields, **changes})


def make_client(**callbacks):
    return TuyaMQTTClient(
        make_session(), MQTTEndpoint("m1.example.invalid", 8883, "uid"), **callbacks
    )


def inbound(client, dev_id="beok", payload=None):
    if payload is None:
        payload = encode_frame(
            local_key=KEY, sequence=23, origin=1, protocol=4, data={"dps": {"3": 235}}
        )
    message = SimpleNamespace(topic=f"smart/mb/in/{dev_id}", payload=payload)
    client._mqtt.on_message(client._mqtt, None, message)


def test_connect_subscribe_inbound_and_publish(fake_paho):
    updates = []
    client = make_client(
        on_update=lambda dev_id, frame: updates.append((dev_id, frame.dps))
    )
    client.subscribe_device("beok", KEY)
    client.connect(timeout=0.2)
    assert client._mqtt.subscriptions[0][0] == "smart/mb/in/beok"
    inbound(client)
    assert updates == [("beok", {"3": 235})]

    sequence, origin = client.set_dps("beok", {"3": 215}, timeout=0.1)
    topic, payload, qos, retain = client._mqtt.published
    frame = decode_frame(payload, KEY)
    assert (topic, qos, retain) == ("smart/mb/out/beok", 1, False)
    assert (frame.sequence, frame.origin) == (sequence, origin) == (3, origin)
    assert frame.dps == {"3": 215}
    client.close()


def test_unsubscribe_stops_updates(fake_paho):
    updates = []
    client = make_client(on_update=lambda *args: updates.append(args))
    client.subscribe_device("beok", KEY)
    with client:
        client.unsubscribe_device("beok")
        inbound(client)
        assert client._mqtt.unsubscribed == ["smart/mb/in/beok"]
        with pytest.raises(KeyError):
            client.set_dps("beok", {"3": 1})
    assert updates == []


def test_blocking_calls_are_refused_inside_callbacks(fake_paho):
    outcomes = []

    def on_update(dev_id, frame):
        with pytest.raises(RuntimeError, match="deadlock"):
            client.set_dps(dev_id, {"3": 1})
        with pytest.raises(RuntimeError, match="deadlock"):
            client.update_session(make_session())
        outcomes.append(client.set_dps(dev_id, {"3": 1}, wait=False))

    client = make_client(
        on_update=on_update, on_error=lambda *args: outcomes.append(args)
    )
    client.subscribe_device("beok", KEY)
    with client:
        inbound(client)
    assert len(outcomes) == 1 and outcomes[0][0] == 3


def test_update_session_reconnects_with_new_credentials(fake_paho):
    client = make_client()
    client.subscribe_device("beok", KEY)
    with client:
        client.set_dps("beok", {"3": 1})
        old = client._mqtt
        client.update_session(make_session(sid="new-sid", ecode="new-ecode"))
        assert not old.running
        assert client.connected
        assert client._mqtt.auth == ("new-sid", mqtt_password("new-ecode"))
        assert client._mqtt.subscriptions[0][0] == "smart/mb/in/beok"
        assert client.set_dps("beok", {"3": 2})[0] == 4
    with pytest.raises(ValueError):
        client.update_session(make_session(device_id="b" * 44))


def test_connection_callbacks_and_decode_errors(fake_paho):
    events = []
    client = make_client(
        on_connect=lambda: events.append("up"),
        on_disconnect=lambda reason: events.append("down"),
        on_error=lambda dev_id, exc: events.append((dev_id, type(exc))),
    )
    client.subscribe_device("beok", KEY)
    client.connect(timeout=0.2)
    inbound(client, payload=b"2.3" + b"\x00" * 60)
    client._mqtt.on_disconnect(client._mqtt, None, None, "lost", None)
    assert not client.connected
    with pytest.raises(TuyaConnectionError):
        client.set_dps("beok", {"3": 1})
    client.close()
    assert events == ["up", ("beok", TuyaDecryptError), "down"]


def test_rejected_suback_fails_connect_immediately(fake_paho):
    fake_paho.Client.suback = [128]
    client = make_client()
    client.subscribe_device("beok", KEY)
    with pytest.raises(TuyaConnectionError, match="SUBACK rejected"):
        client.connect(timeout=5)
    assert not client.connected


@pytest.mark.parametrize("dev_id", ["", "a/b", "#", "+"])
def test_wildcard_device_ids_are_rejected(fake_paho, dev_id):
    with pytest.raises(ValueError):
        make_client().subscribe_device(dev_id, KEY)
