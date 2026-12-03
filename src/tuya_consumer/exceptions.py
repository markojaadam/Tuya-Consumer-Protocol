"""Exception hierarchy. Messages never contain passwords, SID, ECODE or payloads.

Several classes also inherit from the exception that v0.1.2 raised in the same
situation, so existing ``except`` clauses keep matching.
"""

from __future__ import annotations

import httpx
from cryptography.exceptions import InvalidTag


class TuyaError(Exception):
    """Base class for every error raised by this library."""


class TuyaAPIError(TuyaError, RuntimeError):
    """The Tuya server rejected a request."""

    def __init__(self, api: str, code: str = "unknown") -> None:
        self.api = api
        self.code = code
        super().__init__(f"Tuya API {api} failed (code={code})")


class TuyaSessionInvalidError(TuyaAPIError):
    """The SID was revoked or has expired; a fresh login is required."""


class TuyaAuthError(TuyaAPIError):
    """Automatic re-login was rejected.

    Raised without a new attempt until the cool-down ends or credentials are replaced.
    """


class TuyaProtocolError(TuyaError, ValueError):
    """A response or frame could not be verified, decrypted or parsed."""


class TuyaResponseError(TuyaProtocolError, TuyaAPIError):
    """The server answered with something that is not a Tuya API response."""


class TuyaDecryptError(TuyaProtocolError, InvalidTag):
    """AES-GCM authentication failed: wrong key or corrupted data."""


class TuyaConnectionError(TuyaError, RuntimeError):
    """HTTP or MQTT transport failure."""


class TuyaTimeoutError(TuyaConnectionError, TimeoutError):
    """An acknowledgement did not arrive in time."""


class TuyaRejectedError(TuyaTimeoutError):
    """The MQTT broker refused the connection or a subscription.

    A subclass of ``TuyaTimeoutError`` because v0.1.2 reported refusals as timeouts.
    """


class TuyaMQTTConnectError(TuyaConnectionError, OSError):
    """The MQTT broker could not be reached (DNS, TCP or TLS failure)."""


class TuyaMQTTConnectTimeoutError(TuyaMQTTConnectError, TuyaTimeoutError):
    """Reaching the MQTT broker timed out."""


class TuyaHTTPError(TuyaConnectionError, httpx.HTTPError):
    """An HTTP request failed."""

    def __init__(self, message: str) -> None:
        httpx.HTTPError.__init__(self, message)


class TuyaHTTPTransportError(TuyaHTTPError, httpx.TransportError):
    """No HTTP response was received."""


class TuyaHTTPConnectError(TuyaHTTPTransportError, httpx.ConnectError):
    """The HTTP connection could not be established."""


class TuyaHTTPTimeoutError(
    TuyaHTTPTransportError, TuyaTimeoutError, httpx.TimeoutException
):
    """The HTTP request timed out."""


class TuyaHTTPStatusError(TuyaHTTPError, httpx.HTTPStatusError):
    """The server returned a non-success HTTP status; see ``response``."""

    def __init__(
        self, message: str, *, request: httpx.Request, response: httpx.Response
    ) -> None:
        httpx.HTTPStatusError.__init__(
            self, message, request=request, response=response
        )
