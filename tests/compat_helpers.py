"""Synthetic Tuya server and v0.1.2-style data for compatibility tests."""

import base64
import hashlib
import json
from urllib.parse import parse_qs

import httpx
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from tuya_consumer.http_crypto import derive_aes_key

LOCAL_KEY = "0123456789abcdef"

# Exactly the keys v0.1.2 wrote to disk and to host-application storage.
V012_SESSION = {
    "api_url": "https://a1.tuyaeu.com/api.json",
    "device_id": "a" * 44,
    "client_id": "3cxxt3au9x33ytvq3h9j",
    "ch_key": "3f7060ea",
    "app_version": "7.10.6",
    "sdk_version": "7.10.0",
    "country_code": "36",
    "sid": "old-sid",
    "ecode": "old-ecode",
    "created_at": 1700000000,
}

_PUBLIC = rsa.generate_private_key(public_exponent=65537, key_size=1024).public_key()
_ECODES = {"old-sid": "old-ecode", "new-sid": "new-ecode"}


def envelope(obj, key):
    nonce = b"\xaa" * 12
    data = json.dumps(obj).encode()
    result = base64.b64encode(nonce + AESGCM(key).encrypt(nonce, data, None)).decode()
    sign = hashlib.md5(f"result={result}||t=1||{key.decode()}".encode()).hexdigest()
    return {"result": result, "sign": sign, "t": "1"}


class SyntheticServer:
    def __init__(self, *, expired=()):
        self.expired = set(expired)
        self.requests = []
        self.headers = []

    def __call__(self, request):
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.requests.append(form)
        self.headers.append(request.headers)
        api, sid = form["a"], form.get("sid")
        if sid in self.expired:
            return httpx.Response(
                200,
                json={"t": 1, "success": False, "errorCode": "USER_SESSION_INVALID"},
            )
        numbers = _PUBLIC.public_numbers()
        results = {
            "smartlife.m.user.username.token.get": {
                "token": "t",
                "publicKey": str(numbers.n),
                "exponent": str(numbers.e),
            },
            "smartlife.m.user.email.password.login": {
                "sid": "new-sid",
                "ecode": "new-ecode",
            },
            "m.life.home.space.list": [{"gid": 1}, {"gid": 2}],
            "m.life.my.group.device.list": [
                {"devId": "synthetic-device", "localKey": LOCAL_KEY, "productId": "p"}
            ],
            "smartlife.m.user.info.get": {
                "id": "uid",
                "domain": {"mobileMqttsUrl": "mqtt.example.invalid"},
            },
        }
        key = derive_aes_key(form["requestId"], _ECODES.get(sid))
        return httpx.Response(
            200, json=envelope({"success": True, "result": results.get(api, [])}, key)
        )
