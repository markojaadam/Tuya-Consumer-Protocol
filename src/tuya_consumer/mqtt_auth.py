"""Consumer MQTT broker credentials and client ID, from the Tuya Android SDK."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
from typing import Any

from .exceptions import TuyaProtocolError


@dataclass(frozen=True)
class MQTTEndpoint:
    host: str
    port: int
    uid: str

    @classmethod
    def from_user_info(cls, result: dict[str, Any]) -> MQTTEndpoint:
        domain = result.get("domain")
        if not isinstance(domain, dict):
            raise TuyaProtocolError("User info missing domain metadata")
        host = domain.get("mobileMqttsUrl")
        uid = result.get("id")
        if not isinstance(host, str) or not host or not isinstance(uid, str) or not uid:
            raise TuyaProtocolError("User info missing MQTT endpoint and/or UID")
        port = int(domain.get("mqttsPort", 8883))
        if port <= 0 or port > 65535:
            raise TuyaProtocolError("Invalid MQTT port")
        return cls(host, port, uid)


def mqtt_password(ecode: str) -> str:
    """MQTT consumer password: MD5(ecode).hexdigest()[8:24]."""
    if not ecode:
        raise ValueError("ecode is required")
    return hashlib.md5(ecode.encode("utf-8")).hexdigest()[8:24]


def make_client_id(app_device_id: str, uid: str, suffix: str) -> str:
    """Use a unique suffix to avoid disconnecting an existing app client."""
    if not re.fullmatch(r"[A-Za-z0-9-]+", suffix):
        raise ValueError("MQTT client suffix must be nonempty alphanumeric/hyphens")
    digest = hashlib.md5((uid + "sdkfasodifca").encode("utf-8")).hexdigest()
    return f"com.tuya.smart_mb_{app_device_id}_{digest}_{suffix}"
