"""paho-mqtt based TLS transport (optional dependency, MQTT 3.1.1, QoS 1).

Device-specific DP meanings are deliberately out of scope. Callbacks run on
paho's network thread; calls that wait for an acknowledgement are refused there
because they could never complete.
"""

from __future__ import annotations

import logging
import secrets
import ssl
import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Any

from .exceptions import (
    TuyaConnectionError,
    TuyaMQTTConnectError,
    TuyaMQTTConnectTimeoutError,
    TuyaRejectedError,
    TuyaTimeoutError,
)
from .mqtt23 import PREFIX, MQTT23Frame, SandO, decode_frame, encode_frame
from .mqtt_auth import MQTTEndpoint, make_client_id, mqtt_password
from .profiles import AppProfile, get_profile
from .session import TuyaSession

MQTTUpdateCallback = Callable[[str, MQTT23Frame], None]
ErrorCallback = Callable[[str, Exception], None]
ConnectionErrorCallback = Callable[["str | None", Exception], None]

_LOGGER = logging.getLogger(__name__)

_IN_PREFIX = "smart/mb/in/"
_OUT_PREFIX = "smart/mb/out/"


class _Subscription:
    def __init__(self) -> None:
        self.done = threading.Event()
        self.error: str | None = None

    def reset(self) -> None:
        self.done.clear()
        self.error = None

    def wait(self, timeout: float) -> None:
        if not self.done.wait(timeout):
            raise TuyaTimeoutError("MQTT SUBACK timeout")
        if self.error:
            raise TuyaRejectedError(self.error)


class TuyaMQTTClient:
    """Subscribe to device updates and publish commands.

    ``on_error(dev_id, exc)`` reports a message that could not be decoded or whose
    ``on_update`` failed. ``on_connection_error(dev_id_or_None, exc)`` reports
    refused connections and subscriptions and failing lifecycle callbacks; without
    it these are logged. ``on_disconnect`` receives the reason as text and is not
    called for ``close()``.
    """

    def __init__(
        self,
        session: TuyaSession,
        endpoint: MQTTEndpoint,
        *,
        on_update: MQTTUpdateCallback | None = None,
        on_error: ErrorCallback | None = None,
        on_connect: Callable[[], None] | None = None,
        on_disconnect: Callable[[str], None] | None = None,
        on_connection_error: ConnectionErrorCallback | None = None,
        client_suffix: str | None = None,
        profile: AppProfile | None = None,
        tls_context: ssl.SSLContext | None = None,
    ) -> None:
        try:
            import paho.mqtt.client as mqtt
        except ImportError as exc:
            raise ImportError(
                "Install the optional dependency: "
                "pip install 'tuya-consumer-protocol[mqtt]'"
            ) from exc

        self._mqtt_module = mqtt
        self._session = session
        self._endpoint = endpoint
        self._on_update = on_update
        self._on_error = on_error
        self._on_connect_cb = on_connect
        self._on_disconnect_cb = on_disconnect
        self._on_connection_error = on_connection_error
        self._profile = profile or get_profile(session.profile)
        self._tls_context = tls_context
        self._keys: dict[str, str] = {}
        self._subscriptions: dict[str, _Subscription] = {}
        self._pending_mid: dict[int, str] = {}
        self._lock = threading.RLock()
        self._callback_context = threading.local()
        self._connack = threading.Event()
        self._connected = threading.Event()
        self._connection_error: str | None = None
        self._started = False
        self._closing = False
        self._sand_o = SandO()
        suffix = client_suffix or f"PY{secrets.token_hex(5)}"
        self.client_id = make_client_id(
            session.device_id, endpoint.uid, suffix, profile=self._profile
        )
        self._mqtt = self._new_paho_client()

    @property
    def connected(self) -> bool:
        return self._connected.is_set()

    def _new_paho_client(self) -> Any:
        mqtt = self._mqtt_module
        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=self.client_id,
            clean_session=True,
            protocol=mqtt.MQTTv311,
            transport="tcp",
        )
        client.username_pw_set(self._session.sid, mqtt_password(self._session.ecode))
        client.tls_set_context(self._tls_context or ssl.create_default_context())
        client.reconnect_delay_set(min_delay=1, max_delay=10)
        client.on_connect = self._handle_connect
        client.on_subscribe = self._handle_subscribe
        client.on_message = self._handle_message
        client.on_disconnect = self._handle_disconnect
        return client

    @contextmanager
    def _in_callback(self) -> Generator[None]:
        previous = getattr(self._callback_context, "active", False)
        self._callback_context.active = True
        try:
            yield
        finally:
            self._callback_context.active = previous

    def _refuse_in_callback(self, what: str) -> None:
        if getattr(self._callback_context, "active", False):
            raise RuntimeError(f"{what} would deadlock inside an MQTT callback")

    def _report_connection(self, dev_id: str | None, exc: Exception) -> None:
        if self._on_connection_error is None:
            _LOGGER.warning("MQTT error (device %s): %s", dev_id, exc)
            return
        with self._in_callback():
            try:
                self._on_connection_error(dev_id, exc)
            except Exception:
                _LOGGER.exception("on_connection_error failed")

    def _notify(self, callback: Callable[..., None] | None, *args: Any) -> None:
        """Run a user callback without letting it kill paho's network thread."""
        if callback is None:
            return
        with self._in_callback():
            try:
                callback(*args)
            except Exception as exc:
                self._report_connection(None, exc)

    def _handle_connect(
        self, client: Any, userdata: Any, flags: Any, reason_code: Any, properties: Any
    ) -> None:
        if reason_code != 0:
            self._connection_error = f"MQTT CONNACK rejected: {reason_code}"
            self._connack.set()
            if self._started and not self._closing:
                self._report_connection(None, TuyaRejectedError(self._connection_error))
            return
        with self._lock:
            self._connection_error = None
            self._connected.set()
            self._connack.set()
            for dev_id in self._keys:
                self._subscribe_locked(dev_id)
        self._notify(self._on_connect_cb)

    def _subscribe_locked(self, dev_id: str) -> None:
        subscription = self._subscriptions[dev_id]
        subscription.reset()
        rc, mid = self._mqtt.subscribe(_IN_PREFIX + dev_id, qos=1)
        if rc != self._mqtt_module.MQTT_ERR_SUCCESS:
            subscription.error = f"MQTT subscribe failed (rc={rc})"
            subscription.done.set()
            return
        self._pending_mid[mid] = dev_id

    def _handle_subscribe(
        self, client: Any, userdata: Any, mid: int, reason_codes: Any, properties: Any
    ) -> None:
        with self._lock:
            dev_id = self._pending_mid.pop(mid, None)
            subscription = self._subscriptions.get(dev_id) if dev_id else None
            if subscription is None:
                return
            if not reason_codes or any(
                getattr(rc, "value", rc) >= 128 for rc in reason_codes
            ):
                subscription.error = "MQTT SUBACK rejected"
            subscription.done.set()
        if subscription.error:
            self._report_connection(dev_id, TuyaRejectedError(subscription.error))

    def _handle_message(self, client: Any, userdata: Any, msg: Any) -> None:
        if not msg.topic.startswith(_IN_PREFIX):
            return
        dev_id = msg.topic[len(_IN_PREFIX) :]
        with self._lock:
            local_key = self._keys.get(dev_id)
        if local_key is None or not msg.payload.startswith(PREFIX):
            return  # only protocol 2.3 is supported
        with self._in_callback():
            try:
                frame = decode_frame(msg.payload, local_key)
                if self._on_update:
                    self._on_update(dev_id, frame)
            except Exception as exc:
                if self._on_error:
                    self._on_error(dev_id, exc)

    def _handle_disconnect(
        self, client: Any, userdata: Any, flags: Any, reason_code: Any, properties: Any
    ) -> None:
        was_connected = self._connected.is_set()
        with self._lock:
            self._connected.clear()
            self._pending_mid.clear()
            for subscription in self._subscriptions.values():
                subscription.reset()
        if was_connected and not self._closing:
            self._notify(self._on_disconnect_cb, str(reason_code))

    def subscribe_device(
        self, dev_id: str, local_key: str, *, timeout: float = 15
    ) -> None:
        """Register a device. When connected, wait for the SUBACK.

        When not connected, the subscription is made on the next (re)connect.
        """
        if not dev_id or any(c in dev_id for c in "/+#"):
            raise ValueError("Invalid device ID")
        if len(local_key.encode("utf-8")) not in (16, 24, 32):
            raise ValueError("Invalid localKey")
        if self.connected:
            self._refuse_in_callback("subscribe_device")
        with self._lock:
            self._keys[dev_id] = local_key
            subscription = self._subscriptions.setdefault(dev_id, _Subscription())
            connected = self.connected
            if connected:
                self._subscribe_locked(dev_id)
        if connected:
            subscription.wait(timeout)

    def unsubscribe_device(self, dev_id: str) -> None:
        with self._lock:
            self._keys.pop(dev_id, None)
            self._subscriptions.pop(dev_id, None)
            if self.connected:
                self._mqtt.unsubscribe(_IN_PREFIX + dev_id)

    def connect(self, *, timeout: float = 15) -> None:
        """Connect and wait until all registered devices are subscribed."""
        self._refuse_in_callback("connect")
        if self._started:
            raise RuntimeError("MQTT client already started")
        self._started = True
        self._closing = False
        self._connection_error = None
        self._connack.clear()
        try:
            try:
                self._mqtt.connect(
                    self._endpoint.host, self._endpoint.port, keepalive=60
                )
            except OSError as exc:
                kind = (
                    TuyaMQTTConnectTimeoutError
                    if isinstance(exc, TimeoutError)
                    else TuyaMQTTConnectError
                )
                raise kind(f"MQTT connect failed: {type(exc).__name__}") from exc
            self._mqtt.loop_start()
            if not self._connack.wait(timeout):
                raise TuyaTimeoutError("MQTT CONNACK timeout")
            # Set by the paho thread, which the type checker cannot see.
            if self._connection_error:  # ty: ignore[redundant-condition]
                raise TuyaRejectedError(self._connection_error)
            with self._lock:
                subscriptions = list(self._subscriptions.values())
            for subscription in subscriptions:
                subscription.wait(timeout)
        except Exception:
            self.close()
            raise

    def update_session(self, session: TuyaSession, *, timeout: float = 15) -> None:
        """Adopt a renewed SID/ECODE, reconnecting if the client was started.

        Subscriptions and the sequence counter are kept.
        """
        self._refuse_in_callback("update_session")
        if session.device_id != self._session.device_id:
            raise ValueError("The renewed session must keep the same device_id")
        restart = self._started
        self.close()
        self._session = session
        self._mqtt = self._new_paho_client()
        if restart:
            self.connect(timeout=timeout)

    def publish_device(
        self,
        dev_id: str,
        *,
        protocol: int,
        data: Any,
        timeout: float = 15,
        wait: bool = True,
    ) -> tuple[int, int]:
        """Send one 2.3 frame and return ``(sequence, origin)``.

        With ``wait=True`` this blocks until the broker's PUBACK, which does not
        mean the device applied the change. Use ``wait=False`` inside callbacks.
        """
        if wait:
            self._refuse_in_callback("publish_device(wait=True)")
        if not self.connected:
            raise TuyaConnectionError("MQTT is not connected")
        with self._lock:
            local_key = self._keys.get(dev_id)
        if local_key is None:
            raise KeyError("Register the device with subscribe_device() first")
        sequence, origin = self._sand_o.next()
        payload = encode_frame(
            local_key=local_key,
            sequence=sequence,
            origin=origin,
            protocol=protocol,
            data=data,
        )
        info = self._mqtt.publish(_OUT_PREFIX + dev_id, payload, qos=1, retain=False)
        if info.rc != self._mqtt_module.MQTT_ERR_SUCCESS:
            raise TuyaConnectionError(f"MQTT PUBLISH failed (rc={info.rc})")
        if wait:
            try:
                info.wait_for_publish(timeout=timeout)
                published = info.is_published()
            except (RuntimeError, ValueError) as exc:
                raise TuyaConnectionError("MQTT PUBLISH failed") from exc
            if not published:
                raise TuyaTimeoutError("MQTT PUBACK timeout")
        return sequence, origin

    def set_dps(
        self,
        dev_id: str,
        dps: dict[str, Any],
        *,
        timeout: float = 15,
        wait: bool = True,
    ) -> tuple[int, int]:
        return self.publish_device(
            dev_id, protocol=5, data={"dps": dps}, timeout=timeout, wait=wait
        )

    def signal_query(
        self, dev_id: str, *, timeout: float = 15, wait: bool = True
    ) -> tuple[int, int]:
        return self.publish_device(
            dev_id, protocol=22, data={"reqType": "sigQry"}, timeout=timeout, wait=wait
        )

    def close(self) -> None:
        self._closing = True
        if self._started:
            self._mqtt.disconnect()
            self._mqtt.loop_stop()
            self._started = False
        with self._lock:
            self._connected.clear()
            self._pending_mid.clear()
            for subscription in self._subscriptions.values():
                subscription.reset()

    def __enter__(self) -> TuyaMQTTClient:
        self.connect()
        return self

    def __exit__(self, *args: object) -> None:
        self.close()
