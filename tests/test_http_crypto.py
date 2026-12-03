import base64
import hashlib
import importlib.util
from pathlib import Path

import pytest

from tuya_consumer.http_crypto import (
    decrypt_response_payload, derive_aes_key,
    encrypt_post_data, sign_request, signed_canonical_string,
    verify_response_signature,
)


def test_fixed_reference_crypto_match():
    """Parity with working captured-login script for signed request + AES."""
    source = Path(__file__).resolve().parents[2] / "tuya_live_login_test.py"
    # Source may not accompany PyPI sdist / installation.
    if not source.exists():
        pytest.skip("Local captured-login reference script not bundled")
    spec = importlib.util.spec_from_file_location("tuya_login_reference", source)
    assert spec and spec.loader
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    rid, ecode = "e75a0a49-972e-48de-ae10-49dd92a770ef", "my-example-ecode"
    assert derive_aes_key(rid, ecode) == old.derive_aes_key(rid, ecode)
    assert derive_aes_key(rid) == old.derive_aes_key(rid, None)
    form = {"a": "demo", "deviceId": "a" * 44, "postData": "ABC", "time": "12345"}
    assert sign_request(form) == old.sign_request(form)
    assert signed_canonical_string(form) == old.signed_canonical_string(form)


def test_postdata_encryption_roundtrip():
    key = b"0123456789abcdef"
    nonce = b"\x01" * 12
    text = {"dps": {"3": 215}}
    cipher = encrypt_post_data(text, key, nonce=nonce)
    assert decrypt_response_payload(cipher, key) == text
    assert base64.b64decode(cipher)[:12] == nonce


def test_response_signature():
    key = b"abcdef0123456789"
    result = "AAAAA"
    t = "1234"
    sign = hashlib.md5(f"result={result}||t={t}||{key.decode()}".encode()).hexdigest()
    verify_response_signature({"result": result, "t": t, "sign": sign}, key)
    with pytest.raises(ValueError):
        verify_response_signature({"result": result, "t": t, "sign": "bad"}, key)
