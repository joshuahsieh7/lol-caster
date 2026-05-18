"""Capture a real match + timeline from Riot API and save as test fixtures."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv()


async def main(match_id: str, region: str = "americas"):
    from replaycaster.riot.client import RiotClient

    fixtures_dir = Path(__file__).parent.parent / "tests" / "fixtures"
    fixtures_dir.mkdir(parents=True, exist_ok=True)

    client = RiotClient(region=region)
    try:
        print(f"Fetching match {match_id}...")
        match_data = await client._get(f"/lol/match/v5/matches/{match_id}")
        match_path = fixtures_dir / "match_response.json"
        match_path.write_text(json.dumps(match_data, indent=2))
        print(f"  Saved to {match_path}")

        print(f"Fetching timeline...")
        timeline_data = await client._get(f"/lol/match/v5/matches/{match_id}/timeline")
        timeline_path = fixtures_dir / "timeline_response.json"
        timeline_path.write_text(json.dumps(timeline_data, indent=2))
        print(f"  Saved to {timeline_path}")
    finally:
        await client.close()

    print("\nDone! Fixtures saved.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/capture_fixture.py <MATCH_ID> [REGION]")
        print("Example: python scripts/capture_fixture.py NA1_4953479763 americas")
        sys.exit(1)

    match_id = sys.argv[1]
    region = sys.argv[2] if len(sys.argv) > 2 else "americas"
    asyncio.run(main(match_id, region))
