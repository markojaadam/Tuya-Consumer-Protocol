"""Exceptions must still match the types v0.1.2 raised."""

import httpx
import pytest
from compat_helpers import V012_SESSION
from cryptography.exceptions import InvalidTag

from tuya_consumer import (
    TuyaAPIError,
    TuyaConnectionError,
    TuyaCredentials,
    TuyaError,
    TuyaHTTPClient,
    TuyaSession,
    TuyaSessionInvalidError,
    decode_frame,
    encode_frame,
)


def call(handler, **options):
    session = TuyaSession.from_dict(V012_SESSION)
    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as http,
        TuyaHTTPClient(session=session, http=http, **options) as client,
    ):
        client.call("test.api", "1.0")


def raising(kind):
    def handler(request):
        raise kind("synthetic", request=request)

    return handler


@pytest.mark.parametrize(
    "kind",
    [httpx.ConnectError, httpx.ReadTimeout, httpx.ReadError, httpx.DecodingError],
)
def test_transport_failures_still_match_httpx(kind):
    expected = next(
        base
        for base in (
            httpx.TimeoutException,
            httpx.ConnectError,
            httpx.TransportError,
            httpx.HTTPError,
        )
        if issubclass(kind, base)
    )
    with pytest.raises(expected) as caught:
        call(raising(kind))
    assert isinstance(caught.value, TuyaConnectionError)
    assert isinstance(caught.value.__cause__, kind)
    assert isinstance(caught.value, TimeoutError) is (
        expected is httpx.TimeoutException
    )


def test_status_error_keeps_response():
    with pytest.raises(httpx.HTTPStatusError) as caught:
        call(lambda request: httpx.Response(503))
    assert caught.value.response.status_code == 503
    assert caught.value.request.method == "POST"
    assert isinstance(caught.value, TuyaError)


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (httpx.Response(200, text="<html>"), "NON_JSON_RESPONSE"),
        (httpx.Response(200, json=[]), "INVALID_ENVELOPE"),
    ],
)
def test_malformed_responses_are_still_api_errors(response, code):
    with pytest.raises(TuyaAPIError) as caught:
        call(lambda request: response)
    assert (caught.value.api, caught.value.code) == ("test.api", code)
    assert isinstance(caught.value, (ValueError, RuntimeError))


def test_api_errors_are_still_runtime_errors():
    with pytest.raises(RuntimeError):
        call(
            lambda request: httpx.Response(
                200, json={"errorCode": "USER_SESSION_INVALID"}
            )
        )


def test_wrong_key_still_raises_invalid_tag():
    frame = encode_frame(local_key="0" * 16, sequence=1, origin=1, protocol=4, data={})
    with pytest.raises(InvalidTag):
        decode_frame(frame, "1" * 16)


def test_garbled_login_response_is_not_latched_as_a_rejected_password():
    attempts = []

    def handler(request):
        if b"username.token.get" in request.content:
            attempts.append(1)
            return httpx.Response(200, text="<html>")
        return httpx.Response(200, json={"errorCode": "USER_SESSION_INVALID"})

    session = TuyaSession.from_dict(V012_SESSION)
    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as http,
        TuyaHTTPClient(
            session=session, http=http, credentials=TuyaCredentials("u", "p")
        ) as client,
    ):
        for _ in range(2):
            with pytest.raises(TuyaAPIError) as caught:
                client.call("test.api", "1.0")
            assert caught.value.code == "NON_JSON_RESPONSE"
            assert not isinstance(caught.value, TuyaSessionInvalidError)
    assert len(attempts) == 2
