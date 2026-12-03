"""Isolated Tuya Smart app-install identities (not IoT device IDs)."""
from __future__ import annotations

import secrets


def new_app_device_id() -> str:
    """Generate a unique Android-app installation identity for first login.

    The observed identity is 44 lowercase hexadecimal characters. Store it
    in the session and reuse it across SID refreshes and MQTT reconnects.
    """
    return secrets.token_hex(22)
