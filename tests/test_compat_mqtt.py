"""MQTT lifecycle as used by v0.1.2 consumers (in-memory paho)."""

import threading
from types import SimpleNamespace

import pytest
from compat_helpers import LOCAL_KEY, V012_SESSION

from tuya_consumer import (
    MQTTEndpoint,
    TuyaMQTTClient,
    TuyaRejectedError,
    TuyaSession,
    encode_frame,
)

ENDPOINT = MQTTEndpoint("mqtt.example.invalid", 8883, "uid")


def make_client(**callbacks):
    return TuyaMQTTClient(TuyaSession.from_dict(V012_SESSION), ENDPOINT, **callbacks)


def deliver(client, dev_id="synthetic-device"):
    payload = encode_frame(
        local_key=LOCAL_KEY, sequence=1, origin=1, protocol=4, data={"dps": {"1": True}}
    )
    message = SimpleNamespace(topic=f"smart/mb/in/{dev_id}", payload=payload)
    client._mqtt.on_message(client._mqtt, None, message)


def test_register_connect_add_publish_close(fake_paho):
    frames, errors = [], []
    client = make_client(
        on_update=lambda dev_id, frame: frames.append(
            (dev_id, frame.protocol, frame.dps)
        ),
        on_error=lambda dev_id, exc: errors.append((dev_id, exc)),
    )
    client.subscribe_device("synthetic-device", LOCAL_KEY)  # before connecting
    client.connect()
    # While connected the SUBACK has to arrive before subscribe_device returns.
    broker = client._mqtt
    original = broker.subscribe

    def subscribe_and_ack(topic, qos):
        rc, mid = original(topic, qos)
        threading.Thread(
            target=broker.on_subscribe, args=(broker, None, mid, [1], None)
        ).start()
        return rc, mid

    broker.subscribe = subscribe_and_ack
    client.subscribe_device("second-device", LOCAL_KEY)
    deliver(client)
    assert client.set_dps("synthetic-device", {"1": False})[0] == 3
    client.close()
    client.close()  # closing twice is harmless
    assert frames == [("synthetic-device", 4, {"1": True})]
    assert errors == []


def test_on_error_only_receives_message_failures_with_a_device_id(fake_paho):
    errors = []
    fake_paho.Client.suback = [128]
    client = make_client(on_error=lambda dev_id, exc: errors.append(dev_id))
    client.subscribe_device("synthetic-device", LOCAL_KEY)
    try:
        client.connect()
    except TimeoutError as exc:  # v0.1.2 reported refusals as timeouts
        assert isinstance(exc, TuyaRejectedError)
    else:
        raise AssertionError("connect should fail")
    assert errors == []


def test_connection_errors_go_to_their_own_callback(fake_paho):
    reported = []
    client = make_client(
        on_connect=lambda: 1 / 0,
        on_connection_error=lambda dev_id, exc: reported.append((dev_id, type(exc))),
    )
    with client:
        pass
    assert reported == [(None, ZeroDivisionError)]


def test_failing_on_update_reaches_on_error(fake_paho):
    errors = []
    client = make_client(
        on_update=lambda dev_id, frame: 1 / 0,
        on_error=lambda dev_id, exc: errors.append((dev_id, type(exc))),
    )
    client.subscribe_device("synthetic-device", LOCAL_KEY)
    with client:
        deliver(client)
    assert errors == [("synthetic-device", ZeroDivisionError)]


def test_close_from_a_callback(fake_paho):
    errors = []
    client = make_client(
        on_update=lambda dev_id, frame: client.close(),
        on_error=lambda *args: errors.append(args),
    )
    client.subscribe_device("synthetic-device", LOCAL_KEY)
    client.connect()
    deliver(client)
    assert not client.connected and errors == []


@pytest.mark.parametrize("kind", [OSError, ConnectionRefusedError, TimeoutError])
def test_unreachable_broker_still_matches_oserror_and_timeout(fake_paho, kind):
    def connect(self, *args, **kwargs):
        raise kind("synthetic")

    fake_paho.Client.connect = connect
    with pytest.raises(OSError) as caught:
        make_client().connect()
    assert isinstance(caught.value, RuntimeError)
    assert isinstance(caught.value, TimeoutError) is (kind is TimeoutError)
