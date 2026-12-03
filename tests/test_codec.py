import pytest

from tuya_consumer import SandO, TuyaProtocolError, decode_frame, encode_frame

KEY = "0123456789abcdef"


def test_known_header_and_roundtrip():
    nonce = bytes.fromhex("00112233445566778899aabb")
    frame = encode_frame(
        local_key=KEY,
        sequence=3,
        origin=814846,
        protocol=5,
        data={"dps": {"3": 215}},
        timestamp=1792313510,
        nonce=nonce,
    )
    assert frame[:3] == b"2.3"
    assert frame[3:7] == (3).to_bytes(4, "big")
    assert frame[7:11] == (814846).to_bytes(4, "big")
    assert frame[11] == 0
    assert frame[12:24] == nonce
    parsed = decode_frame(frame, KEY)
    assert parsed.sequence == 3
    assert parsed.origin == 814846
    assert parsed.reserved == 0
    assert parsed.protocol == 5
    assert parsed.dps == {"3": 215}
    assert parsed.message == {
        "data": {"dps": {"3": 215}},
        "protocol": 5,
        "t": 1792313510,
    }


def test_fixed_frame_vector():
    frame = encode_frame(
        local_key=KEY,
        sequence=3,
        origin=1234,
        protocol=5,
        data={"dps": {"3": 215}},
        timestamp=1700000000,
        nonce=bytes(range(12)),
    )
    assert frame.hex() == (
        "322e3300000003000004d200000102030405060708090a0b861da07c6a15190c9304636ab3b98a56"
        "22e475c035827f360a45c8839dc4df033d78f3cccadbb4e51e059daf495d6d115352391e040c34ee"
        "3a9e8d64c41a2e346a3a6ed2f546"
    )


def test_decrypt_authenticates_header():
    frame = bytearray(
        encode_frame(
            local_key=KEY,
            sequence=3,
            origin=4,
            protocol=4,
            data={"dps": {"2": "temporary"}},
        )
    )
    frame[8] ^= 1
    with pytest.raises(TuyaProtocolError):
        decode_frame(bytes(frame), KEY)


def test_other_versions_and_bad_keys():
    with pytest.raises(ValueError):
        decode_frame(b"2.2" + b"\x00" * 55, KEY)
    with pytest.raises(ValueError):
        encode_frame(local_key="invalid", sequence=3, origin=4, protocol=5, data={})
    with pytest.raises(ValueError):
        encode_frame(local_key=KEY, sequence=-1, origin=4, protocol=5, data={})


def test_sando_origin_and_monotonic_sequence():
    sand = SandO()
    assert 1000 <= sand.origin <= 1000999
    assert sand.next() == (3, sand.origin)
    assert sand.next() == (4, sand.origin)
    assert SandO(origin=42, sequence=2).next() == (3, 42)
