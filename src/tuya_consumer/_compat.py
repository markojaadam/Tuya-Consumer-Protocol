"""Defaults kept so that code written for v0.1.2 keeps working."""

from __future__ import annotations

import warnings

from .regions import REGIONS

DEFAULT_API_URL = REGIONS["eu"]
DEFAULT_COUNTRY_CODE = "36"


def warn_legacy(message: str) -> None:
    warnings.warn(f"{message} (v0.1.2 compatibility)", DeprecationWarning, stacklevel=3)
