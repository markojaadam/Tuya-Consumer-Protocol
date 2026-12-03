"""Email + password login. MFA and phone-number accounts are not supported."""

from __future__ import annotations

from typing import Any

import httpx

from ._compat import DEFAULT_API_URL, DEFAULT_COUNTRY_CODE, warn_legacy
from .exceptions import TuyaProtocolError
from .http_client import AsyncTuyaHTTPClient, TuyaHTTPClient
from .http_crypto import encrypt_password
from .identity import new_app_device_id
from .profiles import TUYA_SMART, AppProfile, ClientInfo
from .regions import resolve_api_url
from .session import TuyaSession

TOKEN_API = "smartlife.m.user.username.token.get"
LOGIN_API = "smartlife.m.user.email.password.login"


def _check_input(
    username: str, password: str, country_code: str, device_id: str | None
) -> str:
    if not username or not password:
        raise ValueError("Nonempty username and password are required")
    if not country_code:
        raise ValueError(
            "country_code is required (international dialling code, e.g. '1')"
        )
    if device_id is None:
        return new_app_device_id()
    if not device_id:
        raise ValueError("device_id must be nonempty")
    return device_id


def _target(
    country_code: str | None, region: str | None, api_url: str | None
) -> tuple[str, str]:
    """Resolve the country code and endpoint, including the v0.1.2 defaults."""
    if country_code is None:
        if region is not None:
            raise ValueError("country_code is required together with region")
        warn_legacy("Relying on the default country_code '36' is deprecated")
        country_code = DEFAULT_COUNTRY_CODE
    if region is None and api_url is None:
        warn_legacy(
            "Relying on the default EU endpoint is deprecated; pass region or api_url"
        )
        api_url = DEFAULT_API_URL
    return country_code, resolve_api_url(region, api_url)


def _token_payload(username: str, country_code: str) -> dict[str, Any]:
    return {"countryCode": country_code, "isUid": False, "username": username}


def _login_payload(
    token_response: dict[str, Any],
    username: str,
    password: str,
    country_code: str,
    profile: AppProfile,
) -> dict[str, Any]:
    token = token_response.get("result")
    if not isinstance(token, dict):
        raise TuyaProtocolError("Login-token response is missing result")
    for name in ("token", "publicKey", "exponent"):
        if not isinstance(token.get(name), (str, int)):
            raise TuyaProtocolError(f"Login-token response is missing {name}")
    encrypted = encrypt_password(
        password, str(token["publicKey"]), str(token["exponent"]), profile=profile
    )
    return {
        "countryCode": country_code,
        "email": username,
        "passwd": encrypted,
        "options": '{"group": 1,"mfaCode": ""}',
        "token": str(token["token"]),
        "ifencrypt": 1,
    }


def _session(
    response: dict[str, Any],
    *,
    device_id: str,
    api_url: str,
    country_code: str,
    profile: AppProfile,
) -> TuyaSession:
    result = response.get("result")
    if not isinstance(result, dict) or not result.get("sid") or not result.get("ecode"):
        raise TuyaProtocolError("Login result is missing sid/ecode")
    return TuyaSession(
        sid=str(result["sid"]),
        ecode=str(result["ecode"]),
        device_id=device_id,
        api_url=api_url,
        country_code=country_code,
        profile=profile.name,
        client_id=profile.client_id,
        ch_key=profile.ch_key,
        app_version=profile.app_version,
        sdk_version=profile.sdk_version,
    )


def authenticate(
    username: str,
    password: str,
    *,
    country_code: str | None = None,
    region: str | None = None,
    api_url: str | None = None,
    device_id: str | None = None,
    profile: AppProfile = TUYA_SMART,
    client_info: ClientInfo | None = None,
    http: httpx.Client | None = None,
) -> TuyaSession:
    """Log in and return a session. Pass ``country_code`` and ``region`` or ``api_url``.

    Omit ``device_id`` for a new, independent app identity. Pass
    ``session.device_id`` to renew an existing one.
    """
    country_code, url = _target(country_code, region, api_url)
    device_id = _check_input(username, password, country_code, device_id)
    with TuyaHTTPClient(
        api_url=url,
        device_id=device_id,
        profile=profile,
        client_info=client_info,
        http=http,
    ) as client:
        token = client.call(
            TOKEN_API,
            "2.0",
            payload=_token_payload(username, country_code),
            session_required=False,
        )
        response = client.call(
            LOGIN_API,
            "3.0",
            payload=_login_payload(token, username, password, country_code, profile),
            session_required=False,
        )
    return _session(
        response,
        device_id=device_id,
        api_url=url,
        country_code=country_code,
        profile=profile,
    )


async def async_authenticate(
    username: str,
    password: str,
    *,
    country_code: str | None = None,
    region: str | None = None,
    api_url: str | None = None,
    device_id: str | None = None,
    profile: AppProfile = TUYA_SMART,
    client_info: ClientInfo | None = None,
    http: httpx.AsyncClient | None = None,
) -> TuyaSession:
    """asyncio counterpart of ``authenticate``."""
    country_code, url = _target(country_code, region, api_url)
    device_id = _check_input(username, password, country_code, device_id)
    async with AsyncTuyaHTTPClient(
        api_url=url,
        device_id=device_id,
        profile=profile,
        client_info=client_info,
        http=http,
    ) as client:
        token = await client.call(
            TOKEN_API,
            "2.0",
            payload=_token_payload(username, country_code),
            session_required=False,
        )
        response = await client.call(
            LOGIN_API,
            "3.0",
            payload=_login_payload(token, username, password, country_code, profile),
            session_required=False,
        )
    return _session(
        response,
        device_id=device_id,
        api_url=url,
        country_code=country_code,
        profile=profile,
    )
