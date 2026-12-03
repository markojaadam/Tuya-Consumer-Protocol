"""Application metadata observed in the Tuya Smart Android 7.10.x client.

These constants describe the *public Android application*, not user credentials.
They can change with app versions; keep the protocol adapter versioned.
"""
from __future__ import annotations

import json

DEFAULT_API_URL = "https://a1.tuyaeu.com/api.json"
APP_VERSION = "7.10.6"
SDK_VERSION = "7.10.0"
CLIENT_ID = "3cxxt3au9x33ytvq3h9j"
CH_KEY = "3f7060ea"
PACKAGE = "com.tuya.smart"
CERT_FINGERPRINT = (
    "93:21:9F:C2:73:E2:20:0F:4A:DE:E5:F7:19:1D:C6:56:"
    "BA:2A:2D:7B:2F:F5:D2:4C:D5:5C:4B:61:55:00:1E:40"
)
APP_SECRET_1 = "f3hd7pet4p83kemjdf5wqsa5tavrv579"
APP_SECRET_2 = "5gdtanjtf38vyxkqh87cjwfcqjhvjjqa"
SIGNING_KEY = f"{PACKAGE}_{CERT_FINGERPRINT}_{APP_SECRET_1}_{APP_SECRET_2}".encode("ascii")

TOKEN_API = "smartlife.m.user.username.token.get"
LOGIN_API = "smartlife.m.user.email.password.login"
USER_INFO_API = "smartlife.m.user.info.get"
HOME_LIST_API = "m.life.home.space.list"
GROUP_DEVICE_LIST_API = "m.life.my.group.device.list"

SIGNED_FIELDS = frozenset({
    "a", "appVersion", "chKey", "clientId", "deviceId", "et", "lang", "os",
    "postData", "requestId", "sid", "time", "ttid", "v",
})
# Android FixedSecureRandom used by the observed password RSA implementation.
FIXED_RSA_SEED = bytes.fromhex("aafd12f659cae63489b479e5076ddec2f06cb58f")
MINIAPP_VERSIONS = {
    "AIKit": "2.1.9", "AIStreamKit": "2.2.14", "AVideoKit": "1.0.9",
    "BaseKit": "3.40.3", "BizKit": "4.33.6", "CategoryCommonBizKit": "6.4.1",
    "DeviceKit": "7.9.9", "HealthKit": "7.9.4", "HomeKit": "3.23.4",
    "IPCKit": "7.10.2", "LightKit": "1.0.19", "MapKit": "7.10.1",
    "MediaKit": "3.7.0", "MediaPlayerKit": "1.0.34", "MiniKit": "3.36.1",
    "P2PKit": "7.7.6", "PlayNetKit": "7.10.0", "SweeperKit": "2.0.0",
    "ThirdAuthKit": "1.0.15", "ThirdPartyDeviceKit": "1.0.0-rc.4",
    "WearKit": "3.3.2", "container": "3.51.24",
}
# This data mirrors a captured Android request; not a generic device SDK.
BIZ_DATA = {
    "brand": "google", "customDomainSupport": "1",
    "miniappVersion": json.dumps(MINIAPP_VERSIONS, separators=(",", ":")),
    "nd": "1", "sdkInt": "29",
}
