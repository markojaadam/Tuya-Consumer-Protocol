"""Create a new app identity and login session. The password is never saved."""

import argparse
from getpass import getpass

from tuya_consumer import REGIONS, authenticate

parser = argparse.ArgumentParser()
parser.add_argument("--username", required=True)
parser.add_argument(
    "--country-code", required=True, help="dialling code, e.g. 1, 44, 49"
)
parser.add_argument("--region", required=True, choices=sorted(REGIONS))
parser.add_argument("--session", default="tuya_session.json")
args = parser.parse_args()

session = authenticate(
    args.username,
    getpass("Tuya password: "),
    country_code=args.country_code,
    region=args.region,
)
session.save(args.session)
print(f"Session saved to {args.session}. It contains secrets; keep it private.")
