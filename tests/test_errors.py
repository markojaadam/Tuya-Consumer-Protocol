"""Every failure surfaces as a TuyaError subclass."""

import httpx
import pytest

from tuya_consumer import (
    TuyaConnectionError,
    TuyaError,
    TuyaHTTPClient,
    TuyaProtocolError,
    TuyaSession,
)

SESSION = TuyaSession(
    sid="sid",
    ecode="ecode",
    device_id="a" * 44,
    api_url="https://a1.tuyaeu.com/api.json",
    country_code="1",
)


def _call(handler):
    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as http,
        TuyaHTTPClient(session=SESSION, http=http) as client,
    ):
        client.call("test.api", "1.0")


def _unreachable(request):
    raise httpx.ConnectError("offline", request=request)


@pytest.mark.parametrize(
    ("handler", "expected"),
    [
        (_unreachable, TuyaConnectionError),
        (lambda request: httpx.Response(503), TuyaConnectionError),
        (lambda request: httpx.Response(200, text="<html>"), TuyaProtocolError),
        (lambda request: httpx.Response(200, json=[1]), TuyaProtocolError),
        (
            lambda request: httpx.Response(
                200, json={"t": 1, "sign": "bad", "result": "x"}
            ),
            TuyaProtocolError,
        ),
    ],
)
def test_transport_and_protocol_failures(handler, expected):
    with pytest.raises(expected) as caught:
        _call(handler)
    assert isinstance(caught.value, TuyaError)
