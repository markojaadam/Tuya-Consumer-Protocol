"""Consumer API endpoints per data-center region.

Only ``eu`` has been exercised live.
"""

from __future__ import annotations

REGIONS: dict[str, str] = {
    "eu": "https://a1.tuyaeu.com/api.json",
    "us": "https://a1.tuyaus.com/api.json",
    "cn": "https://a1.tuyacn.com/api.json",
    "in": "https://a1.tuyain.com/api.json",
}


def resolve_api_url(region: str | None = None, api_url: str | None = None) -> str:
    """Return the endpoint for exactly one of ``region`` or ``api_url``."""
    if (region is None) == (api_url is None):
        raise ValueError("Provide exactly one of region or api_url")
    if region is not None:
        try:
            return REGIONS[region.lower()]
        except KeyError:
            known = ", ".join(sorted(REGIONS))
            raise ValueError(
                f"Unknown region {region!r}; expected one of: {known}"
            ) from None
    assert api_url is not None  # exactly one of the two is set
    if not api_url.startswith("https://"):
        raise ValueError("api_url must use HTTPS")
    return api_url
