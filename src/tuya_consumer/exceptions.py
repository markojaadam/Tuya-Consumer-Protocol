"""Exception hierarchy. Messages never contain passwords, SID, ECODE or payloads."""
from __future__ import annotations


class TuyaError(Exception):
    """Base class for every error raised by this library."""


class TuyaAPIError(TuyaError):
    """The Tuya server rejected a request."""

    def __init__(self, api: str, code: str = "unknown") -> None:
        self.api = api
        self.code = code
        super().__init__(f"Tuya API {api} failed (code={code})")


class TuyaSessionInvalidError(TuyaAPIError):
    """The SID was revoked or has expired; a fresh login is required."""


class TuyaAuthError(TuyaAPIError):
    """Automatic re-login failed. No further attempts are made until credentials are replaced."""


class TuyaProtocolError(TuyaError, ValueError):
    """A response or frame could not be verified, decrypted or parsed."""


class TuyaConnectionError(TuyaError):
    """HTTP or MQTT transport failure."""


class TuyaTimeoutError(TuyaConnectionError, TimeoutError):
    """An MQTT acknowledgement did not arrive in time."""
