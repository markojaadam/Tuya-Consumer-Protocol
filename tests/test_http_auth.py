import base64
import hashlib
import json
from urllib.parse import parse_qs

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from tuya_consumer import authenticate
from tuya_consumer.auth import LOGIN_API, TOKEN_API
from tuya_consumer.http_crypto import derive_aes_key


def encrypted_envelope(obj, key):
    data = json.dumps({"success": True, "result": obj}).encode()
    nonce = b"\xaa" * 12
    result = base64.b64encode(nonce + AESGCM(key).encrypt(nonce, data, None)).decode()
    timestamp = "1792313510"
    sign = hashlib.md5(
        f"result={result}||t={timestamp}||{key.decode()}".encode()
    ).hexdigest()
    return {"result": result, "sign": sign, "t": timestamp}


def test_two_fresh_authentications_have_different_device_ids():
    pk = rsa.generate_private_key(public_exponent=65537, key_size=1024)
    public = pk.public_key().public_numbers()
    seen_requests = []
    token = "one-time-login-token"

    def handler(req):
        form = {k: v[0] for k, v in parse_qs(req.content.decode()).items()}
        seen_requests.append(form)
        key = derive_aes_key(form["requestId"])
        obj = (
            {"token": token, "publicKey": str(public.n), "exponent": str(public.e)}
            if form["a"] == TOKEN_API
            else {"sid": "dummy-sid", "ecode": "dummy-ecode"}
        )
        return httpx.Response(200, json=encrypted_envelope(obj, key))

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        sess1 = authenticate(
            "user@example.invalid", "password", country_code="1", region="eu", http=http
        )
        sess2 = authenticate(
            "user@example.invalid", "password", country_code="1", region="eu", http=http
        )

    assert sess1.device_id != sess2.device_id
    assert [f["a"] for f in seen_requests] == [
        TOKEN_API,
        LOGIN_API,
        TOKEN_API,
        LOGIN_API,
    ]
    assert (
        seen_requests[0]["deviceId"] == seen_requests[1]["deviceId"] == sess1.device_id
    )
    assert (
        seen_requests[2]["deviceId"] == seen_requests[3]["deviceId"] == sess2.device_id
    )
    assert "sid" not in seen_requests[1]
    assert "sid" not in seen_requests[3]


def test_explicit_app_identity_reused_by_new_login():
    """An explicit identity must be sent on both token/login requests."""
    pk = rsa.generate_private_key(public_exponent=65537, key_size=1024)
    public = pk.public_key().public_numbers()
    seen = []
    app_id = "d" * 44

    def handler(req):
        form = {k: v[0] for k, v in parse_qs(req.content.decode()).items()}
        seen.append(form)
        obj = (
            {"token": "token", "publicKey": str(public.n), "exponent": str(public.e)}
            if form["a"] == TOKEN_API
            else {"sid": "renewed-sid", "ecode": "renewed-ecode"}
        )
        return httpx.Response(
            200, json=encrypted_envelope(obj, derive_aes_key(form["requestId"]))
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        session = authenticate(
            "user@example.invalid",
            "password",
            country_code="1",
            region="eu",
            device_id=app_id,
            http=http,
        )
    assert session.device_id == app_id
    assert len(seen) == 2
    assert {request["deviceId"] for request in seen} == {app_id}


@pytest.mark.asyncio
async def test_async_explicit_app_identity_reused_by_new_login():
    from tuya_consumer import async_authenticate

    pk = rsa.generate_private_key(public_exponent=65537, key_size=1024)
    public = pk.public_key().public_numbers()
    seen = []
    app_id = "e" * 44

    async def handler(req):
        form = {k: v[0] for k, v in parse_qs(req.content.decode()).items()}
        seen.append(form)
        obj = (
            {"token": "token", "publicKey": str(public.n), "exponent": str(public.e)}
            if form["a"] == TOKEN_API
            else {"sid": "renewed-sid", "ecode": "renewed-ecode"}
        )
        return httpx.Response(
            200, json=encrypted_envelope(obj, derive_aes_key(form["requestId"]))
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        session = await async_authenticate(
            "user@example.invalid",
            "password",
            country_code="1",
            region="eu",
            device_id=app_id,
            http=http,
        )
    assert session.device_id == app_id
    assert len(seen) == 2
    assert {request["deviceId"] for request in seen} == {app_id}
