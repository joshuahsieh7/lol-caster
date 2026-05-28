from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

from replaycaster.analysis.context import build_segment_context
from replaycaster.analysis.events import extract_and_score_events
from replaycaster.analysis.segments import segment_events
from replaycaster.narration.llm import CommentaryGenerator
from replaycaster.renderer.compositor import composite_video
from replaycaster.renderer.interpolation import PositionInterpolator
from replaycaster.renderer.minimap import MinimapRenderer
from replaycaster.riot.client import RiotClient

console = Console()


async def run_pipeline(
    match_id: str,
    region: str = "americas",
    output_path: str = "output.mp4",
    skip_tts: bool = False,
    tts_engine: str = "edge",
    verbose: bool = False,
) -> Path:
    """Run the full ReplayCaster pipeline."""
    out = Path(output_path)

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        # Stage 1: Fetch data
        task = progress.add_task("Fetching match data from Riot API...", total=None)
        client = RiotClient(region=region)
        try:
            match, timeline = await asyncio.gather(
                client.get_match(match_id),
                client.get_timeline(match_id),
            )
        finally:
            await client.close()
        progress.update(task, completed=True, description="[green]Match data fetched")

        game_duration_ms = match.info.game_duration * 1000
        if verbose:
            console.print(f"  Game duration: {match.info.game_duration // 60}m {match.info.game_duration % 60}s")
            console.print(f"  Participants: {len(match.info.participants)}")

        # Stage 2: Analyze events
        task = progress.add_task("Analyzing game events...", total=None)
        events = extract_and_score_events(match, timeline)
        segments = segment_events(events, game_duration_ms)
        contexts = [build_segment_context(seg, match, timeline) for seg in segments]
        progress.update(task, completed=True, description=f"[green]Found {len(events)} events, {len(segments)} segments")

        if verbose:
            console.print("\n[bold]Key Events:[/bold]")
            for e in events:
                if e.score >= 50:
                    console.print(f"  [{e.game_time}] (score={e.score}) {e.label}")

        # Stage 3: Generate commentary
        task = progress.add_task("Generating AI commentary...", total=None)
        generator = CommentaryGenerator()
        script = await generator.generate_full_script(segments, contexts)
        progress.update(task, completed=True, description=f"[green]Generated {len(script.lines)} commentary lines")

        if verbose:
            console.print("\n[bold]Commentary Preview:[/bold]")
            for line in script.lines[:5]:
                prefix = "PBP" if line.caster == "pbp" else "CLR"
                console.print(f"  [{prefix}] {line.text}")

        # Stage 4: TTS (optional)
        audio_path = None
        srt_path = out.with_suffix(".srt")
        srt_path.write_text(script.to_srt())
        if verbose:
            console.print(f"  Subtitles saved to {srt_path}")

        if not skip_tts:
            task = progress.add_task(f"Rendering TTS audio ({tts_engine})...", total=None)
            from replaycaster.tts.mixer import mix_audio

            tts_dir = tempfile.mkdtemp()
            try:
                if tts_engine == "bark":
                    from replaycaster.tts.engine import TTSEngine
                    engine = TTSEngine(Path(tts_dir))
                    audio_files = engine.render_script(script)
                else:
                    from replaycaster.tts.edge_engine import EdgeTTSEngine
                    engine = EdgeTTSEngine(Path(tts_dir))
                    audio_files = await engine.render_script(script)
                wav_files = audio_files
                audio_path = out.with_suffix(".wav")
                mix_audio(script, wav_files, audio_path)
            finally:
                import shutil
                shutil.rmtree(tts_dir, ignore_errors=True)
            progress.update(task, completed=True, description="[green]Audio rendered")

        # Stage 5: Render frames
        task = progress.add_task("Rendering minimap frames...", total=None)
        with tempfile.TemporaryDirectory() as frames_dir:
            frames_path = Path(frames_dir)
            interpolator = PositionInterpolator(timeline)
            renderer = MinimapRenderer(match, interpolator, frames_path,
                                       timeline=timeline, script=script)
            frame_count = renderer.render_all_frames(game_duration_ms)
            progress.update(task, completed=True, description=f"[green]Rendered {frame_count} frames")

            # Stage 6: Composite video
            task = progress.add_task("Compositing final video...", total=None)
            composite_video(frames_path, audio_path, out)
            progress.update(task, completed=True, description=f"[green]Video saved to {out}")

        # Clean up intermediate audio file
        if audio_path and audio_path.exists():
            audio_path.unlink()

    console.print(f"\n[bold green]Done![/bold green] Output: {out}")
    return out
