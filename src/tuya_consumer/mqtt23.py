"""Tuya consumer MQTT 2.3 protocol: 12-byte AAD header + GCM nonce + ciphertext/tag.

Reconstructed from SDK classes qqqpdpb, qqdbbpp, qbpppdb and AesGcmUtil.
Only the MQTT *application payload* is encoded here, not the MQTT PUBLISH packet.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
import secrets
import struct
from threading import Lock
import time
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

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
            raise ValueError("Missing/invalid protocol number in decrypted MQTT JSON")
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
    """Encode a full MQTT 2.3 payload. Optional nonce is for deterministic tests ONLY."""
    if not (0 <= sequence < 2**32 and 0 <= origin < 2**32):
        raise ValueError("sequence and origin must be uint32")
    if isinstance(protocol, bool) or not isinstance(protocol, int):
        raise ValueError("protocol must be an integer")
    header = PREFIX + struct.pack(">II", sequence, origin) + b"\x00"
    n = os.urandom(NONCE_LENGTH) if nonce is None else nonce
    if len(n) != NONCE_LENGTH:
        raise ValueError("AES-GCM nonce must be exactly 12 bytes")
    payload = {"data": data, "protocol": protocol, "t": int(time.time()) if timestamp is None else timestamp}
    plaintext = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    encrypted = AESGCM(_key_bytes(local_key)).encrypt(n, plaintext, header)
    return header + n + encrypted


def decode_frame(payload: bytes, local_key: str | bytes) -> MQTT23Frame:
    if len(payload) < MIN_FRAME_LENGTH or payload[:3] != PREFIX:
        raise ValueError("Unsupported or truncated Tuya MQTT 2.3 payload")
    header = payload[:HEADER_LENGTH]
    sequence, origin = struct.unpack(">II", header[3:11])
    plaintext = AESGCM(_key_bytes(local_key)).decrypt(
        payload[HEADER_LENGTH:HEADER_LENGTH + NONCE_LENGTH],
        payload[HEADER_LENGTH + NONCE_LENGTH:],
        header,
    )
    message = json.loads(plaintext)
    if not isinstance(message, dict):
        raise ValueError("Tuya MQTT decrypted message is not a JSON object")
    return MQTT23Frame(sequence, origin, message, header[11])


@dataclass
class SandO:
    """Tuya per-client origin and sequence state (SDK SandO, 2 -> 3 -> 4...)."""
    origin: int = field(default_factory=lambda: secrets.randbelow(1_000_000) + 1_000)
    sequence: int = 2
    _lock: Lock = field(default_factory=Lock, repr=False, compare=False)

    def next(self) -> tuple[int, int]:
        with self._lock:
            if self.sequence == 0xFFFFFFFF:
                raise OverflowError("MQTT sequence exhausted: create a new SandO instance")
            self.sequence += 1
            return self.sequence, self.origin
