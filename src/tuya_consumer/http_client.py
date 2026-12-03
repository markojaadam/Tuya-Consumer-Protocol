"""Sync and asyncio clients for the Tuya consumer HTTP API (``et=3``)."""

from __future__ import annotations

import asyncio
import inspect
import json
import threading
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import urlencode

import httpx

from ._compat import DEFAULT_API_URL, warn_legacy
from .exceptions import (
    TuyaAPIError,
    TuyaAuthError,
    TuyaHTTPConnectError,
    TuyaHTTPError,
    TuyaHTTPStatusError,
    TuyaHTTPTimeoutError,
    TuyaHTTPTransportError,
    TuyaProtocolError,
    TuyaResponseError,
    TuyaSessionInvalidError,
)
from .http_crypto import (
    decrypt_response_payload,
    derive_aes_key,
    encrypt_post_data,
    sign_request,
    verify_response_signature,
)
from .identity import new_app_device_id
from .profiles import TUYA_SMART, AppProfile, ClientInfo, get_profile
from .regions import resolve_api_url
from .session import TuyaSession

SESSION_INVALID_CODES = frozenset({"USER_SESSION_INVALID"})
# Long enough that a wrong stored password is tried at most about 24 times a day.
DEFAULT_AUTH_RETRY_AFTER = 3600.0

_clock = time.monotonic  # replaced in tests


@dataclass(frozen=True, repr=False)
class TuyaCredentials:
    """Login secrets supplied by the host application; never written to the session."""

    username: str
    password: str

    def __post_init__(self) -> None:
        if not self.username or not self.password:
            raise ValueError("Username and password must be nonempty")

    def __repr__(self) -> str:
        return "TuyaCredentials(REDACTED)"


@dataclass(frozen=True, repr=False)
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
    profile: AppProfile = TUYA_SMART,
    client_info: ClientInfo | None = None,
    app_version: str | None = None,
    sdk_version: str | None = None,
    client_id: str | None = None,
    ch_key: str | None = None,
) -> RequestContext:
    """Build a signed request. ``request_id``/``timestamp`` are injectable for tests.

    ``app_version``, ``sdk_version``, ``client_id`` and ``ch_key`` override the profile.
    """
    overrides = {
        "app_version": app_version,
        "sdk_version": sdk_version,
        "client_id": client_id,
        "ch_key": ch_key,
    }
    profile = replace(
        profile, **{name: value for name, value in overrides.items() if value}
    )
    if (sid is None) != (ecode is None):
        raise ValueError("sid and ecode must be supplied together")
    info = client_info or ClientInfo()
    rid = request_id or str(uuid.uuid4())
    key = derive_aes_key(rid, ecode, profile=profile)
    params: dict[str, str] = {
        "appVersion": profile.app_version,
        "appRnVersion": profile.app_rn_version,
        "channel": profile.channel,
        "deviceId": device_id,
        "chKey": profile.ch_key,
        "osSystem": info.os_release,
        "ttid": profile.ttid,
        "et": "3",
        "nd": "1",
        "sdkVersion": profile.sdk_version,
        "platform": info.platform,
        "requestId": rid,
        "lang": info.lang,
        "a": api,
        "clientId": profile.client_id,
        "os": "Android",
        "timeZoneId": info.time_zone,
        "cp": "gzip",
        "v": version,
        "deviceCoreVersion": profile.sdk_version,
        "bizData": json.dumps(
            dict(profile.biz_data), ensure_ascii=False, separators=(",", ":")
        ),
        "time": str(int(time.time()) if timestamp is None else timestamp),
    }
    if sid is not None:
        params["sid"] = sid
    if payload is not None:
        params["postData"] = encrypt_post_data(payload, key)
    params["sign"] = sign_request(params, profile=profile)
    return RequestContext(api=api, version=version, params=params, key=key)


def _response_error(api: str, payload: dict[str, Any]) -> TuyaAPIError:
    code = str(payload.get("errorCode") or payload.get("code") or "unknown")
    if code.upper() in SESSION_INVALID_CODES:
        return TuyaSessionInvalidError(api, code)
    return TuyaAPIError(api, code)


def _transport_error(api: str, exc: httpx.HTTPError) -> TuyaHTTPError:
    if isinstance(exc, httpx.TimeoutException):
        kind: type[TuyaHTTPError] = TuyaHTTPTimeoutError
    elif isinstance(exc, httpx.ConnectError):
        kind = TuyaHTTPConnectError
    elif isinstance(exc, httpx.TransportError):
        kind = TuyaHTTPTransportError
    else:
        kind = TuyaHTTPError
    return kind(f"Tuya API {api}: {type(exc).__name__}")


def parse_response(response: httpx.Response, context: RequestContext) -> dict[str, Any]:
    if not response.is_success:
        raise TuyaHTTPStatusError(
            f"Tuya API {context.api}: HTTP {response.status_code}",
            request=response.request,
            response=response,
        )
    try:
        envelope = response.json()
    except ValueError as exc:
        raise TuyaResponseError(context.api, "NON_JSON_RESPONSE") from exc
    if not isinstance(envelope, dict):
        raise TuyaResponseError(context.api, "INVALID_ENVELOPE")
    if not all(name in envelope for name in ("t", "sign", "result")):
        # Failures such as an expired SID arrive as plain, unsigned JSON.
        raise _response_error(context.api, envelope)
    verify_response_signature(envelope, context.key)
    plain = decrypt_response_payload(
        envelope["result"],
        context.key,
        gzipped=response.headers.get("x-content-compress", "").lower() == "gzip",
    )
    if not isinstance(plain, dict):
        raise TuyaResponseError(context.api, "INVALID_RESULT")
    if plain.get("success") is not True:
        raise _response_error(context.api, plain)
    return plain


class _BaseClient:
    def __init__(
        self,
        *,
        session: TuyaSession | None,
        region: str | None,
        api_url: str | None,
        device_id: str | None,
        profile: AppProfile | None,
        client_info: ClientInfo | None,
        credentials: TuyaCredentials | None,
        auth_retry_after: float | None,
    ) -> None:
        if auth_retry_after is not None and not auth_retry_after > 0:
            raise ValueError(
                "auth_retry_after must be a positive number of seconds, or None"
            )
        if session is not None:
            if region is not None:
                raise ValueError("The region comes from the session; do not pass both")
            if api_url is not None and api_url != session.api_url:
                warn_legacy("api_url is ignored when a session is given")
            if device_id and device_id != session.device_id:
                raise ValueError("Device identity must match the loaded TuyaSession")
            if profile is not None and profile.name != session.profile:
                raise ValueError("App profile must match the loaded TuyaSession")
            self.api_url = session.api_url
            self.device_id = session.device_id
            self.profile = profile or get_profile(session.profile)
        else:
            if region is None and api_url is None:
                warn_legacy(
                    "Relying on the default EU endpoint is deprecated; pass region"
                )
                api_url = DEFAULT_API_URL
            self.api_url = resolve_api_url(region, api_url)
            self.device_id = device_id or new_app_device_id()
            self.profile = profile or TUYA_SMART
        self.session = session
        self.client_info = client_info or ClientInfo()
        self._credentials = credentials
        self._auth_retry_after = auth_retry_after
        self._auth_failure: TuyaAuthError | None = None
        self._auth_failed_at = 0.0

    def set_credentials(self, credentials: TuyaCredentials | None) -> None:
        """Replace the credentials and clear an earlier automatic-login failure."""
        self._credentials = credentials
        self._auth_failure = None

    def _prepare(
        self, api: str, version: str, payload: Any, session_required: bool
    ) -> tuple[TuyaSession | None, RequestContext, dict[str, str], bytes]:
        session = self.session if session_required else None
        if session_required and session is None:
            raise ValueError("This API requires an authenticated session")
        context = build_request(
            api,
            version,
            payload=payload,
            device_id=self.device_id,
            sid=session.sid if session else None,
            ecode=session.ecode if session else None,
            profile=self.profile,
            client_info=self.client_info,
            app_version=session.app_version if session else None,
            sdk_version=session.sdk_version if session else None,
            client_id=session.client_id if session else None,
            ch_key=session.ch_key if session else None,
        )
        sdk = context.params["sdkVersion"]
        headers = {
            "user-agent": (
                f"Thing-UA=APP/Android/{context.params['appVersion']}/SDK/{sdk}"
            ),
            "x-client-trace-id": context.params["requestId"],
            "content-type": "application/x-www-form-urlencoded",
            "accept-encoding": "gzip",
        }
        return session, context, headers, urlencode(context.params).encode("ascii")

    def _login_arguments(self, failed: TuyaSession) -> dict[str, Any]:
        return {
            "country_code": failed.country_code,
            "api_url": failed.api_url,
            "device_id": failed.device_id,
            "profile": self.profile,
            "client_info": self.client_info,
        }

    def _latch_auth_failure(self, exc: TuyaAPIError) -> TuyaAuthError:
        # A rejected login must not be repeated on every call:
        # that risks an account lock.
        self._auth_failure = TuyaAuthError(exc.api, exc.code)
        self._auth_failed_at = _clock()
        return self._auth_failure

    def _raise_if_auth_failed(self) -> None:
        if self._auth_failure is None:
            return
        if (
            self._auth_retry_after is not None
            and _clock() - self._auth_failed_at >= self._auth_retry_after
        ):
            self._auth_failure = None  # cool-down over: allow one more attempt
            return
        raise TuyaAuthError(self._auth_failure.api, self._auth_failure.code)


class TuyaHTTPClient(_BaseClient):
    """Thread-safe synchronous client.

    Without a ``session``, pass ``region`` or ``api_url``. With ``credentials``,
    an expired session is renewed once and the failed request retried once.
    If the renewal login is rejected, the next one is attempted no sooner than
    ``auth_retry_after`` seconds later; ``None`` blocks it until ``set_credentials()``.
    """

    def __init__(
        self,
        *,
        session: TuyaSession | None = None,
        region: str | None = None,
        api_url: str | None = None,
        device_id: str | None = None,
        profile: AppProfile | None = None,
        client_info: ClientInfo | None = None,
        http: httpx.Client | None = None,
        credentials: TuyaCredentials | None = None,
        auth_retry_after: float | None = DEFAULT_AUTH_RETRY_AFTER,
        on_session_updated: Callable[[TuyaSession], None] | None = None,
    ) -> None:
        super().__init__(
            session=session,
            region=region,
            api_url=api_url,
            device_id=device_id,
            profile=profile,
            client_info=client_info,
            credentials=credentials,
            auth_retry_after=auth_retry_after,
        )
        self._http = http or httpx.Client(timeout=30, follow_redirects=False)
        self._owns_http = http is None
        self._on_session_updated = on_session_updated
        self._reauth_lock = threading.Lock()

    def _reauthenticate(self, failed: TuyaSession) -> None:
        from .auth import authenticate

        with self._reauth_lock:
            if self.session is not failed:
                return  # another caller already renewed it
            self._raise_if_auth_failed()
            credentials = self._credentials
            assert credentials is not None  # checked by the caller
            try:
                updated = authenticate(
                    credentials.username,
                    credentials.password,
                    http=self._http,
                    **self._login_arguments(failed),
                )
            except TuyaProtocolError:
                raise
            except TuyaAPIError as exc:
                raise self._latch_auth_failure(exc) from exc
            self.session = updated
            if self._on_session_updated is not None:
                self._on_session_updated(updated)

    def call(
        self,
        api: str,
        version: str,
        *,
        payload: Any = None,
        session_required: bool = True,
    ) -> dict[str, Any]:
        """Call any API and return the decrypted response object."""
        retried = False
        while True:
            session, context, headers, body = self._prepare(
                api, version, payload, session_required
            )
            try:
                response = self._http.post(self.api_url, headers=headers, content=body)
            except httpx.HTTPError as exc:
                raise _transport_error(api, exc) from exc
            try:
                return parse_response(response, context)
            except TuyaSessionInvalidError:
                if retried or session is None or self._credentials is None:
                    raise
                self._reauthenticate(session)
                retried = True

    def close(self) -> None:
        if self._owns_http:
            self._http.close()

    def __enter__(self) -> TuyaHTTPClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


class AsyncTuyaHTTPClient(_BaseClient):
    """asyncio counterpart of ``TuyaHTTPClient``; the session callback may be async."""

    def __init__(
        self,
        *,
        session: TuyaSession | None = None,
        region: str | None = None,
        api_url: str | None = None,
        device_id: str | None = None,
        profile: AppProfile | None = None,
        client_info: ClientInfo | None = None,
        http: httpx.AsyncClient | None = None,
        credentials: TuyaCredentials | None = None,
        auth_retry_after: float | None = DEFAULT_AUTH_RETRY_AFTER,
        on_session_updated: Callable[[TuyaSession], Awaitable[None] | None]
        | None = None,
    ) -> None:
        super().__init__(
            session=session,
            region=region,
            api_url=api_url,
            device_id=device_id,
            profile=profile,
            client_info=client_info,
            credentials=credentials,
            auth_retry_after=auth_retry_after,
        )
        self._http = http or httpx.AsyncClient(timeout=30, follow_redirects=False)
        self._owns_http = http is None
        self._on_session_updated = on_session_updated
        self._reauth_lock = asyncio.Lock()

    async def _reauthenticate(self, failed: TuyaSession) -> None:
        from .auth import async_authenticate

        async with self._reauth_lock:
            if self.session is not failed:
                return
            self._raise_if_auth_failed()
            credentials = self._credentials
            assert credentials is not None  # checked by the caller
            try:
                updated = await async_authenticate(
                    credentials.username,
                    credentials.password,
                    http=self._http,
                    **self._login_arguments(failed),
                )
            except TuyaProtocolError:
                raise
            except TuyaAPIError as exc:
                raise self._latch_auth_failure(exc) from exc
            self.session = updated
            if self._on_session_updated is not None:
                result = self._on_session_updated(updated)
                if inspect.isawaitable(result):
                    await result

    async def call(
        self,
        api: str,
        version: str,
        *,
        payload: Any = None,
        session_required: bool = True,
    ) -> dict[str, Any]:
        """Call any API and return the decrypted response object."""
        retried = False
        while True:
            session, context, headers, body = self._prepare(
                api, version, payload, session_required
            )
            try:
                response = await self._http.post(
                    self.api_url, headers=headers, content=body
                )
            except httpx.HTTPError as exc:
                raise _transport_error(api, exc) from exc
            try:
                return parse_response(response, context)
            except TuyaSessionInvalidError:
                if retried or session is None or self._credentials is None:
                    raise
                await self._reauthenticate(session)
                retried = True

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    async def __aenter__(self) -> AsyncTuyaHTTPClient:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.aclose()
