"""Tuya consumer et=3 signing, AES-GCM, response signatures and login RSA.

Based on the locally verified Tuya Smart Android 7.10.6 protocol implementation.
"""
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

from .exceptions import TuyaProtocolError
from .constants import FIXED_RSA_SEED, SIGNED_FIELDS, SIGNING_KEY


def derive_aes_key(request_id: str, ecode: str | None = None) -> bytes:
    """ASCII 16-byte AES key from requestId and optional authenticated ecode."""
    data = SIGNING_KEY if ecode is None else SIGNING_KEY + b"_" + ecode.encode("utf-8")
    return hmac.new(request_id.encode("utf-8"), data, hashlib.sha256).hexdigest()[:16].encode("ascii")


def encrypt_post_data(payload: Any, key: bytes, *, nonce: bytes | None = None) -> str:
    """Base64(nonce12 + AES-GCM(JSON, AAD=None)); nonce override ONLY for tests."""
    n = os.urandom(12) if nonce is None else nonce
    if len(n) != 12:
        raise ValueError("GCM nonce must have 12 bytes")
    data = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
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
    except (InvalidTag, binascii.Error, OSError, EOFError, zlib.error, ValueError, TypeError) as exc:
        raise TuyaProtocolError("Could not decrypt or parse the response payload") from exc


def signed_canonical_string(params: dict[str, str]) -> str:
    selected = {k: v for k, v in params.items() if k in SIGNED_FIELDS}
    if "postData" in selected:
        digest = hashlib.md5(selected["postData"].encode("utf-8")).hexdigest()
        selected["postData"] = digest[8:16] + digest[:8] + digest[24:32] + digest[16:24]
    return "||".join(f"{k}={selected[k]}" for k in sorted(selected))


def sign_request(params: dict[str, str]) -> str:
    return hmac.new(SIGNING_KEY, signed_canonical_string(params).encode("utf-8"), hashlib.sha256).hexdigest()


def verify_response_signature(envelope: dict[str, Any], key: bytes) -> None:
    signed = f'result={envelope["result"]}||t={envelope["t"]}||{key.decode("ascii")}'
    expected = hashlib.md5(signed.encode("utf-8")).hexdigest()
    received = str(envelope["sign"]).lower().encode("utf-8")
    if not hmac.compare_digest(expected.encode("ascii"), received):
        raise TuyaProtocolError("Tuya response signature verification failed")


def encrypt_password(password: str, modulus_decimal: str, exponent_decimal: str) -> str:
    """Tuya observed RSA PKCS#1 v1.5 password-MD5 transformation.

    FixedSecureRandom is reproduced only for compatibility with the captured
    Android SDK; it is *not* a recommended general-purpose RSA implementation.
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
    ps = (FIXED_RSA_SEED * ((padding_length + len(FIXED_RSA_SEED) - 1) // len(FIXED_RSA_SEED)))[:padding_length]
    block = b"\x00\x02" + ps + b"\x00" + md5_text
    value = int.from_bytes(block, "big")
    if value >= n:
        raise TuyaProtocolError("RSA message larger than key modulus")
    return pow(value, e, n).to_bytes(size, "big").hex()
