"""Minimal user/home/device discovery through the existing consumer HTTP API."""
from __future__ import annotations

from typing import Any

from .exceptions import TuyaProtocolError
from .http_client import AsyncTuyaHTTPClient, TuyaHTTPClient
from .mqtt_auth import MQTTEndpoint

USER_INFO_API = "smartlife.m.user.info.get"
HOME_LIST_API = "m.life.home.space.list"
GROUP_DEVICE_LIST_API = "m.life.my.group.device.list"


def _homes(data: dict[str, Any]) -> list[int]:
    result = data.get("result")
    if not isinstance(result, list):
        raise TuyaProtocolError("Unexpected home-list result type")
    return [int(home["gid"]) for home in result if isinstance(home, dict) and home.get("gid")]


def _local_key(devices: dict[str, Any], device_id: str) -> str | None:
    result = devices.get("result")
    if not isinstance(result, list):
        raise TuyaProtocolError("Unexpected group-device-list result type")
    for dev in result:
        if isinstance(dev, dict) and str(dev.get("devId")) == device_id:
            key = dev.get("localKey")
            if not isinstance(key, str) or len(key.encode("utf-8")) not in (16, 24, 32):
                raise TuyaProtocolError("Device returned missing/invalid localKey")
            return key
    return None


def discover_mqtt_endpoint(client: TuyaHTTPClient) -> MQTTEndpoint:
    return MQTTEndpoint.from_user_info(client.call(USER_INFO_API, "1.0")["result"])


async def async_discover_mqtt_endpoint(client: AsyncTuyaHTTPClient) -> MQTTEndpoint:
    return MQTTEndpoint.from_user_info((await client.call(USER_INFO_API, "1.0"))["result"])


def find_local_key(client: TuyaHTTPClient, device_id: str, *, gid: int | None = None) -> str:
    """Get device AES localKey from account-owned homes; no value is logged."""
    gids = [gid] if gid is not None else _homes(client.call(HOME_LIST_API, "1.0"))
    for group_id in dict.fromkeys(gids):
        found = _local_key(
            client.call(GROUP_DEVICE_LIST_API, "2.2", payload={"gid": group_id}), device_id
        )
        if found:
            return found
    raise LookupError(f"Device {device_id!r} not found in accessible Tuya homes")


async def async_find_local_key(
    client: AsyncTuyaHTTPClient, device_id: str, *, gid: int | None = None
) -> str:
    gids = [gid] if gid is not None else _homes(await client.call(HOME_LIST_API, "1.0"))
    for group_id in dict.fromkeys(gids):
        found = _local_key(
            await client.call(GROUP_DEVICE_LIST_API, "2.2", payload={"gid": group_id}), device_id
        )
        if found:
            return found
    raise LookupError(f"Device {device_id!r} not found in accessible Tuya homes")
