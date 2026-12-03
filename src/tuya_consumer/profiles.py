"""Application identity and client metadata sent to the Tuya consumer API.

``TUYA_SMART`` describes the Tuya Smart Android 7.10.x application. The values
identify that application, not any user. They may stop working when Tuya
changes its app. To target another app or version, build your own ``AppProfile``
and register it with ``register_profile``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class AppProfile:
    name: str
    package: str
    client_id: str
    ch_key: str
    app_version: str
    sdk_version: str
    cert_fingerprint: str = field(repr=False)
    app_secrets: tuple[str, str] = field(repr=False)
    rsa_seed: bytes = field(repr=False)  # padding bytes used by the app's password RSA
    biz_data: Mapping[str, str] = field(default_factory=dict, repr=False)
    ttid: str = "international"
    app_rn_version: str = "7.8"
    channel: str = "oem"

    @property
    def signing_key(self) -> bytes:
        parts = (self.package, self.cert_fingerprint, *self.app_secrets)
        return "_".join(parts).encode("ascii")


@dataclass(frozen=True)
class ClientInfo:
    """Handset metadata sent with each request. Override to match your locale."""

    lang: str = "en_US"
    time_zone: str = "America/New_York"
    platform: str = "Pixel 4 XL"
    os_release: str = "10"


_MINIAPP_VERSIONS = {
    "AIKit": "2.1.9",
    "AIStreamKit": "2.2.14",
    "AVideoKit": "1.0.9",
    "BaseKit": "3.40.3",
    "BizKit": "4.33.6",
    "CategoryCommonBizKit": "6.4.1",
    "DeviceKit": "7.9.9",
    "HealthKit": "7.9.4",
    "HomeKit": "3.23.4",
    "IPCKit": "7.10.2",
    "LightKit": "1.0.19",
    "MapKit": "7.10.1",
    "MediaKit": "3.7.0",
    "MediaPlayerKit": "1.0.34",
    "MiniKit": "3.36.1",
    "P2PKit": "7.7.6",
    "PlayNetKit": "7.10.0",
    "SweeperKit": "2.0.0",
    "ThirdAuthKit": "1.0.15",
    "ThirdPartyDeviceKit": "1.0.0-rc.4",
    "WearKit": "3.3.2",
    "container": "3.51.24",
}

TUYA_SMART = AppProfile(
    name="tuya_smart",
    package="com.tuya.smart",
    client_id="3cxxt3au9x33ytvq3h9j",
    ch_key="3f7060ea",
    app_version="7.10.6",
    sdk_version="7.10.0",
    cert_fingerprint=(
        "93:21:9F:C2:73:E2:20:0F:4A:DE:E5:F7:19:1D:C6:56:"
        "BA:2A:2D:7B:2F:F5:D2:4C:D5:5C:4B:61:55:00:1E:40"
    ),
    app_secrets=(
        "f3hd7pet4p83kemjdf5wqsa5tavrv579",
        "5gdtanjtf38vyxkqh87cjwfcqjhvjjqa",
    ),
    rsa_seed=bytes.fromhex("aafd12f659cae63489b479e5076ddec2f06cb58f"),
    biz_data={
        "brand": "google",
        "customDomainSupport": "1",
        "miniappVersion": json.dumps(_MINIAPP_VERSIONS, separators=(",", ":")),
        "nd": "1",
        "sdkInt": "29",
    },
)

_PROFILES: dict[str, AppProfile] = {TUYA_SMART.name: TUYA_SMART}


def register_profile(profile: AppProfile) -> None:
    """Make a custom profile resolvable by the name stored in saved sessions."""
    _PROFILES[profile.name] = profile


def get_profile(name: str) -> AppProfile:
    try:
        return _PROFILES[name]
    except KeyError:
        raise ValueError(
            f"Unknown app profile {name!r}; call register_profile() first"
        ) from None
