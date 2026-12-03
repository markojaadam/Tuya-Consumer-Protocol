"""Create a fresh device identity and login session. Password is never saved."""
import argparse
from getpass import getpass

from tuya_consumer import authenticate

parser = argparse.ArgumentParser()
parser.add_argument("--username", required=True)
parser.add_argument("--country-code", default="36")
parser.add_argument("--session", default="tuya_session.json")
args = parser.parse_args()

session = authenticate(args.username, getpass("Tuya password: "), country_code=args.country_code)
session.save(args.session)
print(f"Session saved: {args.session} (new app device identity; restrictive permissions)")
