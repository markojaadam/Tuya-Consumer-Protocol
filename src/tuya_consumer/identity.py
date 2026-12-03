"""App-installation identities (these are not IoT device IDs)."""

from __future__ import annotations

import secrets


def new_app_device_id() -> str:
    """Generate a unique app-installation identity: 44 lowercase hex characters.

    Store it with the session and reuse it for re-logins and MQTT reconnects.
    """
    return secrets.token_hex(22)
