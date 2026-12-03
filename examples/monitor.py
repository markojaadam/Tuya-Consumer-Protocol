"""Read-only MQTT monitoring: python examples/monitor.py --dev-id DEVICE_ID"""

import argparse
import json
import time

from tuya_consumer import (
    TuyaHTTPClient,
    TuyaMQTTClient,
    TuyaSession,
    discover_mqtt_endpoint,
    find_local_key,
)

parser = argparse.ArgumentParser()
parser.add_argument("--session", default="tuya_session.json")
parser.add_argument("--dev-id", required=True)
parser.add_argument("--gid", type=int)
parser.add_argument("--seconds", type=float, default=60)
args = parser.parse_args()

session = TuyaSession.load(args.session)
with TuyaHTTPClient(session=session) as http:
    endpoint = discover_mqtt_endpoint(http)
    key = find_local_key(http, args.dev_id, gid=args.gid)


def on_update(dev_id, frame):
    print(
        dev_id,
        frame.sequence,
        frame.origin,
        json.dumps(frame.message, ensure_ascii=False),
    )


client = TuyaMQTTClient(
    session,
    endpoint,
    on_update=on_update,
    on_error=lambda dev_id, exc: print("error", dev_id, exc),
)
client.subscribe_device(args.dev_id, key)
with client:
    time.sleep(args.seconds)
