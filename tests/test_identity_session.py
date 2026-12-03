import json
import os
import re

import pytest

from tuya_consumer import TuyaHTTPClient, TuyaSession, new_app_device_id
from tuya_consumer.http_client import build_request


def make_session(**fields):
    return TuyaSession(
        api_url="https://a1.tuyaeu.com/api.json", country_code="1", **fields
    )


def test_new_ids_unique_format():
    ids = [new_app_device_id() for _ in range(100)]
    assert len(set(ids)) == 100
    assert all(re.fullmatch(r"[a-f0-9]{44}", value) for value in ids)


def test_client_auto_generates_identity_and_reuses_session():
    with TuyaHTTPClient(region="eu") as first, TuyaHTTPClient(region="eu") as second:
        assert first.device_id != second.device_id
    session = make_session(sid="sid", ecode="ecode", device_id="a" * 44)
    with TuyaHTTPClient(session=session) as resumed:
        assert resumed.device_id == "a" * 44
    with pytest.raises(ValueError):
        TuyaHTTPClient(session=session, device_id="b" * 44)


def test_session_file_preserves_identity_and_restricts_permissions(tmp_path):
    session = make_session(
        sid="SID-SENSITIVE", ecode="ECODE-SENSITIVE", device_id="b" * 44
    )
    target = tmp_path / "subfolder" / "tuya_session.json"
    session.save(target)
    assert os.stat(target).st_mode & 0o777 == 0o600
    assert TuyaSession.load(target) == session
    assert "SID-SENSITIVE" not in repr(session)
    assert "ECODE-SENSITIVE" not in repr(session)
    assert json.loads(target.read_text())["device_id"] == "b" * 44


def test_request_same_session_device_id_across_calls():
    session = make_session(sid="testsid", ecode="testecode", device_id="c" * 44)
    first = build_request(
        "m.life.home.space.list",
        "1.0",
        device_id=session.device_id,
        sid=session.sid,
        ecode=session.ecode,
    )
    second = build_request(
        "smartlife.m.user.info.get",
        "1.0",
        device_id=session.device_id,
        sid=session.sid,
        ecode=session.ecode,
    )
    assert first.params["deviceId"] == second.params["deviceId"] == session.device_id
    assert first.params["requestId"] != second.params["requestId"]
