# tuya-consumer-protocol

**Unofficial**, experimental Python 3.10+ client for the Tuya consumer app HTTP API (`et=3`) and MQTT application protocol **2.3**. It logs in with an ordinary app account, so no Tuya IoT developer account is needed.

Not affiliated with or endorsed by Tuya.

## Status

Alpha. The HTTP and MQTT cryptography was checked against a working capture of the Tuya Smart Android app 7.10.6, and MQTT 2.3 inbound decoding was observed with one real thermostat. Since then the code has been refactored and has **offline tests only**.

| Area | Supported | Not supported |
|---|---|---|
| App | Tuya Smart (built-in profile) | Other apps, such as Smart Life, without your own `AppProfile` |
| Login | Email and password | Phone number, MFA, third-party sign-in |
| Region | `eu` exercised live | `us`, `cn`, `in` are configured but untested |
| MQTT | Protocol 2.3 | 2.2 and earlier |

Device-specific DP schemas and IR command formats are out of scope. The app metadata is tied to one app version, and login may stop working if Tuya changes it.

Upgrading from 0.1.2? See [MIGRATION.md](MIGRATION.md).

## Install

```bash
pip install "tuya-consumer-protocol[mqtt] @ git+https://github.com/markojaadam/tuya-consumer-protocol.git"
```

Leave out `[mqtt]` if you only need the HTTP API.

Each release also has a prebuilt wheel attached. To install one, replace `0.2.0` with the version you want:

```bash
pip install "tuya-consumer-protocol[mqtt] @ https://github.com/markojaadam/tuya-consumer-protocol/releases/download/v0.2.0/tuya_consumer_protocol-0.2.0-py3-none-any.whl"
```

## Log in

```python
from tuya_consumer import authenticate

session = authenticate("user@example.com", password, country_code="49", region="eu")
session.save("tuya_session.json")  # mode 0600; contains secrets
```

`country_code` is the international dialling code of the account and `region` is its data center. Pass `api_url=` instead of `region=` for another endpoint. For compatibility with 0.1.2, leaving all of them out selects `"36"` and `eu` with a `DeprecationWarning`. `python examples/login.py` does the same without putting the password in shell history.

Every new login generates its own random app identity (`device_id`, not to be confused with an IoT device's `devId`), so it does not take over the phone app's session. The identity is saved with the session and reused. Processes that share one session file also share that identity; log in separately for each long-running client.

## Devices

```python
from tuya_consumer import TuyaHTTPClient, TuyaSession, list_devices

session = TuyaSession.load("tuya_session.json")
with TuyaHTTPClient(session=session) as api:
    for device in list_devices(api):
        print(device.dev_id, device.name)
    raw = api.call("smartlife.m.user.info.get", "1.0")  # any API by name and version
```

`AsyncTuyaHTTPClient` and the `async_*` functions are the asyncio equivalents.

## Expired sessions

An expired SID raises `TuyaSessionInvalidError`. To renew it automatically, give the client credentials and a callback that stores the new session:

```python
from tuya_consumer import TuyaCredentials

api = TuyaHTTPClient(
    session=session,
    credentials=TuyaCredentials("user@example.com", password),
    on_session_updated=lambda new: new.save("tuya_session.json"),
)
```

The failed request is retried once, and concurrent requests share one login. If Tuya rejects the login, `TuyaAuthError` is raised and no new attempt is made for an hour, so a wrong password cannot hammer the account. Change the cool-down with `auth_retry_after=` (seconds; `None` blocks until `set_credentials()`), which also clears it at once. Passwords are never written to the session.

An MQTT client does not follow along by itself: call `mqtt_client.update_session(new)` from your own thread, not from an MQTT callback.

## MQTT

```python
import time

from tuya_consumer import TuyaMQTTClient, discover_mqtt_endpoint, find_local_key

with TuyaHTTPClient(session=session) as api:
    endpoint = discover_mqtt_endpoint(api)
    key = find_local_key(api, "DEVICE_ID")


def on_update(dev_id, frame):
    print(dev_id, frame.dps)


client = TuyaMQTTClient(session, endpoint, on_update=on_update)
client.subscribe_device("DEVICE_ID", key)
with client:
    # client.set_dps("DEVICE_ID", {"3": 215})  # writes to the device
    time.sleep(60)
```

- Callbacks run on paho's network thread. In asyncio programs hand off with `loop.call_soon_threadsafe(...)`.
- Inside a callback, publish with `wait=False`; blocking calls raise `RuntimeError`.
- `on_error(dev_id, exc)` reports messages that failed to decode or process. `on_connection_error(dev_id_or_None, exc)` reports refused connections and subscriptions.
- `set_dps` returning means the broker received the message, not that the device applied it. Confirm with a later state update.

## Errors

All library failures derive from `TuyaError`: `TuyaAPIError` (with `TuyaSessionInvalidError` and `TuyaAuthError`), `TuyaProtocolError` and `TuyaConnectionError` (with `TuyaTimeoutError`). Invalid arguments raise `ValueError` or `TypeError`. Several classes also inherit from `RuntimeError`, `httpx` errors and other types for compatibility; see [MIGRATION.md](MIGRATION.md).

## Other apps and locales

```python
from dataclasses import replace

from tuya_consumer import TUYA_SMART, ClientInfo, register_profile

profile = replace(
    TUYA_SMART, name="my_app", client_id="...", app_secrets=("...", "...")
)
register_profile(profile)  # needed again before loading a session saved with it
info = ClientInfo(lang="de_DE", time_zone="Europe/Berlin")
```

Pass `profile=` and `client_info=` to `authenticate()` or the clients. A different app normally needs its own package name, channel key and certificate fingerprint too.

## Protocol notes

MQTT 2.3 payload:

```
[b'2.3':3][sequence:4][origin:4][reserved:1][nonce:12][ciphertext:N][tag:16]
└────────────────12-byte AES-GCM AAD────────────────┘
```

The AES-GCM key is the device `localKey`. The broker username is the SID and the password is `MD5(ecode)[8:24]`. Updates arrive on `smart/mb/in/{devId}`; commands go to `smart/mb/out/{devId}`.

## Security

Session files, passwords and `localKey` values are secrets. Never commit them or paste them into issues. Use this only with accounts and devices you own or are authorized to manage.

## Development

You need [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run task check   # lint, types, format check, tests
```

Other tasks: `fmt` (format and fix lint), `test-one <path>` (one module on a single core), `test-cov` (fails below 80% coverage) and `test-cov-report` (HTML report in `cov_html/`).

The QA workflow runs the same tasks on every branch push and pull request. `uv.lock` fixes the tool versions; run `uv lock --upgrade` to update them.

To release, set `__version__` in `src/tuya_consumer/__init__.py`, commit, then push a matching `v` tag (for example `v0.2.0`). The release workflow runs the same QA, builds the wheel and attaches it to the GitHub release, creating the release if needed.

Changes to `main` go through a pull request with passing QA and an approval, and only admins can bypass that or create `v*` tags. The rules are in `.github/rulesets/`; `scripts/protect-repo.sh` applies them.

## License

MIT. The license covers this code, not Tuya's services, trademarks or the app identifiers in `profiles.py`.
