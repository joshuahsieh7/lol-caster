from __future__ import annotations

import asyncio

import httpx

from replaycaster.config import settings
from replaycaster.riot.models import MatchDto, TimelineDto

REGION_ROUTING = {
    "na1": "americas",
    "br1": "americas",
    "la1": "americas",
    "la2": "americas",
    "euw1": "europe",
    "eun1": "europe",
    "tr1": "europe",
    "ru": "europe",
    "kr": "asia",
    "jp1": "asia",
    "oc1": "sea",
    "ph2": "sea",
    "sg2": "sea",
    "th2": "sea",
    "tw2": "sea",
    "vn2": "sea",
    # Allow passing routing values directly
    "americas": "americas",
    "europe": "europe",
    "asia": "asia",
    "sea": "sea",
}


class RiotClient:
    def __init__(self, api_key: str | None = None, region: str = "americas"):
        self.api_key = api_key or settings.riot_api_key
        routing = REGION_ROUTING.get(region, region)
        self.base_url = f"https://{routing}.api.riotgames.com"
        self._semaphore = asyncio.Semaphore(5)
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={"X-Riot-Token": self.api_key},
                timeout=30.0,
            )
        return self._client

    async def _get(self, path: str) -> dict:
        async with self._semaphore:
            client = await self._get_client()
            for attempt in range(3):
                resp = await client.get(path)
                if resp.status_code == 429:
                    retry_after = int(resp.headers.get("Retry-After", 5))
                    await asyncio.sleep(retry_after)
                    continue
                resp.raise_for_status()
                return resp.json()
            raise RuntimeError(f"Rate limited after 3 retries: {path}")

    async def get_match(self, match_id: str) -> MatchDto:
        data = await self._get(f"/lol/match/v5/matches/{match_id}")
        return MatchDto.model_validate(data)

    async def get_timeline(self, match_id: str) -> TimelineDto:
        data = await self._get(f"/lol/match/v5/matches/{match_id}/timeline")
        return TimelineDto.model_validate(data)

    async def close(self):
        if self._client:
            await self._client.aclose()
            self._client = None
