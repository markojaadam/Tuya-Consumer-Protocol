# Migrating from 0.1.2 to 0.2.0

Most 0.1.2 code runs unchanged. No stored data needs converting.

## Upgrade

1. Keep your 0.1.2 wheel for rollback.
2. Build and install into the application's environment, then restart the application:

   ```bash
   python -m build --wheel
   ```

   ```bash
   pip install "dist/tuya_consumer_protocol-0.2.0-py3-none-any.whl[mqtt]"
   ```

Rollback is reinstalling the 0.1.2 wheel. Session data saved by 0.2.0 still loads in 0.1.2, which ignores the added `profile` key.

## Behaviour you must check

| Change | What to do |
|---|---|
| If Tuya **rejects an automatic re-login**, the client raises `TuyaAuthError` and waits one hour before trying again. 0.1.2 retried on every call. | Nothing for temporary rejections. After fixing a password, call `client.set_credentials(...)` or recreate the client. Tune with `auth_retry_after=` (`None` never retries). |
| Inside an MQTT callback, `publish_device`/`set_dps` with the default `wait=True`, `subscribe_device` while connected, `connect` and `update_session` raise `RuntimeError`. In 0.1.2 they blocked and timed out. | Publish with `wait=False`, or hand off to another thread or the event loop. |
| `subscribe_device` rejects device IDs containing `/`, `+` or `#`. | Subscribe each device by its own ID. |
| A client built **without a session** requires an HTTPS `api_url`. | Use HTTPS. |
| A refused MQTT connection or subscription raises at once instead of after the timeout. The error is still a `TimeoutError`. | Make sure retry loops have a delay of their own. |

## Exception differences

Ordinary `except` clauses for `TuyaAPIError`, `TuyaSessionInvalidError`, `RuntimeError`, `ValueError`, `TimeoutError`, `OSError` (MQTT connect), `InvalidTag` and the `httpx` errors keep matching. These do not:

- Specific MQTT connect errors such as `ssl.SSLError`, `socket.gaierror` or `ConnectionRefusedError` are now `TuyaMQTTConnectError`; the original is in `__cause__`.
- Specific `httpx` subclasses such as `ReadTimeout` are reported as their general kind (`TimeoutException`, `ConnectError`, `TransportError`, `HTTPError`).
- A corrupt gzip response is `TuyaProtocolError`, no longer `OSError`.
- User info without a `result` is `TuyaProtocolError`, no longer `KeyError`.
- Session data missing `sid`, `ecode` or `device_id` raises `ValueError`, no longer `TypeError`.
- Message texts and exact class names differ, so do not match on them.

## Recommended, not required

| 0.1.2 style (still works) | Preferred |
|---|---|
| `authenticate(user, password)` | `authenticate(user, password, country_code="36", region="eu")` |
| `TuyaHTTPClient()` without a session | `TuyaHTTPClient(region="eu")` |
| `from tuya_consumer.constants import HOME_LIST_API` and manual home loop | `list_homes()`, `list_devices()` and their `async_` forms; `Device.raw` holds the full record |
| Closing and rebuilding the MQTT client after renewal | `mqtt_client.update_session(new_session)` |
| Connection problems seen only as exceptions | `on_connect`, `on_disconnect`, `on_connection_error` |

The first two emit `DeprecationWarning`. The defaults (`"36"`, EU) apply only to the old call shape: passing `region=` requires `country_code`. `tuya_consumer.constants` holds read-only aliases; reassigning them has no effect.

## Home Assistant style consumers

An integration that loads a stored session, polls with `AsyncTuyaHTTPClient`, and drives `TuyaMQTTClient` through executor jobs needs **no code change**. Two things are worth adding later:

- Catch `TuyaAuthError` and ask the user for new credentials.
- Consider `update_session` in place of rebuilding the MQTT client. It blocks, so run it in an executor.
