"""Email login with an explicit or newly generated app installation identity.

New logins generate a random device ID unless a caller supplies an existing
identity (e.g. when renewing an expired SID).
Previously captured sessions may be loaded without logging in again.
Passwords, token, SID and ecode are never printed or included in exceptions.
"""
from __future__ import annotations

from typing import Any

import httpx

from .constants import DEFAULT_API_URL, LOGIN_API, TOKEN_API
from .exceptions import TuyaProtocolError
from .http_client import AsyncTuyaHTTPClient, TuyaHTTPClient
from .http_crypto import encrypt_password
from .identity import new_app_device_id
from .session import TuyaSession


def _token_fields(result: dict[str, Any]) -> tuple[str, str, str]:
    token = result.get("result")
    if not isinstance(token, dict):
        raise TuyaProtocolError("Login-token response is missing result")
    for name in ("token", "publicKey", "exponent"):
        if not isinstance(token.get(name), (str, int)):
            raise TuyaProtocolError(f"Login-token response missing {name}")
    return str(token["token"]), str(token["publicKey"]), str(token["exponent"])


def _finish_login(result: dict[str, Any], *, device_id: str, api_url: str, country_code: str) -> TuyaSession:
    auth = result.get("result")
    if not isinstance(auth, dict) or not auth.get("sid") or not auth.get("ecode"):
        raise TuyaProtocolError("Login result missing sid/ecode")
    return TuyaSession(
        sid=str(auth["sid"]), ecode=str(auth["ecode"]),
        device_id=device_id, api_url=api_url, country_code=country_code,
    )


def authenticate(
    username: str, password: str, *, country_code: str = "36",
    api_url: str = DEFAULT_API_URL,
    http: httpx.Client | None = None,
    device_id: str | None = None,
) -> TuyaSession:
    """Log in with a new random app identity, or reuse an existing one.

    For normal first-time logins, omit device_id. Reauthentication passes the
    original session.device_id to retain the same app installation identity.
    """
    if not username or not password:
        raise ValueError("Nonempty username and password are required")
    if device_id is None:
        device_id = new_app_device_id()
    elif not device_id:
        raise ValueError("device_id must be nonempty")
    with TuyaHTTPClient(api_url=api_url, device_id=device_id, http=http) as client:
        token_result = client.call(
            TOKEN_API, "2.0", payload={"countryCode": country_code, "isUid": False, "username": username},
            session_required=False,
        )
        token, public_key, exponent = _token_fields(token_result)
        encrypted_password = encrypt_password(password, public_key, exponent)
        login_result = client.call(
            LOGIN_API, "3.0", payload={
                "countryCode": country_code, "email": username, "passwd": encrypted_password,
                "options": '{"group": 1,"mfaCode": ""}',
                "token": token, "ifencrypt": 1,
            }, session_required=False,
        )
        return _finish_login(login_result, device_id=device_id, api_url=api_url, country_code=country_code)


async def async_authenticate(
    username: str, password: str, *, country_code: str = "36",
    api_url: str = DEFAULT_API_URL,
    http: httpx.AsyncClient | None = None,
    device_id: str | None = None,
) -> TuyaSession:
    """asyncio equivalent of authenticate; optionally reuse an app identity."""
    if not username or not password:
        raise ValueError("Nonempty username and password are required")
    if device_id is None:
        device_id = new_app_device_id()
    elif not device_id:
        raise ValueError("device_id must be nonempty")
    async with AsyncTuyaHTTPClient(api_url=api_url, device_id=device_id, http=http) as client:
        token_result = await client.call(
            TOKEN_API, "2.0", payload={"countryCode": country_code, "isUid": False, "username": username},
            session_required=False,
        )
        token, public_key, exponent = _token_fields(token_result)
        encrypted_password = encrypt_password(password, public_key, exponent)
        login_result = await client.call(
            LOGIN_API, "3.0", payload={
                "countryCode": country_code, "email": username, "passwd": encrypted_password,
                "options": '{"group": 1,"mfaCode": ""}',
                "token": token, "ifencrypt": 1,
            }, session_required=False,
        )
        return _finish_login(login_result, device_id=device_id, api_url=api_url, country_code=country_code)
