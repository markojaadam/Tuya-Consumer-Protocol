"""Unofficial Tuya Smart consumer API + MQTT 2.3 protocol toolkit."""
from .auth import authenticate, async_authenticate
from .devices import (
    Device, async_discover_mqtt_endpoint, async_find_local_key, async_list_devices,
    async_list_homes, discover_mqtt_endpoint, find_local_key, list_devices, list_homes,
)
from .exceptions import (
    TuyaAPIError, TuyaAuthError, TuyaConnectionError, TuyaError, TuyaProtocolError,
    TuyaSessionInvalidError, TuyaTimeoutError,
)
from .http_client import AsyncTuyaHTTPClient, TuyaCredentials, TuyaHTTPClient
from .http_crypto import (
    decrypt_response_payload, derive_aes_key, encrypt_post_data,
    encrypt_password, sign_request, verify_response_signature,
)
from .identity import new_app_device_id
from .mqtt23 import MQTT23Frame, SandO, decode_frame, encode_frame
from .mqtt_auth import MQTTEndpoint, make_client_id, mqtt_password
from .mqtt_transport import TuyaMQTTClient
from .profiles import TUYA_SMART, AppProfile, ClientInfo, get_profile, register_profile
from .regions import REGIONS
from .session import TuyaSession

__all__ = [
    "Device", "async_list_devices", "async_list_homes", "list_devices", "list_homes",
    "TuyaAuthError",
    "REGIONS", "TUYA_SMART", "AppProfile", "ClientInfo", "get_profile", "register_profile",
    "TuyaConnectionError", "TuyaError", "TuyaProtocolError", "TuyaTimeoutError",
    "AsyncTuyaHTTPClient", "MQTT23Frame", "MQTTEndpoint", "SandO",
    "TuyaAPIError", "TuyaCredentials", "TuyaHTTPClient", "TuyaMQTTClient", "TuyaSession", "TuyaSessionInvalidError",
    "async_authenticate", "async_discover_mqtt_endpoint", "async_find_local_key",
    "authenticate", "decode_frame", "decrypt_response_payload",
    "derive_aes_key", "discover_mqtt_endpoint", "encode_frame", "encrypt_password",
    "encrypt_post_data", "find_local_key", "make_client_id", "mqtt_password",
    "new_app_device_id", "sign_request", "verify_response_signature",
]
__version__ = "0.1.2"
