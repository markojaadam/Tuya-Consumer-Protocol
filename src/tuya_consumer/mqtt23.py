"""MQTT application protocol 2.3 codec (the payload only, not the MQTT packet).

Layout: ``b"2.3" | sequence u32 | origin u32 | reserved u8 | nonce 12 | ciphertext
| tag 16``.
The first 12 bytes are the AES-GCM additional authenticated data.
"""

from __future__ import annotations

import json
import os
import secrets
import struct
import time
from dataclasses import dataclass, field
from threading import Lock
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .exceptions import TuyaDecryptError, TuyaProtocolError

PREFIX = b"2.3"
HEADER_LENGTH = 12
NONCE_LENGTH = 12
TAG_LENGTH = 16
MIN_FRAME_LENGTH = HEADER_LENGTH + NONCE_LENGTH + TAG_LENGTH


def _key_bytes(local_key: str | bytes) -> bytes:
    key = local_key.encode("utf-8") if isinstance(local_key, str) else local_key
    if len(key) not in (16, 24, 32):
        raise ValueError("Tuya device localKey must be 16, 24 or 32 bytes")
    return key


@dataclass(frozen=True)
class MQTT23Frame:
    sequence: int
    origin: int
    message: dict[str, Any]
    reserved: int = 0

    @property
    def protocol(self) -> int:
        value = self.message.get("protocol")
        if not isinstance(value, int) or isinstance(value, bool):
            raise TuyaProtocolError("Missing/invalid protocol number in MQTT message")
        return value

    @property
    def dps(self) -> dict[str, Any]:
        data = self.message.get("data")
        dps = data.get("dps") if isinstance(data, dict) else None
        return dps if isinstance(dps, dict) else {}


def encode_frame(
    *,
    local_key: str | bytes,
    sequence: int,
    origin: int,
    protocol: int,
    data: Any,
    timestamp: int | None = None,
    nonce: bytes | None = None,
) -> bytes:
    """Encode one payload. Override ``nonce`` only in tests."""
    if not (0 <= sequence < 2**32 and 0 <= origin < 2**32):
        raise ValueError("sequence and origin must be uint32")
    if isinstance(protocol, bool) or not isinstance(protocol, int):
        raise ValueError("protocol must be an integer")
    header = PREFIX + struct.pack(">II", sequence, origin) + b"\x00"
    n = os.urandom(NONCE_LENGTH) if nonce is None else nonce
    if len(n) != NONCE_LENGTH:
        raise ValueError("AES-GCM nonce must be exactly 12 bytes")
    message = {
        "data": data,
        "protocol": protocol,
        "t": int(time.time()) if timestamp is None else timestamp,
    }
    plaintext = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )
    return header + n + AESGCM(_key_bytes(local_key)).encrypt(n, plaintext, header)


def decode_frame(payload: bytes, local_key: str | bytes) -> MQTT23Frame:
    if len(payload) < MIN_FRAME_LENGTH or payload[:3] != PREFIX:
        raise TuyaProtocolError("Unsupported or truncated Tuya MQTT 2.3 payload")
    key = _key_bytes(local_key)
    header = payload[:HEADER_LENGTH]
    sequence, origin = struct.unpack(">II", header[3:11])
    body = HEADER_LENGTH + NONCE_LENGTH
    try:
        plaintext = AESGCM(key).decrypt(
            payload[HEADER_LENGTH:body], payload[body:], header
        )
        message = json.loads(plaintext)
    except InvalidTag as exc:
        raise TuyaDecryptError("Could not decrypt the MQTT payload") from exc
    except ValueError as exc:
        raise TuyaProtocolError("Could not decrypt or parse the MQTT payload") from exc
    if not isinstance(message, dict):
        raise TuyaProtocolError("Decrypted MQTT message is not a JSON object")
    return MQTT23Frame(sequence, origin, message, header[11])


@dataclass
class SandO:
    """Per-client origin and incrementing sequence number (first returned is 3)."""

    origin: int = field(default_factory=lambda: secrets.randbelow(1_000_000) + 1_000)
    sequence: int = 2
    _lock: Lock = field(default_factory=Lock, repr=False, compare=False)

    def next(self) -> tuple[int, int]:
        with self._lock:
            if self.sequence == 0xFFFFFFFF:
                raise OverflowError(
                    "MQTT sequence exhausted: create a new SandO instance"
                )
            self.sequence += 1
            return self.sequence, self.origin
