"""Interface expectations of consumers written for v0.1.2 (synthetic data only)."""

import asyncio
import warnings
from functools import partial

import httpx
import pytest
from compat_helpers import LOCAL_KEY, V012_SESSION, SyntheticServer

from tuya_consumer import (
    AsyncTuyaHTTPClient,
    TuyaCredentials,
    TuyaHTTPClient,
    TuyaSession,
    async_discover_mqtt_endpoint,
    authenticate,
    find_local_key,
)
from tuya_consumer.http_client import build_request


@pytest.fixture
def server(monkeypatch):
    """Route clients that create their own httpx client to the synthetic server."""
    fake = SyntheticServer()
    for name in ("Client", "AsyncClient"):
        real = getattr(httpx, name)
        monkeypatch.setattr(
            httpx,
            name,
            lambda *a, _real=real, **kw: _real(
                *a, transport=httpx.MockTransport(fake), **kw
            ),
        )
    return fake


def test_constants_module():
    from tuya_consumer import constants
    from tuya_consumer.constants import GROUP_DEVICE_LIST_API, HOME_LIST_API

    assert HOME_LIST_API == "m.life.home.space.list"
    assert GROUP_DEVICE_LIST_API == "m.life.my.group.device.list"
    for name in constants.__all__:
        assert getattr(constants, name)


def test_login_with_only_username_and_password(server):
    with pytest.warns(DeprecationWarning):
        session = partial(authenticate, "user@example.invalid", "password")()
    assert session.api_url == V012_SESSION["api_url"]
    assert session.country_code == "36"
    assert set(V012_SESSION) <= set(session.to_dict())


def test_region_still_requires_country_code():
    with pytest.raises(ValueError, match="country_code"):
        authenticate("user@example.invalid", "password", region="us")


def test_stored_session_loads_without_warnings_and_allows_rollback(tmp_path):
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        session = TuyaSession.from_dict(V012_SESSION)
    session.save(tmp_path / "s.json")
    assert TuyaSession.load(tmp_path / "s.json") == session
    saved = session.to_dict()
    # v0.1.2 picks its known keys out of the mapping, so it must find them unchanged.
    assert {k: saved[k] for k in V012_SESSION} == V012_SESSION


def test_positional_construction_and_attributes():
    session = TuyaSession("sid", "ecode", "a" * 44, "https://example.invalid/api.json")
    assert (session.client_id, session.ch_key) == ("3cxxt3au9x33ytvq3h9j", "3f7060ea")
    assert (session.app_version, session.sdk_version) == ("7.10.6", "7.10.0")
    assert session.country_code == "36"


def test_stored_app_metadata_is_sent_like_v012(server):
    stored = {
        **V012_SESSION,
        "client_id": "cid",
        "ch_key": "chk",
        "app_version": "1.2.3",
        "sdk_version": "4.5.6",
    }
    with TuyaHTTPClient(session=TuyaSession.from_dict(stored)) as client:
        client.call("test.api", "1.0")
    form = server.requests[0]
    assert (
        form["clientId"],
        form["chKey"],
        form["appVersion"],
        form["sdkVersion"],
    ) == (
        "cid",
        "chk",
        "1.2.3",
        "4.5.6",
    )
    assert server.headers[0]["user-agent"] == "Thing-UA=APP/Android/1.2.3/SDK/4.5.6"


def test_build_request_overrides():
    context = build_request("a", "1", device_id="d", app_version="9", client_id="c")
    assert (context.params["appVersion"], context.params["clientId"]) == ("9", "c")


def test_client_without_session_or_region():
    with pytest.warns(DeprecationWarning), TuyaHTTPClient() as client:
        assert client.api_url == V012_SESSION["api_url"]


def test_api_url_alongside_session_is_ignored():
    session = TuyaSession.from_dict(V012_SESSION)
    with (
        pytest.warns(DeprecationWarning),
        TuyaHTTPClient(
            session=session, api_url="https://other.invalid/api.json"
        ) as client,
    ):
        assert client.api_url == session.api_url


def test_find_local_key_keyword_and_early_exit(server):
    with TuyaHTTPClient(session=TuyaSession.from_dict(V012_SESSION)) as client:
        assert find_local_key(client, device_id="synthetic-device") == LOCAL_KEY
    assert [r["a"] for r in server.requests] == [
        "m.life.home.space.list",
        "m.life.my.group.device.list",
    ]


@pytest.mark.asyncio
async def test_async_snapshot_and_renewal_as_used_by_a_host_application(server):
    from tuya_consumer.constants import GROUP_DEVICE_LIST_API, HOME_LIST_API

    server.expired = {"old-sid"}
    saved = []

    async def on_session_updated(updated):
        saved.append(updated.to_dict())

    build = partial(
        AsyncTuyaHTTPClient,
        session=TuyaSession.from_dict(V012_SESSION),
        credentials=TuyaCredentials("user@example.invalid", "password"),
        on_session_updated=on_session_updated,
    )
    client = await asyncio.get_running_loop().run_in_executor(None, build)
    homes = await client.call(HOME_LIST_API, "1.0")
    for home in homes["result"]:
        await client.call(GROUP_DEVICE_LIST_API, "2.2", payload={"gid": home["gid"]})
    endpoint = await async_discover_mqtt_endpoint(client)
    await client.aclose()

    assert endpoint.host == "mqtt.example.invalid"
    assert [s["sid"] for s in saved] == ["new-sid"]
    assert saved[0]["device_id"] == V012_SESSION["device_id"]
    assert {r["deviceId"] for r in server.requests} == {V012_SESSION["device_id"]}
