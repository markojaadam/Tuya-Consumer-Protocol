"""Demonstrate the async HTTP API for Home Assistant-style integrations."""
import asyncio
import sys

from tuya_consumer import AsyncTuyaHTTPClient, TuyaSession


async def main(session_path: str) -> None:
    session = TuyaSession.load(session_path)
    async with AsyncTuyaHTTPClient(session=session) as client:
        result = await client.call("m.life.home.space.list", "1.0")
        print("Homes:", len(result.get("result", [])))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "tuya_session.json"))
