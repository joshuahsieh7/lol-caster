"""League Client Update (LCU) API client for replay management."""

from __future__ import annotations

import platform
import ssl
from pathlib import Path

import httpx
from rich.console import Console

_console = Console()


def _find_lockfile() -> Path:
    """Find the League Client lockfile based on the platform."""
    system = platform.system()
    if system == "Darwin":
        candidates = [
            Path("/Applications/League of Legends.app/Contents/LoL/lockfile"),
            Path.home() / "Applications" / "League of Legends.app" / "Contents" / "LoL" / "lockfile",
        ]
    elif system == "Windows":
        candidates = [
            Path("C:/Riot Games/League of Legends/lockfile"),
            Path("D:/Riot Games/League of Legends/lockfile"),
        ]
    else:
        candidates = []

    for path in candidates:
        if path.exists():
            return path

    raise FileNotFoundError(
        "League Client lockfile not found. Is the League client running?"
    )


def _parse_lockfile(lockfile: Path) -> dict[str, str]:
    """Parse lockfile into connection details."""
    content = lockfile.read_text().strip()
    parts = content.split(":")
    if len(parts) < 5:
        raise ValueError(f"Invalid lockfile format: {content}")

    return {
        "name": parts[0],
        "pid": parts[1],
        "port": parts[2],
        "password": parts[3],
        "protocol": parts[4],
    }


class LCUClient:
    """Client for the League Client Update API."""

    def __init__(self):
        lockfile = _find_lockfile()
        info = _parse_lockfile(lockfile)
        self.base_url = f"https://127.0.0.1:{info['port']}"
        self.auth = ("riot", info["password"])

    def _client(self) -> httpx.Client:
        """Create an HTTP client that trusts the LCU's self-signed cert."""
        return httpx.Client(
            base_url=self.base_url,
            auth=self.auth,
            verify=False,
            timeout=30.0,
        )

    def download_replay(self, game_id: int) -> bool:
        """Download a replay file. Returns True if successful."""
        with self._client() as client:
            # Check if replay is already downloaded
            resp = client.get(f"/lol-replays/v1/rofls/{game_id}")
            if resp.status_code == 200:
                state = resp.json().get("state", "")
                if state == "watch":
                    _console.print(f"  Replay already downloaded (game {game_id})")
                    return True

            # Trigger download
            resp = client.post(
                f"/lol-replays/v1/rofls/{game_id}/download",
                json={"componentType": "replay-button_match-history"},
            )
            if resp.status_code not in (200, 201, 204):
                _console.print(
                    f"[yellow]Warning:[/yellow] Replay download returned {resp.status_code}: "
                    f"{resp.text[:200]}"
                )
                return False

            _console.print(f"  Replay download started (game {game_id})")
            return True

    def watch_replay(self, game_id: int) -> bool:
        """Launch a replay in the League client. Returns True if successful."""
        with self._client() as client:
            resp = client.post(
                f"/lol-replays/v1/rofls/{game_id}/watch",
                json={"contextData": {"componentType": "replay-button_match-history"}},
            )
            if resp.status_code not in (200, 201, 204):
                _console.print(
                    f"[red]Error:[/red] Failed to launch replay: {resp.status_code} "
                    f"{resp.text[:200]}"
                )
                return False

            _console.print(f"  Replay launched (game {game_id})")
            return True

    def get_game_id_from_match(self, match_id: str) -> int:
        """Extract the numeric game ID from a match ID like 'NA1_5572291445'."""
        parts = match_id.split("_")
        if len(parts) == 2:
            return int(parts[1])
        return int(match_id)
