"""Capture a window of the currently-loaded League replay and overlay AI commentary.

Workflow:
1. Open the replay in the League client (the script verifies via the live API).
2. Scrub to your desired start time, set playback speed to 1x.
3. Run this script. It captures `--duration-s` seconds of wall-clock, then
   runs the windowed pipeline (filter + shift commentary to video time)
   and overlays it onto the captured MP4.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.prompt import Prompt

from replaycaster.pipeline import run_windowed_pipeline
from replaycaster.replay.capture import capture_replay, get_game_time

console = Console()
app = typer.Typer(add_completion=False)


@app.command()
def main(
    match_id: str = typer.Argument(..., help="Riot match ID, e.g. NA1_5572058525"),
    region: str = typer.Option("americas", "--region", "-r"),
    output: str = typer.Option("demo.mp4", "--output", "-o"),
    duration_s: int = typer.Option(300, "--duration-s", help="Wall-clock seconds to capture"),
    capture_path: str = typer.Option("/tmp/replay_window.mp4", "--capture-path"),
    auto: bool = typer.Option(False, "--auto", help="Skip the scrub prompt; capture immediately"),
    wait_until_s: float = typer.Option(
        -1.0,
        "--wait-until",
        help="Poll until replay game-time >= this many seconds, then start capture. "
             "Use to coordinate scrubbing without a blocking stdin prompt.",
    ),
    wait_timeout_s: int = typer.Option(300, "--wait-timeout", help="Max seconds to wait"),
):
    from dotenv import load_dotenv
    load_dotenv()

    async def run() -> None:
        t = await get_game_time()
        if t < 0:
            console.print("[red]Replay not loaded.[/red] Open the replay in League first.")
            sys.exit(1)
        m, s = divmod(int(t), 60)
        console.print(f"  Replay currently at [bold]{m}:{s:02d}[/bold]")

        if wait_until_s > 0:
            target_m, target_s = divmod(int(wait_until_s), 60)
            console.print(
                f"  Waiting for replay to reach [bold]{target_m}:{target_s:02d}[/bold] "
                f"(scrub there now)..."
            )
            waited = 0
            while True:
                cur = await get_game_time()
                if cur >= wait_until_s:
                    break
                if waited >= wait_timeout_s:
                    console.print(
                        f"[red]Timeout:[/red] replay never reached "
                        f"{target_m}:{target_s:02d} after {waited}s. Aborting."
                    )
                    sys.exit(1)
                await asyncio.sleep(2)
                waited += 2
        elif not auto:
            console.print(
                "\n[bold yellow]Scrub to the start time you want and set speed to 1x.[/bold yellow]"
            )
            Prompt.ask("[bold]Press Enter when ready to record[/bold]")

        start_t = await get_game_time()
        sm, ss = divmod(int(start_t), 60)
        console.print(f"  Capture starting at game-time [bold]{sm}:{ss:02d}[/bold]")

        await capture_replay(Path(capture_path), duration_s=duration_s)

        end_t = await get_game_time()
        actual_game_s = max(0.0, end_t - start_t) if end_t > 0 else float(duration_s)
        speed_ratio = actual_game_s / duration_s if duration_s else 1.0
        console.print(
            f"  Captured {duration_s}s wall-clock; replay advanced "
            f"{actual_game_s:.1f}s of game-time (speed ≈ {speed_ratio:.2f}x)"
        )
        if speed_ratio < 0.85 or speed_ratio > 1.15:
            console.print(
                "[yellow]Warning:[/yellow] replay was not at 1x — commentary timing "
                "will drift. Recommend re-recording at 1x speed."
            )

        await run_windowed_pipeline(
            match_id=match_id,
            region=region,
            video_path=capture_path,
            start_game_time_ms=int(start_t * 1000),
            window_duration_ms=int(actual_game_s * 1000) or duration_s * 1000,
            output_path=output,
        )

    asyncio.run(run())


if __name__ == "__main__":
    app()
