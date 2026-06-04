from __future__ import annotations

import asyncio
from pathlib import Path

import typer
from rich.console import Console

app = typer.Typer(
    name="replaycaster",
    help="AI-generated dual-caster commentary for League of Legends replays.",
)
console = Console()


@app.command()
def cast(
    match_id: str = typer.Argument(help="Riot match ID (e.g., NA1_4953479763)"),
    region: str = typer.Option("americas", "--region", "-r", help="Riot API routing region"),
    output: str = typer.Option("output.mp4", "--output", "-o", help="Output video path"),
    skip_tts: bool = typer.Option(False, "--skip-tts", help="Skip TTS, output subtitles only"),
    tts_engine: str = typer.Option("edge", "--tts-engine", help="TTS engine: 'edge' (default, CPU) or 'bark' (GPU)"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show detailed progress"),
    duration: int = typer.Option(0, "--duration", "-d", help="Max game minutes to render (0 = full game)"),
    video: str = typer.Option("", "--video", help="Gameplay video to overlay commentary on (skips minimap rendering)"),
    capture: bool = typer.Option(False, "--capture", help="Auto-capture replay from League client (requires client running)"),
):
    """Generate AI commentary for a League of Legends match."""
    from dotenv import load_dotenv
    load_dotenv()

    from replaycaster.config import settings
    if not settings.riot_api_key:
        console.print("[red]Error:[/red] RIOT_API_KEY not set. Copy .env.example to .env and fill in your key.")
        raise typer.Exit(1)
    if not settings.openrouter_api_key:
        console.print("[red]Error:[/red] OPENROUTER_API_KEY not set. Add it to your .env file.")
        raise typer.Exit(1)

    max_duration_ms = duration * 60 * 1000 if duration > 0 else 0

    # Handle --capture: record replay from League client
    video_file = video if video else None
    if capture and not video_file:
        import tempfile
        from replaycaster.replay.capture import run_capture
        from replaycaster.replay.lcu import LCUClient

        console.print("[bold]Capturing replay from League client...[/bold]")
        lcu = LCUClient()
        game_id = lcu.get_game_id_from_match(match_id)
        capture_path = Path(tempfile.mktemp(suffix=".mp4"))
        asyncio.run(run_capture(
            game_id=game_id,
            output_path=capture_path,
            duration_s=duration * 60 if duration > 0 else 0,
        ))
        video_file = str(capture_path)
        console.print(f"[green]Replay captured:[/green] {capture_path}")

    from replaycaster.pipeline import run_pipeline
    asyncio.run(run_pipeline(
        match_id=match_id,
        region=region,
        output_path=output,
        skip_tts=skip_tts,
        tts_engine=tts_engine,
        verbose=verbose,
        max_duration_ms=max_duration_ms,
        video_path=video_file,
    ))


@app.command()
def events(
    match_id: str = typer.Argument(help="Riot match ID"),
    region: str = typer.Option("americas", "--region", "-r", help="Riot API routing region"),
    min_score: int = typer.Option(25, "--min-score", help="Minimum event score to display"),
):
    """Fetch and display scored events for a match (no video generation)."""
    from dotenv import load_dotenv
    load_dotenv()

    async def _run():
        from replaycaster.riot.client import RiotClient
        from replaycaster.analysis.events import extract_and_score_events
        from replaycaster.analysis.segments import segment_events

        client = RiotClient(region=region)
        try:
            match, timeline = await asyncio.gather(
                client.get_match(match_id),
                client.get_timeline(match_id),
            )
        finally:
            await client.close()

        events = extract_and_score_events(match, timeline)
        segments = segment_events(events, match.info.game_duration * 1000)

        console.print(f"\n[bold]Match: {match_id}[/bold]")
        console.print(f"Duration: {match.info.game_duration // 60}m {match.info.game_duration % 60}s")
        console.print(f"Total events: {len(events)}, Segments: {len(segments)}\n")

        console.print("[bold]Champions:[/bold]")
        for p in match.info.participants:
            team = "🔵" if p.team_id == 100 else "🔴"
            console.print(f"  {team} {p.champion_name} ({p.team_position}) - {p.kills}/{p.deaths}/{p.assists}")

        console.print(f"\n[bold]Events (score >= {min_score}):[/bold]")
        for e in events:
            if e.score >= min_score:
                color = "red" if e.score >= 75 else "yellow" if e.score >= 50 else "white"
                console.print(f"  [{color}][{e.game_time}] (score={e.score}) {e.label}[/{color}]")

        console.print("\n[bold]Narrative Segments:[/bold]")
        for i, seg in enumerate(segments):
            console.print(f"  {i+1}. [{seg.phase}] {seg.start_time} - {seg.end_time} ({len(seg.events)} events, peak={seg.peak_score})")

    asyncio.run(_run())


if __name__ == "__main__":
    app()
