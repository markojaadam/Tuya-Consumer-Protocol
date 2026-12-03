"""v0.1.2 compatibility: the names formerly defined here.

The values now live in ``profiles``, ``regions``, ``http_crypto``, ``auth`` and
``devices``. These are read-only aliases for the built-in ``TUYA_SMART`` profile;
reassigning them has no effect.
"""

from ._compat import DEFAULT_API_URL
from .auth import LOGIN_API, TOKEN_API
from .devices import GROUP_DEVICE_LIST_API, HOME_LIST_API, USER_INFO_API
from .http_crypto import SIGNED_FIELDS
from .profiles import _MINIAPP_VERSIONS, TUYA_SMART

APP_VERSION = TUYA_SMART.app_version
SDK_VERSION = TUYA_SMART.sdk_version
CLIENT_ID = TUYA_SMART.client_id
CH_KEY = TUYA_SMART.ch_key
PACKAGE = TUYA_SMART.package
CERT_FINGERPRINT = TUYA_SMART.cert_fingerprint
APP_SECRET_1, APP_SECRET_2 = TUYA_SMART.app_secrets
SIGNING_KEY = TUYA_SMART.signing_key
FIXED_RSA_SEED = TUYA_SMART.rsa_seed
MINIAPP_VERSIONS = dict(_MINIAPP_VERSIONS)
BIZ_DATA = dict(TUYA_SMART.biz_data)

__all__ = [
    "APP_SECRET_1",
    "APP_SECRET_2",
    "APP_VERSION",
    "BIZ_DATA",
    "CERT_FINGERPRINT",
    "CH_KEY",
    "CLIENT_ID",
    "DEFAULT_API_URL",
    "FIXED_RSA_SEED",
    "GROUP_DEVICE_LIST_API",
    "HOME_LIST_API",
    "LOGIN_API",
    "MINIAPP_VERSIONS",
    "PACKAGE",
    "SDK_VERSION",
    "SIGNED_FIELDS",
    "SIGNING_KEY",
    "TOKEN_API",
    "USER_INFO_API",
]
