"""Download Summoner's Rift minimap and champion icons from Data Dragon."""
from __future__ import annotations

import sys
from pathlib import Path

import httpx

ASSETS_DIR = Path(__file__).parent.parent / "replaycaster" / "assets"
DD_VERSION = "14.10.1"
DD_BASE = f"https://ddragon.leagueoflegends.com/cdn/{DD_VERSION}"


def fetch_minimap():
    """Download the Summoner's Rift minimap image."""
    url = f"{DD_BASE}/img/map/map11.png"
    out = ASSETS_DIR / "minimap.png"
    print(f"Downloading minimap → {out}")
    resp = httpx.get(url)
    resp.raise_for_status()
    out.write_bytes(resp.content)
    print(f"  Saved ({len(resp.content)} bytes)")


def fetch_champion_icons():
    """Download all champion square icons."""
    champs_dir = ASSETS_DIR / "champions"
    champs_dir.mkdir(parents=True, exist_ok=True)

    # Get champion list
    url = f"{DD_BASE}/data/en_US/champion.json"
    print(f"Fetching champion list...")
    resp = httpx.get(url)
    resp.raise_for_status()
    data = resp.json()

    champions = data["data"]
    print(f"  Found {len(champions)} champions")

    for name, info in champions.items():
        icon_url = f"{DD_BASE}/img/champion/{name}.png"
        out = champs_dir / f"{name}.png"
        if out.exists():
            continue
        try:
            resp = httpx.get(icon_url)
            resp.raise_for_status()
            out.write_bytes(resp.content)
        except Exception as e:
            print(f"  Warning: failed to download {name}: {e}")

    print(f"  Downloaded icons to {champs_dir}")


if __name__ == "__main__":
    print("=== ReplayCaster Asset Downloader ===\n")
    fetch_minimap()
    print()
    fetch_champion_icons()
    print("\nDone!")
