"""``et=3`` request signing, AES-GCM, response signatures and login password RSA."""

from __future__ import annotations

import base64
import binascii
import gzip
import hashlib
import hmac
import json
import os
import zlib
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .exceptions import TuyaDecryptError, TuyaProtocolError
from .profiles import TUYA_SMART, AppProfile

SIGNED_FIELDS = frozenset(
    {
        "a",
        "appVersion",
        "chKey",
        "clientId",
        "deviceId",
        "et",
        "lang",
        "os",
        "postData",
        "requestId",
        "sid",
        "time",
        "ttid",
        "v",
    }
)


def derive_aes_key(
    request_id: str, ecode: str | None = None, *, profile: AppProfile = TUYA_SMART
) -> bytes:
    """16-byte ASCII AES key from the requestId and, once logged in, the ecode."""
    data = profile.signing_key
    if ecode is not None:
        data += b"_" + ecode.encode("utf-8")
    digest = hmac.new(request_id.encode("utf-8"), data, hashlib.sha256).hexdigest()
    return digest[:16].encode("ascii")


def encrypt_post_data(payload: Any, key: bytes, *, nonce: bytes | None = None) -> str:
    """Base64(nonce12 + AES-GCM(JSON)). Override ``nonce`` only in tests."""
    n = os.urandom(12) if nonce is None else nonce
    if len(n) != 12:
        raise ValueError("GCM nonce must have 12 bytes")
    data = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )
    return base64.b64encode(n + AESGCM(key).encrypt(n, data, None)).decode("ascii")


def decrypt_response_payload(encoded: str, key: bytes, *, gzipped: bool = False) -> Any:
    try:
        payload = base64.b64decode(encoded, validate=True)
        if len(payload) < 28:
            raise TuyaProtocolError("Encrypted result shorter than nonce + tag")
        raw = AESGCM(key).decrypt(payload[:12], payload[12:], None)
        if gzipped:
            raw = gzip.decompress(raw)
        return json.loads(raw)
    except TuyaProtocolError:
        raise
    except InvalidTag as exc:
        raise TuyaDecryptError("Could not decrypt the response payload") from exc
    except (
        binascii.Error,
        OSError,
        EOFError,
        zlib.error,
        ValueError,
        TypeError,
    ) as exc:
        raise TuyaProtocolError(
            "Could not decrypt or parse the response payload"
        ) from exc


def signed_canonical_string(params: dict[str, str]) -> str:
    selected = {k: v for k, v in params.items() if k in SIGNED_FIELDS}
    if "postData" in selected:
        digest = hashlib.md5(selected["postData"].encode("utf-8")).hexdigest()
        selected["postData"] = digest[8:16] + digest[:8] + digest[24:32] + digest[16:24]
    return "||".join(f"{k}={selected[k]}" for k in sorted(selected))


def sign_request(params: dict[str, str], *, profile: AppProfile = TUYA_SMART) -> str:
    message = signed_canonical_string(params).encode("utf-8")
    return hmac.new(profile.signing_key, message, hashlib.sha256).hexdigest()


def verify_response_signature(envelope: dict[str, Any], key: bytes) -> None:
    signed = f"result={envelope['result']}||t={envelope['t']}||{key.decode('ascii')}"
    expected = hashlib.md5(signed.encode("utf-8")).hexdigest()
    received = str(envelope["sign"]).lower().encode("utf-8")
    if not hmac.compare_digest(expected.encode("ascii"), received):
        raise TuyaProtocolError("Response signature verification failed")


def encrypt_password(
    password: str,
    modulus_decimal: str,
    exponent_decimal: str,
    *,
    profile: AppProfile = TUYA_SMART,
) -> str:
    """RSA over MD5(password) with the app's fixed PKCS#1 v1.5 style padding.

    The deterministic padding exists only for compatibility with the app. It is
    not a sound general-purpose RSA construction.
    """
    try:
        n, e = int(modulus_decimal), int(exponent_decimal)
    except ValueError as exc:
        raise TuyaProtocolError("Unexpected RSA public key") from exc
    md5_text = hashlib.md5(password.encode("utf-8")).hexdigest().encode("ascii")
    size = (n.bit_length() + 7) // 8
    padding_length = size - len(md5_text) - 3
    if padding_length < 8 or e < 3 or e % 2 == 0:
        raise TuyaProtocolError("Unexpected RSA public key")
    seed = profile.rsa_seed
    padding = (seed * (padding_length // len(seed) + 1))[:padding_length]
    value = int.from_bytes(b"\x00\x02" + padding + b"\x00" + md5_text, "big")
    if value >= n:
        raise TuyaProtocolError("RSA message larger than key modulus")
    return pow(value, e, n).to_bytes(size, "big").hex()
