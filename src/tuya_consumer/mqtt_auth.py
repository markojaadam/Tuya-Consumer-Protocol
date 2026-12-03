"""MQTT broker endpoint, password and client ID."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any

from .exceptions import TuyaProtocolError
from .profiles import TUYA_SMART, AppProfile

_CLIENT_ID_SALT = "sdkfasodifca"


@dataclass(frozen=True)
class MQTTEndpoint:
    host: str
    port: int
    uid: str

    @classmethod
    def from_user_info(cls, result: Any) -> MQTTEndpoint:
        domain = result.get("domain") if isinstance(result, dict) else None
        if not isinstance(domain, dict):
            raise TuyaProtocolError("User info is missing domain metadata")
        host = domain.get("mobileMqttsUrl")
        uid = result.get("id")
        if not isinstance(host, str) or not host or not isinstance(uid, str) or not uid:
            raise TuyaProtocolError("User info is missing the MQTT endpoint and/or UID")
        try:
            port = int(domain.get("mqttsPort", 8883))
        except (TypeError, ValueError) as exc:
            raise TuyaProtocolError("Invalid MQTT port") from exc
        if not 0 < port <= 65535:
            raise TuyaProtocolError("Invalid MQTT port")
        return cls(host, port, uid)


def mqtt_password(ecode: str) -> str:
    """``MD5(ecode)`` hex digest, characters 8..24."""
    if not ecode:
        raise ValueError("ecode is required")
    return hashlib.md5(ecode.encode("utf-8")).hexdigest()[8:24]


def make_client_id(
    app_device_id: str, uid: str, suffix: str, *, profile: AppProfile = TUYA_SMART
) -> str:
    """Use a unique suffix so an existing app connection is not disconnected."""
    if not re.fullmatch(r"[A-Za-z0-9-]+", suffix):
        raise ValueError("MQTT client suffix must be nonempty alphanumeric/hyphens")
    digest = hashlib.md5((uid + _CLIENT_ID_SALT).encode("utf-8")).hexdigest()
    return f"{profile.package}_mb_{app_device_id}_{digest}_{suffix}"
