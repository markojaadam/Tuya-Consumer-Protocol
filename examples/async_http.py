"""The asyncio HTTP API."""

import asyncio
import sys

from tuya_consumer import AsyncTuyaHTTPClient, TuyaSession, async_list_homes


async def main(session_path: str) -> None:
    session = TuyaSession.load(session_path)
    async with AsyncTuyaHTTPClient(session=session) as client:
        print("Homes:", len(await async_list_homes(client)))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "tuya_session.json"))
