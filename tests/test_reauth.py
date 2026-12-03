"""Expired-SID recovery without a live Tuya account."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from urllib.parse import parse_qs

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from tuya_consumer import (
    AsyncTuyaHTTPClient,
    TuyaAuthError,
    TuyaCredentials,
    TuyaHTTPClient,
    TuyaSession,
    TuyaSessionInvalidError,
    http_client,
)
from tuya_consumer.auth import LOGIN_API, TOKEN_API
from tuya_consumer.http_crypto import derive_aes_key


def encrypted_envelope(obj: dict, key: bytes):
    data = json.dumps(obj, separators=(",", ":")).encode()
    nonce = b"\xaa" * 12
    result = base64.b64encode(nonce + AESGCM(key).encrypt(nonce, data, None)).decode()
    timestamp = "1792313510"
    sign = hashlib.md5(
        f"result={result}||t={timestamp}||{key.decode()}".encode()
    ).hexdigest()
    return {"result": result, "sign": sign, "t": timestamp}


class FakeTuyaServer:
    def __init__(self, *, signed_failure: bool = False, always_invalid: bool = False):
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=1024)
        self.public = private_key.public_key().public_numbers()
        self.signed_failure = signed_failure
        self.always_invalid = always_invalid
        self.counts: Counter[str] = Counter()
        self.requests: list[dict[str, str]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.requests.append(form)
        api = form["a"]
        self.counts[api] += 1
        key = derive_aes_key(
            form["requestId"],
            "new-ecode"
            if form.get("sid") == "new-sid"
            else "old-ecode"
            if form.get("sid") == "old-sid"
            else None,
        )
        if api == TOKEN_API:
            obj = {
                "success": True,
                "result": {
                    "token": "login-token",
                    "publicKey": str(self.public.n),
                    "exponent": str(self.public.e),
                },
            }
        elif api == LOGIN_API:
            obj = {"success": True, "result": {"sid": "new-sid", "ecode": "new-ecode"}}
        elif form.get("sid") == "old-sid" or self.always_invalid:
            obj = {
                "success": False,
                "errorCode": "USER_SESSION_INVALID",
                "status": "error",
            }
            if not self.signed_failure:
                return httpx.Response(200, json={"t": 1792314367333, **obj})
        else:
            obj = {"success": True, "result": {"answer": 42}}
        return httpx.Response(200, json=encrypted_envelope(obj, key))


def old_session() -> TuyaSession:
    return TuyaSession(
        sid="old-sid",
        ecode="old-ecode",
        device_id="b" * 44,
        api_url="https://a1.tuyaeu.com/api.json",
        country_code="1",
    )


def test_unsigned_session_error_no_credentials_never_logs_in():
    server = FakeTuyaServer()
    with httpx.Client(transport=httpx.MockTransport(server)) as http:
        with TuyaHTTPClient(session=old_session(), http=http) as client:
            with pytest.raises(TuyaSessionInvalidError) as exc_info:
                client.call("test.api", "1.0")
            assert exc_info.value.code == "USER_SESSION_INVALID"
    assert server.counts == Counter({"test.api": 1})


@pytest.mark.parametrize("signed_failure", [False, True])
def test_sync_reauth_retries_once_and_notifies(signed_failure):
    server = FakeTuyaServer(signed_failure=signed_failure)
    saved = []
    old = old_session()
    with httpx.Client(transport=httpx.MockTransport(server)) as http:
        with TuyaHTTPClient(
            session=old,
            http=http,
            credentials=TuyaCredentials("user@example.invalid", "supersecret"),
            on_session_updated=saved.append,
        ) as client:
            response = client.call("test.api", "1.0")
            assert response["result"] == {"answer": 42}
            assert len(saved) == 1 and saved[0] == client.session
            assert client.session is not None
            assert client.session.sid == "new-sid"
            assert client.session.device_id == old.device_id
            assert client.device_id == saved[0].device_id
            assert "supersecret" not in repr(client._credentials)
    assert server.counts == Counter({"test.api": 2, TOKEN_API: 1, LOGIN_API: 1})
    api_calls = [r for r in server.requests if r["a"] == "test.api"]
    assert api_calls[0]["deviceId"] == old.device_id
    assert api_calls[1]["deviceId"] == old.device_id
    login_calls = [r for r in server.requests if r["a"] in (TOKEN_API, LOGIN_API)]
    assert login_calls[0]["deviceId"] == login_calls[1]["deviceId"] == old.device_id


def test_reauth_once_only_if_second_response_invalid():
    server = FakeTuyaServer(always_invalid=True)
    with httpx.Client(transport=httpx.MockTransport(server)) as http:
        with TuyaHTTPClient(
            session=old_session(),
            http=http,
            credentials=TuyaCredentials("u", "p"),
        ) as client:
            with pytest.raises(TuyaSessionInvalidError):
                client.call("test.api", "1.0")
    assert server.counts == Counter({"test.api": 2, TOKEN_API: 1, LOGIN_API: 1})


def test_sync_concurrent_expired_requests_share_one_login():
    server = FakeTuyaServer()
    barrier = Barrier(3)

    def handler(request):
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        if form["a"] == "test.api" and form.get("sid") == "old-sid":
            barrier.wait(timeout=5)
        return server(request)

    saved = []
    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        with TuyaHTTPClient(
            session=old_session(),
            http=http,
            credentials=TuyaCredentials("user@example.invalid", "supersecret"),
            on_session_updated=saved.append,
        ) as client:
            with ThreadPoolExecutor(max_workers=3) as executor:
                jobs = [
                    executor.submit(client.call, "test.api", "1.0") for _ in range(3)
                ]
                assert all(job.result()["result"] == {"answer": 42} for job in jobs)
    assert len(saved) == 1
    assert server.counts[TOKEN_API] == server.counts[LOGIN_API] == 1
    assert server.counts["test.api"] == 6
    assert client.session is not None
    assert client.session.device_id == "b" * 44
    assert {r["deviceId"] for r in server.requests} == {"b" * 44}


@pytest.mark.asyncio
async def test_async_concurrent_reauth_uses_one_login():
    server = FakeTuyaServer()
    saved = []

    async def save(s):
        saved.append(s)
        await asyncio.sleep(0)

    async def handler(request):
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        if form["a"] == "test.api" and form.get("sid") == "old-sid":
            await asyncio.sleep(0.02)  # all callers submit with the stale SID
        return server(request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with AsyncTuyaHTTPClient(
            session=old_session(),
            http=http,
            credentials=TuyaCredentials("user@example.invalid", "supersecret"),
            on_session_updated=save,
        ) as client:
            results = await asyncio.gather(
                client.call("test.api", "1.0"),
                client.call("test.api", "1.0"),
                client.call("test.api", "1.0"),
            )
            assert [r["result"] for r in results] == [{"answer": 42}] * 3
            assert len(saved) == 1
    assert server.counts[TOKEN_API] == server.counts[LOGIN_API] == 1
    assert server.counts["test.api"] == 6
    assert client.session is not None
    assert client.session.device_id == "b" * 44
    assert {r["deviceId"] for r in server.requests} == {"b" * 44}


@pytest.mark.asyncio
async def test_async_no_credentials_rethrows_session_expired():
    server = FakeTuyaServer()
    async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as http:
        async with AsyncTuyaHTTPClient(session=old_session(), http=http) as client:
            with pytest.raises(TuyaSessionInvalidError):
                await client.call("test.api", "1.0")
    assert server.counts == Counter({"test.api": 1})


def test_rejected_login_is_not_repeated_until_credentials_change():
    server = FakeTuyaServer()
    reject = True

    def handler(request):
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        if reject and form["a"] == TOKEN_API:
            server.counts[TOKEN_API] += 1
            return httpx.Response(
                200, json={"success": False, "errorCode": "BAD_PASSWORD"}
            )
        return server(request)

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as http,
        TuyaHTTPClient(
            session=old_session(), http=http, credentials=TuyaCredentials("u", "wrong")
        ) as client,
    ):
        for _ in range(3):
            with pytest.raises(TuyaAuthError):
                client.call("test.api", "1.0")
        assert server.counts[TOKEN_API] == 1

        reject = False
        client.set_credentials(TuyaCredentials("u", "right"))
        assert client.call("test.api", "1.0")["result"] == {"answer": 42}


@pytest.mark.parametrize(("retry_after", "recovers"), [(3600.0, True), (None, False)])
def test_rejected_login_is_retried_only_after_the_cool_down(
    monkeypatch, retry_after, recovers
):
    now = [1000.0]
    monkeypatch.setattr(http_client, "_clock", lambda: now[0])
    server = FakeTuyaServer()
    reject = [True]

    def handler(request):
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        if reject[0] and form["a"] == TOKEN_API:
            server.counts[TOKEN_API] += 1
            return httpx.Response(
                200, json={"success": False, "errorCode": "TEMPORARY"}
            )
        return server(request)

    options = {} if retry_after == 3600.0 else {"auth_retry_after": retry_after}
    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as http,
        TuyaHTTPClient(
            session=old_session(),
            http=http,
            credentials=TuyaCredentials("u", "p"),
            **options,
        ) as client,
    ):

        def rejected():
            with pytest.raises(TuyaAuthError):
                client.call("test.api", "1.0")

        rejected()
        now[0] += 3599
        rejected()
        assert server.counts[TOKEN_API] == 1

        now[0] += 1  # still rejected: exactly one attempt, then a fresh cool-down
        rejected()
        rejected()
        assert server.counts[TOKEN_API] == (2 if recovers else 1)

        reject[0] = False
        now[0] += 3600
        if recovers:
            assert client.call("test.api", "1.0")["result"] == {"answer": 42}
        else:
            rejected()


@pytest.mark.asyncio
async def test_async_cool_down(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(http_client, "_clock", lambda: now[0])
    server = FakeTuyaServer()
    reject = [True]

    def handler(request):
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        if reject[0] and form["a"] == TOKEN_API:
            return httpx.Response(
                200, json={"success": False, "errorCode": "TEMPORARY"}
            )
        return server(request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        async with AsyncTuyaHTTPClient(
            session=old_session(),
            http=http,
            credentials=TuyaCredentials("u", "p"),
            auth_retry_after=60,
        ) as client:
            with pytest.raises(TuyaAuthError):
                await client.call("test.api", "1.0")
            reject[0] = False
            with pytest.raises(TuyaAuthError):
                await client.call("test.api", "1.0")
            now[0] = 60
            assert (await client.call("test.api", "1.0"))["result"] == {"answer": 42}


@pytest.mark.parametrize("value", [0, -1, float("nan")])
def test_cool_down_must_be_positive(value):
    with pytest.raises(ValueError):
        TuyaHTTPClient(session=old_session(), auth_retry_after=value)
