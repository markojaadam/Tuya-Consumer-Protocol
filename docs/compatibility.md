# Backward compatibility assessment: 0.1.2 to 0.2.0

## Scope and method

Compared: the initial commit (0.1.2) with 0.2.0 before the compatibility work, by reading the history and diffing public names and signatures. Usage was taken from one Home Assistant integration that consumes the library directly, and a second one that uses it only through the first.

## What the known consumer uses

| Interface | Use |
|---|---|
| `authenticate(username, password)` | First login, no other arguments |
| `TuyaSession.from_dict`, `.load`, `.to_dict` | Host-application storage and one-time file import |
| `tuya_consumer.constants` | `HOME_LIST_API`, `GROUP_DEVICE_LIST_API` |
| `AsyncTuyaHTTPClient(session=, credentials=, on_session_updated=)`, `.call`, `.aclose` | Polling and renewal |
| `TuyaCredentials`, `async_discover_mqtt_endpoint` | Renewal and MQTT setup |
| `TuyaMQTTClient(session, endpoint, on_update=, on_error=)` | `subscribe_device`, `connect`, `set_dps`, `close`, from executor threads |
| `MQTT23Frame.protocol`, `.dps`, `.message["t"]` | State updates |

The second integration calls only methods of the first and has no direct dependency.

## Breaks found and their resolution

| Area | Break in unfixed 0.2.0 | Affects known consumer | Resolution |
|---|---|---|---|
| Module | `tuya_consumer.constants` removed | **Yes**: every snapshot failed, so MQTT never started | Alias module |
| Signature | `authenticate` required `country_code` and `region`/`api_url` | **Yes**: first login failed | Old defaults for the old call shape |
| Signature | Clients without a session required a region | No | EU default |
| Signature | `api_url` with a session raised | No | Ignored again, with a warning |
| Signature | `find_local_key(device_id=)` renamed to `dev_id=` | No | Name restored |
| Signature | `build_request` lost four metadata arguments | No | Restored as overrides |
| Data | `TuyaSession` lost fields; positional order changed; `country_code`, `api_url` required | No for default values | Fields, order and defaults restored |
| Behaviour | Stored `client_id`, `ch_key`, versions ignored | Only if stored values differ from the built-in ones | Stored values used again |
| Behaviour | `find_local_key` queried every home before matching | No | Stops at first match |
| Exceptions | API errors no longer `RuntimeError` | No | Base class added |
| Exceptions | HTTP failures no longer `httpx` errors | No | Combined subclasses |
| Exceptions | Malformed responses no longer `TuyaAPIError` | No | `TuyaResponseError` is both |
| Exceptions | AES failures no longer `InvalidTag` | No | `TuyaDecryptError` is both |
| Exceptions | MQTT refusals and connect failures no longer `TimeoutError`/`OSError` | No | Combined subclasses |
| Exceptions | Unserializable DPS no longer `TypeError` | No | Not wrapped |
| Callbacks | `on_error` also received connection errors, with `dev_id=None` | **Yes**: misleading log messages | Separate `on_connection_error` |
| Callbacks | `close()` refused inside a callback | No | Allowed again |

## Intentionally kept

These are improvements of 0.2.0 that change behaviour. See [MIGRATION.md](../MIGRATION.md).

- A rejected automatic login is not repeated for one hour (`auth_retry_after`). **This is the one with operational impact**: after a temporary rejection the known consumer recovers on its first poll after the cool-down, instead of on the next poll.
- Blocking MQTT calls inside callbacks raise instead of timing out.
- Wildcard device IDs are refused.
- HTTPS is required for every endpoint.
- Refused MQTT connections and subscriptions fail immediately.

Protocol and authentication wire behaviour was not changed by the compatibility work.

## Verification

- Regression tests: `tests/test_compat_*.py`, using synthetic data only.
- A one-off run of the real consumer's bridge class under Home Assistant's Python, against a synthetic server and a local MQTT stub, with non-local connections blocked. It covered a stored session with renewal, a password-only first login and a session file import. With 0.1.2 and 0.2.0 the API request sequence and app metadata, published DPS, MQTT connection count, listener notifications and stored session fields (ignoring timestamps, random IDs and the new `profile` key) were identical. The unfixed 0.2.0 failed this run.

Not covered: a running Home Assistant instance, a real Tuya account or broker, and real devices.
