"""Regions, app profiles and session compatibility."""

from dataclasses import replace
from typing import Any

import pytest

from tuya_consumer import (
    REGIONS,
    TUYA_SMART,
    TuyaHTTPClient,
    TuyaSession,
    register_profile,
)
from tuya_consumer.http_client import build_request
from tuya_consumer.regions import resolve_api_url

FIELDS: dict[str, Any] = {
    "sid": "sid",
    "ecode": "ecode",
    "device_id": "a" * 44,
    "api_url": REGIONS["us"],
    "country_code": "1",
}


def test_region_or_url_but_not_both():
    assert resolve_api_url("US") == REGIONS["us"]
    for bad in (
        {},
        {"region": "eu", "api_url": REGIONS["eu"]},
        {"region": "mars"},
        {"api_url": "http://example.invalid"},
    ):
        with pytest.raises(ValueError):
            resolve_api_url(**bad)


def test_custom_profile_changes_identity_and_signature():
    custom = replace(
        TUYA_SMART, name="custom", client_id="other", app_secrets=("x", "y")
    )
    arguments: dict[str, Any] = {
        "device_id": "a" * 44,
        "request_id": "rid",
        "timestamp": 1,
    }
    default = build_request("test.api", "1.0", **arguments)
    other = build_request("test.api", "1.0", profile=custom, **arguments)
    assert other.params["clientId"] == "other"
    assert other.params["sign"] != default.params["sign"]
    assert other.key != default.key

    register_profile(custom)
    with TuyaHTTPClient(session=TuyaSession(profile="custom", **FIELDS)) as client:
        assert client.profile is custom
        assert client.api_url == REGIONS["us"]


def test_session_files_with_extra_keys_still_load():
    older = {**FIELDS, "client_id": "x", "ch_key": "y", "app_version": "7.10.6"}
    assert TuyaSession.from_dict(older).profile == TUYA_SMART.name
    with pytest.raises(ValueError, match="ecode"):
        TuyaSession.from_dict({k: v for k, v in FIELDS.items() if k != "ecode"})


def test_profile_repr_hides_secrets():
    assert TUYA_SMART.app_secrets[0] not in repr(TUYA_SMART)
