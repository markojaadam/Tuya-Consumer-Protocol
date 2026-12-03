"""Sync + asyncio Tuya Smart consumer HTTP clients (et=3).

Authentication is separate (auth.py). Both clients support the original
`tuya_session.json` and expose a generic call method for raw Tuya APIs.
"""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
import inspect
import threading
import json
import time
from typing import Any
from urllib.parse import urlencode
import uuid

import httpx

from .exceptions import (
    TuyaAPIError,
    TuyaConnectionError,
    TuyaProtocolError,
    TuyaSessionInvalidError,
)
from .constants import (
    APP_VERSION, BIZ_DATA, CH_KEY, CLIENT_ID, DEFAULT_API_URL,
    SDK_VERSION,
)
from .http_crypto import (
    decrypt_response_payload, derive_aes_key, encrypt_post_data,
    sign_request, verify_response_signature,
)
from .identity import new_app_device_id
from .session import TuyaSession


@dataclass(frozen=True, repr=False)
class TuyaCredentials:
    """Login secrets provided by the host app, not serialized with TuyaSession."""

    username: str
    password: str

    def __post_init__(self) -> None:
        if not self.username or not self.password:
            raise ValueError("Username and password must be nonempty")

    def __repr__(self) -> str:
        return "TuyaCredentials(REDACTED)"


SESSION_INVALID_CODES = frozenset({"USER_SESSION_INVALID"})


def _response_error(api: str, payload: dict[str, Any]) -> TuyaAPIError:
    raw_code = payload.get("errorCode") or payload.get("code") or "unknown"
    code = str(raw_code)
    if code.upper() in SESSION_INVALID_CODES:
        return TuyaSessionInvalidError(api, code)
    return TuyaAPIError(api, code)


@dataclass(frozen=True)
class RequestContext:
    api: str
    version: str
    params: dict[str, str]
    key: bytes


def build_request(
    api: str,
    version: str,
    *,
    device_id: str,
    sid: str | None = None,
    ecode: str | None = None,
    payload: Any = None,
    request_id: str | None = None,
    timestamp: int | None = None,
    app_version: str = APP_VERSION,
    sdk_version: str = SDK_VERSION,
    client_id: str = CLIENT_ID,
    ch_key: str = CH_KEY,
) -> RequestContext:
    """Build a signed HTTP request; injectable ID/time facilitate fixtures."""
    if (sid is None) != (ecode is None):
        raise ValueError("sid and ecode must be supplied together")
    rid = request_id or str(uuid.uuid4())
    key = derive_aes_key(rid, ecode)
    params: dict[str, str] = {
        "appVersion": app_version,
        "appRnVersion": "7.8",
        "channel": "oem",
        "deviceId": device_id,
        "chKey": ch_key,
        "osSystem": "10",
        "ttid": "international",
        "et": "3",
        "nd": "1",
        "sdkVersion": sdk_version,
        "platform": "Pixel 4 XL",
        "requestId": rid,
        "lang": "en_US",
        "a": api,
        "clientId": client_id,
        "os": "Android",
        "timeZoneId": "America/New_York",  # observed app request metadata
        "cp": "gzip",
        "v": version,
        "deviceCoreVersion": sdk_version,
        "bizData": json.dumps(BIZ_DATA, ensure_ascii=False, separators=(",", ":")),
        "time": str(int(time.time()) if timestamp is None else timestamp),
    }
    if sid is not None:
        params["sid"] = sid
    if payload is not None:
        params["postData"] = encrypt_post_data(payload, key)
    params["sign"] = sign_request(params)
    return RequestContext(api=api, version=version, params=params, key=key)


def parse_response(response: httpx.Response, context: RequestContext) -> dict[str, Any]:
    if not response.is_success:
        raise TuyaConnectionError(f"Tuya API {context.api}: HTTP {response.status_code}")
    try:
        envelope = response.json()
    except ValueError as exc:
        raise TuyaProtocolError(f"Tuya API {context.api}: non-JSON response") from exc
    if not isinstance(envelope, dict):
        raise TuyaProtocolError(f"Tuya API {context.api}: invalid envelope")
    if not all(field in envelope for field in ("t", "sign", "result")):
        # Authentication failures may arrive as plain, *unsigned* JSON (no
        # encrypted result/sign), unlike a successful API response.
        raise _response_error(context.api, envelope)
    verify_response_signature(envelope, context.key)
    plain = decrypt_response_payload(
        envelope["result"], context.key,
        gzipped=response.headers.get("x-content-compress", "").lower() == "gzip",
    )
    if not isinstance(plain, dict):
        raise TuyaProtocolError(f"Tuya API {context.api}: invalid result")
    if plain.get("success") is not True:
        raise _response_error(context.api, plain)
    return plain


def _headers(request_id: str, app_version: str, sdk_version: str) -> dict[str, str]:
    return {
        "user-agent": f"Thing-UA=APP/Android/{app_version}/SDK/{sdk_version}",
        "x-client-trace-id": request_id,
        "content-type": "application/x-www-form-urlencoded",
        "accept-encoding": "gzip",
    }


class TuyaHTTPClient:
    """Minimal sync API client. New clients get unique identities by default."""

    def __init__(
        self, *, session: TuyaSession | None = None,
        api_url: str = DEFAULT_API_URL,
        device_id: str | None = None,
        http: httpx.Client | None = None,
        credentials: TuyaCredentials | None = None,
        on_session_updated: Callable[[TuyaSession], None] | None = None,
    ) -> None:
        if session and device_id and session.device_id != device_id:
            raise ValueError("Device identity must match the loaded TuyaSession")
        self.session = session
        self.device_id = session.device_id if session else (device_id or new_app_device_id())
        self.api_url = session.api_url if session else api_url
        self._http = http or httpx.Client(timeout=30, follow_redirects=False)
        self._owns_http = http is None
        self._credentials = credentials
        self._on_session_updated = on_session_updated
        self._reauth_lock = threading.Lock()

    def _reauthenticate(self, failed_session: TuyaSession) -> None:
        with self._reauth_lock:
            if self.session is not failed_session:
                return  # Another caller has already replaced this session.
            if self._credentials is None:
                raise TuyaSessionInvalidError(
                    "authentication", "USER_SESSION_INVALID (credentials not configured)"
                )
            from .auth import authenticate
            updated = authenticate(
                self._credentials.username, self._credentials.password,
                country_code=failed_session.country_code,
                api_url=failed_session.api_url, http=self._http,
                device_id=failed_session.device_id,
            )
            self.session = updated
            self.device_id = updated.device_id
            self.api_url = updated.api_url
            if self._on_session_updated is not None:
                self._on_session_updated(updated)

    def call(
        self, api: str, version: str, *, payload: Any = None,
        session_required: bool = True,
    ) -> dict[str, Any]:
        if session_required and self.session is None:
            raise ValueError("This API requires an authenticated session")
        for attempt in range(2):
            session = self.session if session_required else None
            context = build_request(
                api, version, payload=payload, device_id=self.device_id,
                sid=session.sid if session else None, ecode=session.ecode if session else None,
                app_version=session.app_version if session else APP_VERSION,
                sdk_version=session.sdk_version if session else SDK_VERSION,
                client_id=session.client_id if session else CLIENT_ID,
                ch_key=session.ch_key if session else CH_KEY,
            )
            try:
                response = self._http.post(
                    self.api_url, headers=_headers(
                        context.params["requestId"], context.params["appVersion"], context.params["sdkVersion"]
                    ),
                    content=urlencode(context.params).encode("ascii"),
                )
            except httpx.HTTPError as exc:
                raise TuyaConnectionError(f"Tuya API {api}: {type(exc).__name__}") from exc
            try:
                return parse_response(response, context)
            except TuyaSessionInvalidError:
                if attempt or not session_required or session is None or self._credentials is None:
                    raise
                self._reauthenticate(session)
        raise AssertionError("unreachable")

    def close(self) -> None:
        if self._owns_http:
            self._http.close()

    def __enter__(self) -> TuyaHTTPClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


class AsyncTuyaHTTPClient:
    """asyncio HTTP client sharing exactly the same wire crypto and metadata."""

    def __init__(
        self, *, session: TuyaSession | None = None,
        api_url: str = DEFAULT_API_URL,
        device_id: str | None = None,
        http: httpx.AsyncClient | None = None,
        credentials: TuyaCredentials | None = None,
        on_session_updated: Callable[[TuyaSession], Awaitable[None] | None] | None = None,
    ) -> None:
        if session and device_id and session.device_id != device_id:
            raise ValueError("Device identity must match the loaded TuyaSession")
        self.session = session
        self.device_id = session.device_id if session else (device_id or new_app_device_id())
        self.api_url = session.api_url if session else api_url
        self._http = http or httpx.AsyncClient(timeout=30, follow_redirects=False)
        self._owns_http = http is None
        self._credentials = credentials
        self._on_session_updated = on_session_updated
        self._reauth_lock = asyncio.Lock()

    async def _reauthenticate(self, failed_session: TuyaSession) -> None:
        async with self._reauth_lock:
            if self.session is not failed_session:
                return
            if self._credentials is None:
                raise TuyaSessionInvalidError(
                    "authentication", "USER_SESSION_INVALID (credentials not configured)"
                )
            from .auth import async_authenticate
            updated = await async_authenticate(
                self._credentials.username, self._credentials.password,
                country_code=failed_session.country_code,
                api_url=failed_session.api_url, http=self._http,
                device_id=failed_session.device_id,
            )
            self.session = updated
            self.device_id = updated.device_id
            self.api_url = updated.api_url
            if self._on_session_updated is not None:
                result = self._on_session_updated(updated)
                if inspect.isawaitable(result):
                    await result

    async def call(
        self, api: str, version: str, *, payload: Any = None,
        session_required: bool = True,
    ) -> dict[str, Any]:
        if session_required and self.session is None:
            raise ValueError("This API requires an authenticated session")
        for attempt in range(2):
            session = self.session if session_required else None
            context = build_request(
                api, version, payload=payload, device_id=self.device_id,
                sid=session.sid if session else None, ecode=session.ecode if session else None,
                app_version=session.app_version if session else APP_VERSION,
                sdk_version=session.sdk_version if session else SDK_VERSION,
                client_id=session.client_id if session else CLIENT_ID,
                ch_key=session.ch_key if session else CH_KEY,
            )
            try:
                response = await self._http.post(
                    self.api_url, headers=_headers(
                        context.params["requestId"], context.params["appVersion"], context.params["sdkVersion"]
                    ),
                    content=urlencode(context.params).encode("ascii"),
                )
            except httpx.HTTPError as exc:
                raise TuyaConnectionError(f"Tuya API {api}: {type(exc).__name__}") from exc
            try:
                return parse_response(response, context)
            except TuyaSessionInvalidError:
                if attempt or not session_required or session is None or self._credentials is None:
                    raise
                await self._reauthenticate(session)
        raise AssertionError("unreachable")

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    async def __aenter__(self) -> AsyncTuyaHTTPClient:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.aclose()
