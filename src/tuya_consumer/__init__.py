"""Unofficial Tuya Smart consumer API + MQTT 2.3 protocol toolkit."""

from . import constants  # noqa: F401  (preloaded for v0.1.2 consumers)
from .auth import authenticate, async_authenticate
from .devices import (
    Device,
    async_discover_mqtt_endpoint,
    async_find_local_key,
    async_list_devices,
    async_list_homes,
    discover_mqtt_endpoint,
    find_local_key,
    list_devices,
    list_homes,
)
from .exceptions import (
    TuyaAPIError,
    TuyaAuthError,
    TuyaConnectionError,
    TuyaError,
    TuyaProtocolError,
    TuyaSessionInvalidError,
    TuyaTimeoutError,
)
from .exceptions import (
    TuyaDecryptError,
    TuyaHTTPConnectError,
    TuyaHTTPError,
    TuyaHTTPStatusError,
    TuyaHTTPTimeoutError,
    TuyaHTTPTransportError,
    TuyaMQTTConnectError,
    TuyaMQTTConnectTimeoutError,
    TuyaRejectedError,
    TuyaResponseError,
)
from .http_client import AsyncTuyaHTTPClient, TuyaCredentials, TuyaHTTPClient
from .http_crypto import (
    decrypt_response_payload,
    derive_aes_key,
    encrypt_post_data,
    encrypt_password,
    sign_request,
    verify_response_signature,
)
from .identity import new_app_device_id
from .mqtt23 import MQTT23Frame, SandO, decode_frame, encode_frame
from .mqtt_auth import MQTTEndpoint, make_client_id, mqtt_password
from .mqtt_transport import TuyaMQTTClient
from .profiles import TUYA_SMART, AppProfile, ClientInfo, get_profile, register_profile
from .regions import REGIONS
from .session import TuyaSession

__version__ = "0.2.0"

__all__ = [
    "TuyaMQTTConnectTimeoutError",
    "TuyaDecryptError",
    "TuyaHTTPConnectError",
    "TuyaHTTPError",
    "TuyaHTTPStatusError",
    "TuyaHTTPTimeoutError",
    "TuyaHTTPTransportError",
    "TuyaMQTTConnectError",
    "TuyaRejectedError",
    "TuyaResponseError",
    "AppProfile",
    "AsyncTuyaHTTPClient",
    "ClientInfo",
    "Device",
    "MQTT23Frame",
    "MQTTEndpoint",
    "REGIONS",
    "SandO",
    "TUYA_SMART",
    "TuyaAPIError",
    "TuyaAuthError",
    "TuyaConnectionError",
    "TuyaCredentials",
    "TuyaError",
    "TuyaHTTPClient",
    "TuyaMQTTClient",
    "TuyaProtocolError",
    "TuyaSession",
    "TuyaSessionInvalidError",
    "TuyaTimeoutError",
    "async_authenticate",
    "async_discover_mqtt_endpoint",
    "async_find_local_key",
    "async_list_devices",
    "async_list_homes",
    "authenticate",
    "decode_frame",
    "decrypt_response_payload",
    "derive_aes_key",
    "discover_mqtt_endpoint",
    "encode_frame",
    "encrypt_password",
    "encrypt_post_data",
    "find_local_key",
    "get_profile",
    "list_devices",
    "list_homes",
    "make_client_id",
    "mqtt_password",
    "new_app_device_id",
    "register_profile",
    "sign_request",
    "verify_response_signature",
    "__version__",
]
