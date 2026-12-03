# tuya-consumer-protocol

**Unofficial**, experimental Python 3.10+ protocol toolkit for the Tuya Smart **consumer** Android API (`et=3`) and MQTT application protocol **2.3**.

It uses the working consumer login/MQTT capture protocol and **does not need a Tuya IoT developer-cloud account**. Intended as a reusable transport/crypto dependency for Home Assistant `tuya_raw`, initially for BEOK, SALCAR, Immax and Tuya IR emitters. Device-specific DP schemas and IR command formats are deliberately **outside** the core package.

> **Status:** HTTP/MQTT cryptography was checked against the original scripts; MQTT 2.3 inbound subscribe/decode was demonstrated with a real BEOK thermostat in the original test. The refactored PyPI package itself has offline tests but has **not** undergone a separate live integration test. The package is prepared for PyPI; **it has not been uploaded**.

## Install locally

```bash
python -m pip install -e '.[mqtt]'
python -m pip install -e '.[dev]'
pytest
```

For a wheel: `python -m build` (requires the `build` package).

## Authentication (unique device ID per fresh login)

```python
from tuya_consumer import authenticate, TuyaSession

session = authenticate("user@example.com", "password", country_code="36")
session.save("tuya_session.json")  # 0600; contains secrets
```

Or `python examples/login.py --username user@example.com` to avoid a password in shell history.

Each **new call to `authenticate()`** generates an independent, random **44-character lowercase hex `deviceId`**, matching the observed Android app identity format. This is **not** the Tuya IoT device ID (`devId`). The generated ID is reused for the token exchange and login, and saved with the SID/ECODE. Reconnects, authenticated HTTP calls and MQTT then use the **same stored app identity**, avoiding conflicts with the Android app or another fresh login.

To explicitly renew credentials for an existing app identity, use
`authenticate(username, password, device_id=existing_session.device_id)` (or
`async_authenticate(...)`). This does **not** create an independent app identity.

Old `tuya_session.json` files from `tuya_live_login_test.py` remain compatible:

```python
from tuya_consumer import TuyaHTTPClient, TuyaSession
session = TuyaSession.load("tuya_session.json")
with TuyaHTTPClient(session=session) as http:
    homes = http.call("m.life.home.space.list", "1.0")["result"]
```

**Important:** Reusing *the same stored session JSON simultaneously* in several processes still shares an app identity and SID. To obtain fully separate app sessions, authenticate separately for each long-running client (or use a shared daemon). For testing MQTT alone, an additional random MQTT client ID suffix prevents MQTT client ID collisions, but does not create a distinct HTTP session.

## Session expiry and automatic reauthentication (v0.1.2)

Tuya sometimes returns an **unsigned** JSON error envelope (without the usual
`sign`/`result`) containing `errorCode: "USER_SESSION_INVALID"`. The HTTP
clients now recognize that response, as well as a normally encrypted API error,
and raise `TuyaSessionInvalidError` rather than an opaque protocol error.

To enable one-shot reauthentication, supply credentials **to the HTTP client**
and a session-update callback. Reauthentication **reuses the existing app
`device_id`**; only the SID and ECODE are replaced. The failed request is rebuilt
and retried **once** with the renewed credentials. Concurrent invalid-session requests share one refresh via an internal
lock. Other HTTP/API failures are not automatically retried.

```python
from tuya_consumer import TuyaCredentials, TuyaHTTPClient, TuyaSession

session = TuyaSession.load("tuya_session.json")
with TuyaHTTPClient(
    session=session,
    credentials=TuyaCredentials("user@example.com", password),
    on_session_updated=lambda updated: updated.save("tuya_session.json"),
) as http:
    homes = http.call("m.life.home.space.list", "1.0")
```

For async environments, `AsyncTuyaHTTPClient` supports an `async def`
`on_session_updated(session)` callback. The callback should persist the new
session through the host application's protected storage and retire/reconnect
any MQTT connection built with the old SID/ECODE. The core HTTP client does
**not** silently modify an existing MQTT client.

Passwords are **not** stored in `TuyaSession` or `tuya_session.json`. For HA,
provide `username: !secret tuya_consumer_email` and
`password: !secret tuya_consumer_password` in the YAML configuration; Home
Assistant's private Store continues to own the SID/ECODE. Without credentials,
expiry raises `TuyaSessionInvalidError`, and a new login must be supplied
explicitly. A first-use UI prompt/config flow is not implemented yet.

## asyncio HTTP API

```python
from tuya_consumer import AsyncTuyaHTTPClient, TuyaSession
session = TuyaSession.load("tuya_session.json")
async with AsyncTuyaHTTPClient(session=session) as http:
    info = await http.call("smartlife.m.user.info.get", "1.0")
```

For an async login, use `await async_authenticate(username, password)`.

## MQTT (optional `paho-mqtt` dependency)

```python
import time
from tuya_consumer import (
    TuyaSession, TuyaHTTPClient, TuyaMQTTClient,
    discover_mqtt_endpoint, find_local_key,
)

session = TuyaSession.load("tuya_session.json")
with TuyaHTTPClient(session=session) as api:
    endpoint = discover_mqtt_endpoint(api)
    key = find_local_key(api, "YOUR_DEVICE_DEV_ID")


def on_update(dev_id, frame):
    print(dev_id, frame.sequence, frame.origin, frame.message)


client = TuyaMQTTClient(session, endpoint, on_update=on_update)
client.subscribe_device("YOUR_DEVICE_DEV_ID", key)
with client:
    time.sleep(60)  # subscribe + decode updates
    # Explicit write only; uncomment when ready:
    # client.set_dps("YOUR_DEVICE_DEV_ID", {"3": 215})
```

`on_update` runs on paho's **network thread**; for Home Assistant use `loop.call_soon_threadsafe(...)` (or an asyncio queue bridge). `set_dps` returns after MQTT **PUBACK**, which proves broker receipt, not device actuation. Confirm writes through subsequent device state updates.

The MQTT 2.3 payload format is:

```
[b'2.3':3][sequence:4][origin:4][reserved:1][nonce:12][ciphertext:N][tag:16]
└────────────────12-byte AES-GCM AAD────────────────┘
```

GCM key: per-device `localKey` (16/24/32 UTF-8 bytes); MQTT broker username: session SID, password: `MD5(ecode)[8:24]`. Topic directions: subscribe `smart/mb/in/{devId}`, publish `smart/mb/out/{devId}`. Random origin and incremental sequence follow SDK `SandO`.

## Exposed modules

- `session.py`, `identity.py`: session JSON, new app identities, secure atomic persistence.
- `http_crypto.py`, `http_client.py`, `auth.py`: et=3 signing/AES-GCM, RSA password login, sync and async HTTP, per-client automatic SID refresh and single retry.
- `mqtt23.py`, `mqtt_auth.py`, `mqtt_transport.py`: codec, SandO, MQTT credentials, paho-based TLS/QoS 1 transport.
- `devices.py`: home discovery, per-device `localKey`, MQTT broker metadata.

**Limitations:** MQTT 2.2 and earlier are not yet implemented; the captured IR and SALCAR operations may need additional endpoints/payloads. API metadata is tied to a captured Android app version, and login may break if Tuya changes its implementation. Keys and session files are sensitive; never commit them. This library is not affiliated with Tuya.

## Development

```bash
python -m pip install -e '.[dev]'
pytest
ruff check src tests
python -m build
```
