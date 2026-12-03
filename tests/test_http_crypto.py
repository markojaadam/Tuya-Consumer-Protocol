import base64
import hashlib

import pytest

from tuya_consumer.http_crypto import (
    decrypt_response_payload,
    derive_aes_key,
    encrypt_password,
    encrypt_post_data,
    sign_request,
    signed_canonical_string,
    verify_response_signature,
)

RID = "00000000-1111-2222-3333-444444444444"
ECODE = "example-ecode"
FORM = {
    "a": "demo",
    "deviceId": "a" * 44,
    "postData": "ABC",
    "time": "12345",
    "ignored": "x",
}
CANONICAL = (
    "a=demo||deviceId=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa||postData=b1df0c4f"
    "902fbdd23525e93270b4a5d2||time=12345"
)
SIGNATURE = "559c5810fa3ca03fe59874d6c83fb08ddb7e936e230bf5711fcfd1eced3ed337"
PASSWORD_CIPHER = (
    "4f0d3f8596cefce11f87f26a8605e3f3a436b8c5df2f16784240ef8198814bd5d90437068f0d7a0c"
    "cc31b0402403dad29f5e71067cabb8f35a07fb61b72fa21791259b8452bcdc9ad7076964875f355a"
    "f3121f1479288efb079d8b8e659dcf3903dc155cf3e91a5989b7bf037d565ea37b11c1a20964473d"
    "917c6f0ac011ba5a"
)


def test_fixed_key_and_signature_vectors():
    assert derive_aes_key(RID, ECODE) == b"ccbe802cacf79512"
    assert derive_aes_key(RID) == b"8e3a616e165c9af7"
    assert signed_canonical_string(FORM) == CANONICAL
    assert sign_request(FORM) == SIGNATURE


def test_fixed_password_vector():
    modulus = str((1 << 1023) + 1155)  # synthetic value, not a real key
    assert encrypt_password("example-password", modulus, "65537") == PASSWORD_CIPHER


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
