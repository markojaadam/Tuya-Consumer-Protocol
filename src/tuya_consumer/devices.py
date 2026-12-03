"""Home and device discovery through the consumer HTTP API."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .exceptions import TuyaProtocolError
from .http_client import AsyncTuyaHTTPClient, TuyaHTTPClient
from .mqtt_auth import MQTTEndpoint

USER_INFO_API = "smartlife.m.user.info.get"
HOME_LIST_API = "m.life.home.space.list"
GROUP_DEVICE_LIST_API = "m.life.my.group.device.list"


@dataclass(frozen=True)
class Device:
    dev_id: str
    home_id: int
    name: str | None = None
    product_id: str | None = None
    local_key: str | None = field(default=None, repr=False)
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)


def _result_list(response: dict[str, Any], what: str) -> list[Any]:
    result = response.get("result")
    if not isinstance(result, list):
        raise TuyaProtocolError(f"Unexpected {what} result type")
    return result


def _home_ids(response: dict[str, Any]) -> list[int]:
    homes = _result_list(response, "home-list")
    return list(
        dict.fromkeys(
            int(h["gid"]) for h in homes if isinstance(h, dict) and h.get("gid")
        )
    )


def _valid_key(value: Any) -> str | None:
    if isinstance(value, str) and len(value.encode("utf-8")) in (16, 24, 32):
        return value
    return None


def _devices(response: dict[str, Any], home_id: int) -> list[Device]:
    return [
        Device(
            dev_id=str(item["devId"]),
            home_id=home_id,
            name=item.get("name"),
            product_id=item.get("productId"),
            local_key=_valid_key(item.get("localKey")),
            raw=item,
        )
        for item in _result_list(response, "device-list")
        if isinstance(item, dict) and item.get("devId")
    ]


def _match_key(devices: list[Device], device_id: str) -> str | None:
    """The localKey of ``device_id``, or None when it is not among ``devices``."""
    for device in devices:
        if device.dev_id == device_id:
            if device.local_key is None:
                raise TuyaProtocolError("Device returned a missing or invalid localKey")
            return device.local_key
    return None


def list_homes(client: TuyaHTTPClient) -> list[int]:
    return _home_ids(client.call(HOME_LIST_API, "1.0"))


async def async_list_homes(client: AsyncTuyaHTTPClient) -> list[int]:
    return _home_ids(await client.call(HOME_LIST_API, "1.0"))


def list_devices(client: TuyaHTTPClient, *, gid: int | None = None) -> list[Device]:
    """Devices of one home, or of all homes when ``gid`` is omitted."""
    found: list[Device] = []
    for home_id in [gid] if gid is not None else list_homes(client):
        response = client.call(GROUP_DEVICE_LIST_API, "2.2", payload={"gid": home_id})
        found.extend(_devices(response, home_id))
    return found


async def async_list_devices(
    client: AsyncTuyaHTTPClient, *, gid: int | None = None
) -> list[Device]:
    found: list[Device] = []
    for home_id in [gid] if gid is not None else await async_list_homes(client):
        response = await client.call(
            GROUP_DEVICE_LIST_API, "2.2", payload={"gid": home_id}
        )
        found.extend(_devices(response, home_id))
    return found


def find_local_key(
    client: TuyaHTTPClient, device_id: str, *, gid: int | None = None
) -> str:
    """Return a device's AES ``localKey``. Treat it as a secret.

    Homes are queried one at a time until the device is found.
    """
    for home_id in [gid] if gid is not None else list_homes(client):
        key = _match_key(list_devices(client, gid=home_id), device_id)
        if key is not None:
            return key
    raise LookupError(f"Device {device_id!r} not found in the accessible Tuya homes")


async def async_find_local_key(
    client: AsyncTuyaHTTPClient, device_id: str, *, gid: int | None = None
) -> str:
    for home_id in [gid] if gid is not None else await async_list_homes(client):
        key = _match_key(await async_list_devices(client, gid=home_id), device_id)
        if key is not None:
            return key
    raise LookupError(f"Device {device_id!r} not found in the accessible Tuya homes")


def discover_mqtt_endpoint(client: TuyaHTTPClient) -> MQTTEndpoint:
    return MQTTEndpoint.from_user_info(client.call(USER_INFO_API, "1.0").get("result"))


async def async_discover_mqtt_endpoint(client: AsyncTuyaHTTPClient) -> MQTTEndpoint:
    response = await client.call(USER_INFO_API, "1.0")
    return MQTTEndpoint.from_user_info(response.get("result"))
