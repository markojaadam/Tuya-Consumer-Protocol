"""Authenticated session state and its on-disk JSON form."""

from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import MISSING, asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from ._compat import DEFAULT_API_URL, DEFAULT_COUNTRY_CODE
from .profiles import TUYA_SMART, get_profile


@dataclass(frozen=True, repr=False)
class TuyaSession:
    sid: str
    ecode: str
    device_id: str  # app installation ID; NOT the IoT device ID
    api_url: str = DEFAULT_API_URL
    # Empty values are filled from the profile. Stored values take precedence over it.
    client_id: str = ""
    ch_key: str = ""
    app_version: str = ""
    sdk_version: str = ""
    country_code: str = DEFAULT_COUNTRY_CODE
    created_at: int = field(default_factory=lambda: int(time.time()))
    profile: str = TUYA_SMART.name

    def __post_init__(self) -> None:
        if not all((self.sid, self.ecode, self.device_id)):
            raise ValueError("TuyaSession requires nonempty sid, ecode and device_id")
        if not self.api_url.startswith("https://"):
            raise ValueError("api_url must use HTTPS")
        missing = [
            name
            for name in ("client_id", "ch_key", "app_version", "sdk_version")
            if not getattr(self, name)
        ]
        if missing:
            defaults = get_profile(self.profile)
            for name in missing:
                object.__setattr__(self, name, getattr(defaults, name))

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> TuyaSession:
        """Build from a mapping, ignoring unknown keys."""
        if not isinstance(value, dict):
            raise ValueError("Tuya session must be a JSON object")
        missing = [
            f.name
            for f in fields(cls)
            if f.default is MISSING
            and f.default_factory is MISSING
            and f.name not in value
        ]
        if missing:
            raise ValueError(f"Tuya session is missing: {', '.join(missing)}")
        return cls(**{f.name: value[f.name] for f in fields(cls) if f.name in value})

    @classmethod
    def load(cls, path: str | Path) -> TuyaSession:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def save(self, path: str | Path) -> None:
        """Atomic write, creating the file with mode 0600 (not enforced on Windows)."""
        dest = Path(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        temp = dest.with_name(f".{dest.name}.{uuid.uuid4().hex}.tmp")
        try:
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self.to_dict(), handle, indent=2, ensure_ascii=False)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, dest)
        finally:
            temp.unlink(missing_ok=True)

    def __repr__(self) -> str:
        return (
            f"TuyaSession(device_id={self.device_id!r}, api_url={self.api_url!r}, "
            "credentials=REDACTED)"
        )
