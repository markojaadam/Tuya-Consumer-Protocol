"""List the account's devices without printing their local keys."""

import sys

from tuya_consumer import TuyaHTTPClient, TuyaSession, list_devices

session = TuyaSession.load(sys.argv[1] if len(sys.argv) > 1 else "tuya_session.json")
with TuyaHTTPClient(session=session) as client:
    for device in list_devices(client):
        print(
            device.home_id, device.dev_id, device.name or "-", device.product_id or "-"
        )
