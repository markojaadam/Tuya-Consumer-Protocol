"""Optional paho-mqtt based Tuya Smart MQTT 3.1.1 TLS transport.

This module does NOT know device-specific DP meanings, so it can be reused
by tuya_raw/HA. Users own the callbacks; they run on paho's network thread.
"""
from __future__ import annotations

from collections.abc import Callable
import secrets
import ssl
import threading
from typing import Any

from .exceptions import TuyaConnectionError, TuyaTimeoutError
from .mqtt23 import MQTT23Frame, SandO, decode_frame, encode_frame
from .mqtt_auth import MQTTEndpoint, make_client_id, mqtt_password
from .profiles import get_profile
from .session import TuyaSession

MQTTUpdateCallback = Callable[[str, MQTT23Frame], None]
ErrorCallback = Callable[[str, Exception], None]


class TuyaMQTTClient:
    def __init__(
        self,
        session: TuyaSession,
        endpoint: MQTTEndpoint,
        *,
        on_update: MQTTUpdateCallback | None = None,
        on_error: ErrorCallback | None = None,
        client_suffix: str | None = None,
    ) -> None:
        try:
            import paho.mqtt.client as mqtt
        except ImportError as exc:
            raise ImportError("Install optional dependency: pip install 'tuya-consumer-protocol[mqtt]'") from exc

        self._mqtt_module = mqtt
        self._session = session
        self._endpoint = endpoint
        self._on_update = on_update
        self._on_error = on_error
        self._keys: dict[str, str] = {}
        self._lock = threading.RLock()
        self._connected = threading.Event()
        self._subscriptions: dict[str, threading.Event] = {}
        self._pending_mid: dict[int, str] = {}
        self._connection_error: str | None = None
        self._started = False
        self._sand_o = SandO()

        # Fresh login => fresh app device identity. An additional random MQTT
        # suffix allows multiple testing clients sharing an existing session.
        suffix = client_suffix or f"PY{secrets.token_hex(5)}"
        self.client_id = make_client_id(
            session.device_id, endpoint.uid, suffix, profile=get_profile(session.profile)
        )
        self._mqtt = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=self.client_id,
            clean_session=True,
            protocol=mqtt.MQTTv311,
            transport="tcp",
        )
        self._mqtt.username_pw_set(session.sid, mqtt_password(session.ecode))
        self._mqtt.tls_set_context(ssl.create_default_context())
        self._mqtt.reconnect_delay_set(min_delay=1, max_delay=10)
        self._mqtt.on_connect = self._on_connect
        self._mqtt.on_subscribe = self._on_subscribe
        self._mqtt.on_message = self._on_message
        self._mqtt.on_disconnect = self._on_disconnect

    def _on_connect(self, client: Any, userdata: Any, flags: Any, reason_code: Any, properties: Any) -> None:
        if reason_code != 0:
            self._connection_error = f"MQTT CONNACK rejected: {reason_code}"
            return
        with self._lock:
            self._connected.set()
            for dev_id in self._keys:
                self._subscribe_locked(dev_id)

    def _subscribe_locked(self, dev_id: str) -> None:
        event = self._subscriptions.setdefault(dev_id, threading.Event())
        event.clear()
        rc, mid = self._mqtt.subscribe(f"smart/mb/in/{dev_id}", qos=1)
        if rc != self._mqtt_module.MQTT_ERR_SUCCESS:
            self._connection_error = f"MQTT subscribe failed (rc={rc})"
            return
        self._pending_mid[mid] = dev_id

    def _on_subscribe(
        self, client: Any, userdata: Any, mid: int, reason_codes: Any, properties: Any
    ) -> None:
        if not reason_codes or any(getattr(rc, "value", rc) >= 128 for rc in reason_codes):
            self._connection_error = "MQTT SUBACK rejected"
            return
        with self._lock:
            device_id = self._pending_mid.pop(mid, None)
            if device_id is not None:
                self._subscriptions[device_id].set()

    def _on_message(self, client: Any, userdata: Any, msg: Any) -> None:
        prefix = "smart/mb/in/"
        if not msg.topic.startswith(prefix):
            return
        dev_id = msg.topic[len(prefix):]
        with self._lock:
            local_key = self._keys.get(dev_id)
        if local_key is None or not msg.payload.startswith(b"2.3"):
            return  # 2.2 and other formats intentionally unsupported in v0.1
        try:
            frame = decode_frame(msg.payload, local_key)
            if self._on_update:
                self._on_update(dev_id, frame)
        except Exception as exc:
            if self._on_error:
                self._on_error(dev_id, exc)

    def _on_disconnect(
        self, client: Any, userdata: Any, flags: Any, reason_code: Any, properties: Any
    ) -> None:
        self._connected.clear()
        with self._lock:
            for event in self._subscriptions.values():
                event.clear()

    def subscribe_device(self, dev_id: str, local_key: str, *, timeout: float = 15) -> None:
        """Register a device. If connected, wait until SUBACK or raise."""
        if not dev_id or len(local_key.encode("utf-8")) not in (16, 24, 32):
            raise ValueError("Invalid device ID or localKey")
        with self._lock:
            self._keys[dev_id] = local_key
            event = self._subscriptions.setdefault(dev_id, threading.Event())
            connected = self._connected.is_set()
            if connected:
                self._subscribe_locked(dev_id)
        if connected and not event.wait(timeout):
            raise TuyaTimeoutError(self._connection_error or "MQTT SUBACK timeout")

    def connect(self, *, timeout: float = 15) -> None:
        if self._started:
            raise RuntimeError("MQTT client already started")
        self._started = True
        try:
            self._mqtt.connect(self._endpoint.host, self._endpoint.port, keepalive=60)
            self._mqtt.loop_start()
            if not self._connected.wait(timeout):
                raise TuyaTimeoutError(self._connection_error or "MQTT CONNACK timeout")
            with self._lock:
                events = list(self._subscriptions.values())
            for event in events:
                if not event.wait(timeout):
                    raise TuyaTimeoutError(self._connection_error or "MQTT SUBACK timeout")
        except Exception:
            self.close()
            raise

    def publish_device(
        self, dev_id: str, *, protocol: int, data: Any,
        timeout: float = 15,
    ) -> tuple[int, int]:
        """Send a Tuya 2.3 frame. Returns (sequence, origin) after MQTT PUBACK.

        MQTT PUBACK means broker receipt, not that the device applied the DP.
        """
        if not self._connected.is_set():
            raise TuyaConnectionError("MQTT is not connected")
        with self._lock:
            local_key = self._keys.get(dev_id)
        if not local_key:
            raise KeyError("Subscribe/register the device with its localKey first")
        sequence, origin = self._sand_o.next()
        raw = encode_frame(
            local_key=local_key, sequence=sequence, origin=origin,
            protocol=protocol, data=data,
        )
        info = self._mqtt.publish(f"smart/mb/out/{dev_id}", raw, qos=1, retain=False)
        if info.rc != self._mqtt_module.MQTT_ERR_SUCCESS:
            raise TuyaConnectionError(f"MQTT PUBLISH failed (rc={info.rc})")
        info.wait_for_publish(timeout=timeout)
        if not info.is_published():
            raise TuyaTimeoutError("MQTT PUBACK timeout")
        return sequence, origin

    def set_dps(self, dev_id: str, dps: dict[str, Any], *, timeout: float = 15) -> tuple[int, int]:
        return self.publish_device(dev_id, protocol=5, data={"dps": dps}, timeout=timeout)

    def signal_query(self, dev_id: str, *, timeout: float = 15) -> tuple[int, int]:
        return self.publish_device(dev_id, protocol=22, data={"reqType": "sigQry"}, timeout=timeout)

    def close(self) -> None:
        if self._started:
            self._mqtt.disconnect()
            self._mqtt.loop_stop()
            self._started = False
        self._connected.clear()

    def __enter__(self) -> TuyaMQTTClient:
        self.connect()
        return self

    def __exit__(self, *args: object) -> None:
        self.close()
