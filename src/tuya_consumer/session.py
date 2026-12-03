"""Read/write the tuya_session.json format produced by the original login script."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import time
import uuid
from typing import Any


@dataclass(frozen=True, repr=False)
class TuyaSession:
    sid: str
    ecode: str
    device_id: str  # Tuya app installation ID; NOT the IoT device ID
    api_url: str = "https://a1.tuyaeu.com/api.json"
    client_id: str = "3cxxt3au9x33ytvq3h9j"
    ch_key: str = "3f7060ea"
    app_version: str = "7.10.6"
    sdk_version: str = "7.10.0"
    country_code: str = "36"
    created_at: int = field(default_factory=lambda: int(time.time()))

    def __post_init__(self) -> None:
        if not all((self.sid, self.ecode, self.device_id)):
            raise ValueError("TuyaSession requires nonempty sid, ecode, device_id")
        if not self.api_url.startswith("https://"):
            raise ValueError("api_url must use HTTPS")

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> TuyaSession:
        if not isinstance(value, dict):
            raise ValueError("Tuya session must be a JSON object")
        kwargs = {name: value[name] for name in cls.__dataclass_fields__ if name in value}
        return cls(**kwargs)

    @classmethod
    def load(cls, path: str | Path) -> TuyaSession:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    def to_dict(self) -> dict[str, Any]:
        return {
            "api_url": self.api_url,
            "device_id": self.device_id,
            "client_id": self.client_id,
            "ch_key": self.ch_key,
            "app_version": self.app_version,
            "sdk_version": self.sdk_version,
            "country_code": self.country_code,
            "sid": self.sid,
            "ecode": self.ecode,
            "created_at": self.created_at,
        }

    def save(self, path: str | Path) -> None:
        """Atomic session write, mode 0600 even when replacing an existing file."""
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
        return f"TuyaSession(device_id={self.device_id!r}, api_url={self.api_url!r}, credentials=REDACTED)"
