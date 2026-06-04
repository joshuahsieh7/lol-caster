from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

from replaycaster.analysis.context import SegmentContext, build_segment_context
from replaycaster.analysis.events import extract_and_score_events
from replaycaster.analysis.segments import NarrativeSegment, segment_events
from replaycaster.narration.llm import CommentaryGenerator
from replaycaster.narration.script import Script
from replaycaster.renderer.compositor import composite_video, overlay_on_video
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
    max_duration_ms: int = 0,
    video_path: str | None = None,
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
        if max_duration_ms > 0:
            game_duration_ms = min(game_duration_ms, max_duration_ms)
        if verbose:
            console.print(
                f"  Game duration: {match.info.game_duration // 60}m {match.info.game_duration % 60}s"
            )
            console.print(f"  Participants: {len(match.info.participants)}")

        # Stage 2: Analyze events
        task = progress.add_task("Analyzing game events...", total=None)
        events = extract_and_score_events(match, timeline)
        segments = segment_events(events, game_duration_ms)
        contexts = [build_segment_context(seg, match, timeline) for seg in segments]
        progress.update(
            task,
            completed=True,
            description=f"[green]Found {len(events)} events, {len(segments)} segments",
        )

        if verbose:
            console.print("\n[bold]Key Events:[/bold]")
            for e in events:
                if e.score >= 50:
                    console.print(f"  [{e.game_time}] (score={e.score}) {e.label}")

        # Stage 3: Generate commentary
        task = progress.add_task("Generating AI commentary...", total=None)
        generator = CommentaryGenerator()
        script = await generator.generate_full_script(segments, contexts, match=match)
        # Filter out lines beyond duration cap
        if max_duration_ms > 0:
            script.lines = [l for l in script.lines if l.game_time_ms <= game_duration_ms]
        progress.update(
            task,
            completed=True,
            description=f"[green]Generated {len(script.lines)} commentary lines",
        )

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
                mix_audio(script, wav_files, audio_path, game_duration_ms=game_duration_ms)
            finally:
                import shutil

                shutil.rmtree(tts_dir, ignore_errors=True)
            progress.update(task, completed=True, description="[green]Audio rendered")

        if video_path:
            # Overlay mode: composite commentary onto existing gameplay video
            task = progress.add_task("Overlaying commentary on video...", total=None)
            overlay_on_video(
                video_path=Path(video_path),
                audio_path=audio_path,
                srt_path=srt_path,
                output_path=out,
            )
            progress.update(task, completed=True, description=f"[green]Video saved to {out}")
        else:
            # Minimap mode: render frames and composite
            task = progress.add_task("Rendering minimap frames...", total=None)
            with tempfile.TemporaryDirectory() as frames_dir:
                frames_path = Path(frames_dir)
                interpolator = PositionInterpolator(timeline)
                renderer = MinimapRenderer(
                    match, interpolator, frames_path, timeline=timeline, script=script
                )
                frame_count = renderer.render_all_frames(game_duration_ms)
                progress.update(
                    task, completed=True, description=f"[green]Rendered {frame_count} frames"
                )

                # Composite video
                task = progress.add_task("Compositing final video...", total=None)
                composite_video(frames_path, audio_path, out)
                progress.update(task, completed=True, description=f"[green]Video saved to {out}")

        # Clean up intermediate audio file
        if audio_path and audio_path.exists():
            audio_path.unlink()

    console.print(f"\n[bold green]Done![/bold green] Output: {out}")
    return out


def _cluster_window_events(events: list, gap_s: float = 5.0) -> list[list]:
    """Group consecutive events whose timestamps are within `gap_s` of each other.

    Returns a list of clusters (each is a list of ScoredEvent). A solo event is
    a one-element cluster. Used to drive the prompt's "ONE compressed PBP line
    per cluster" rule so rapid-fire kills get a single staccato call instead of
    sequential lines that would still be playing as the camera pans away.
    """
    if not events:
        return []
    sorted_evs = sorted(events, key=lambda e: e.event.timestamp)
    clusters: list[list] = [[sorted_evs[0]]]
    for ev in sorted_evs[1:]:
        if (ev.event.timestamp - clusters[-1][-1].event.timestamp) / 1000 <= gap_s:
            clusters[-1].append(ev)
        else:
            clusters.append([ev])
    return clusters


def _detect_gaps(
    script: Script, window_duration_ms: int, threshold_ms: int = 12_000
) -> list[tuple[int, int]]:
    """Return list of (start_ms, end_ms) for stretches with no commentary >= threshold."""
    gaps: list[tuple[int, int]] = []
    if not script.lines:
        return [(0, window_duration_ms)]
    sorted_lines = sorted(script.lines, key=lambda l: l.game_time_ms)
    # Gap at start
    if sorted_lines[0].game_time_ms >= threshold_ms:
        gaps.append((0, sorted_lines[0].game_time_ms))
    # Inter-line gaps
    for prev, curr in zip(sorted_lines, sorted_lines[1:]):
        prev_end = prev.game_time_ms + int(prev.estimated_duration_s * 1000)
        size = curr.game_time_ms - prev_end
        if size >= threshold_ms:
            gaps.append((prev_end, curr.game_time_ms))
    return gaps


def _event_anchor_terms(event_label: str) -> list[str]:
    """Pull short keyword strings from an event label that a PBP line would mention."""
    label = event_label.lower()
    terms: list[str] = []
    # Champion names appear with capitalized first letters in labels like
    # "Garen (Top, Red) solo kill on Diana (Jungle, Blue)"
    import re
    for m in re.finditer(r"\b([A-Z][a-z][a-zA-Z']+)\b", event_label):
        word = m.group(1)
        if word not in {"Top", "Jungle", "Mid", "Bot", "Support", "Red", "Blue", "FILL"}:
            terms.append(word)
    # Objective keywords
    for kw in ("Baron", "Drake", "Dragon", "Herald", "Elder", "inhibitor", "tower", "nexus"):
        if kw.lower() in label:
            terms.append(kw)
    return terms


def _snap_pbp_to_events(
    script: Script,
    window_events: list,
    window_start_ms: int,
    tolerance_s: float = 5.0,
    min_anchor_spacing_s: float = 3.5,
) -> None:
    """For each event, find the closest matching PBP line within tolerance and
    lock its game_time_ms to the event time, then re-sort the script.

    Events within `min_anchor_spacing_s` of an already-anchored event are
    SKIPPED to avoid producing two PBP anchors so close together that their
    audio collides. The skipped event's commentary is assumed to be covered
    by the prior cluster PBP line (which the prompt instructs the LLM to
    compose naming every champion/objective).
    """
    import re
    used: set[int] = set()
    last_anchor_t_ms: int = -10_000_000
    for ev in window_events:
        ev_t_ms = ev.event.timestamp - window_start_ms
        # Don't anchor a second PBP within min_anchor_spacing of the prior one
        if ev_t_ms - last_anchor_t_ms < int(min_anchor_spacing_s * 1000):
            continue
        terms = _event_anchor_terms(ev.label)
        if not terms:
            continue
        # Score candidates: PBP lines mentioning any anchor term, within tolerance
        candidates = []
        for i, line in enumerate(script.lines):
            if i in used or line.caster != "pbp":
                continue
            if abs(line.game_time_ms - ev_t_ms) > tolerance_s * 1000:
                continue
            text_l = line.text.lower()
            hits = sum(1 for t in terms if re.search(rf"\b{re.escape(t.lower())}\b", text_l))
            if hits == 0:
                continue
            distance = abs(line.game_time_ms - ev_t_ms)
            # Prefer high hit count, then closest in time
            candidates.append((-hits, distance, i))
        if not candidates:
            continue
        candidates.sort()
        i = candidates[0][2]
        script.lines[i].game_time_ms = max(0, ev_t_ms)
        script.lines[i].anchored = True
        used.add(i)
        last_anchor_t_ms = ev_t_ms
    # Stable re-sort; ties keep input order (events first, then surrounding color)
    script.lines.sort(key=lambda l: l.game_time_ms)


async def run_windowed_pipeline(
    match_id: str,
    region: str,
    video_path: str,
    start_game_time_ms: int,
    window_duration_ms: int,
    output_path: str = "output.mp4",
    tts_engine: str = "edge",
    verbose: bool = True,
) -> Path:
    """Generate commentary for a fixed window and overlay it on a captured video.

    Commentary lines are filtered to events inside [start, start+duration]
    and their timestamps shifted so the video's t=0 corresponds to
    start_game_time_ms. The window is treated as a single continuous segment
    so the LLM can produce dense, evenly-spaced commentary instead of clusters
    separated by minute-long silences.
    """
    import shutil
    from replaycaster.tts.edge_engine import EdgeTTSEngine
    from replaycaster.tts.mixer import mix_audio

    out = Path(output_path)
    end_game_time_ms = start_game_time_ms + window_duration_ms
    window_duration_s = window_duration_ms / 1000

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("Fetching match data...", total=None)
        client = RiotClient(region=region)
        try:
            match, timeline = await asyncio.gather(
                client.get_match(match_id),
                client.get_timeline(match_id),
            )
        finally:
            await client.close()
        progress.update(task, completed=True, description="[green]Match data fetched")

        # Filter scored events to window.
        # Drop sub-major events (turret plates, score < 25) — the replay
        # camera doesn't follow these, so calling them out makes the
        # commentary feel disconnected from what's on screen.
        task = progress.add_task("Filtering events to window...", total=None)
        all_events = extract_and_score_events(match, timeline)
        _MIN_RELEVANT_SCORE = 25
        window_events = [
            e for e in all_events
            if start_game_time_ms <= e.event.timestamp <= end_game_time_ms
            and e.score >= _MIN_RELEVANT_SCORE
        ]
        progress.update(
            task,
            completed=True,
            description=f"[green]{len(window_events)} events in window (score>={_MIN_RELEVANT_SCORE})",
        )

        if verbose:
            start_min, start_sec = divmod(start_game_time_ms // 1000, 60)
            console.print(
                f"  Window: {start_min}:{start_sec:02d} → "
                f"{(start_min * 60 + start_sec + window_duration_s) / 60:.1f}min "
                f"({len(window_events)} events)"
            )
            for e in window_events:
                rel_s = (e.event.timestamp - start_game_time_ms) / 1000
                console.print(f"    [+{rel_s:5.1f}s] (score={e.score}) {e.label}")

        # Build a single virtual segment covering the entire window
        # so the LLM treats it as one continuous broadcast stretch.
        peak = max((e.score for e in window_events), default=50)
        if start_game_time_ms < 14 * 60 * 1000:
            phase = "early"
        elif start_game_time_ms < 25 * 60 * 1000:
            phase = "mid"
        else:
            phase = "late"
        virtual_segment = NarrativeSegment(
            phase=phase,
            start_ms=start_game_time_ms,
            end_ms=end_game_time_ms,
            events=window_events,
            peak_score=peak,
        )
        ctx = build_segment_context(virtual_segment, match, timeline)

        # Cluster events within 3s of each other; the prompt will produce ONE
        # compressed staccato PBP line per cluster so commentary doesn't bleed
        # into the next event after the camera pans. 3s ~= the audio length of
        # a 7-word PBP line at edge-tts +12% rate, which is the cap for solo events.
        clusters = _cluster_window_events(window_events, gap_s=3.0)

        # Inject running tallies for dragons / barons / inhibs / nexus-towers
        # so the LLM doesn't have to mentally track state across the window.
        # Starts from the window-start counts already in ctx.
        b_drakes = list(ctx.blue_dragon_types)
        r_drakes = list(ctx.red_dragon_types)
        b_barons = ctx.baron_kills_blue
        r_barons = ctx.baron_kills_red
        b_inhibs_lost = 0   # in-window only; window-start inhib count not in ctx
        r_inhibs_lost = 0
        b_nexus_towers_lost = 0
        r_nexus_towers_lost = 0

        def _update_tallies(label: str) -> None:
            nonlocal b_barons, r_barons, b_inhibs_lost, r_inhibs_lost
            nonlocal b_nexus_towers_lost, r_nexus_towers_lost
            low = label.lower()
            # Dragon updates handled by checking against DRAGON_NAMES values
            for dname in ("Infernal Drake", "Mountain Drake", "Hextech Drake",
                          "Ocean Drake", "Cloud Drake", "Chemtech Drake",
                          "Elder Dragon"):
                if dname in label:
                    if label.startswith("Blue"):
                        b_drakes.append(dname)
                    elif label.startswith("Red"):
                        r_drakes.append(dname)
                    break
            if "Baron Nashor" in label:
                if label.startswith("Blue"):
                    b_barons += 1
                elif label.startswith("Red"):
                    r_barons += 1
            if "inhibitor" in low:
                # "Blue destroys Red's ... inhibitor" → Red loses an inhib
                if "red's" in low:
                    r_inhibs_lost += 1
                elif "blue's" in low:
                    b_inhibs_lost += 1
            if "nexus turret" in low:
                if "red's" in low:
                    r_nexus_towers_lost += 1
                elif "blue's" in low:
                    b_nexus_towers_lost += 1

        def _tally_str() -> str:
            parts = [
                f"Dragons: Blue {len(b_drakes)} | Red {len(r_drakes)}",
                f"Barons: Blue {b_barons} | Red {r_barons}",
            ]
            if b_inhibs_lost or r_inhibs_lost:
                parts.append(
                    f"Inhibs lost this window: Blue {b_inhibs_lost} | Red {r_inhibs_lost}"
                )
            if b_nexus_towers_lost or r_nexus_towers_lost:
                parts.append(
                    f"Nexus turrets lost this window (2 each total): "
                    f"Blue {b_nexus_towers_lost} | Red {r_nexus_towers_lost}"
                )
            return "  ".join(parts)

        events_with_times: list[tuple[float, str]] = []
        for cluster in clusters:
            first_rel_s = (cluster[0].event.timestamp - start_game_time_ms) / 1000
            # Update tallies based on this cluster's events
            for ev in cluster:
                _update_tallies(ev.label)
            tally = _tally_str()
            if len(cluster) == 1:
                events_with_times.append(
                    (first_rel_s, f"{cluster[0].label}\n    [state after: {tally}]")
                )
            else:
                span_s = (cluster[-1].event.timestamp - cluster[0].event.timestamp) / 1000
                # Audio budget: cluster span + 2s, capped at 6s; words = budget * 2.5
                max_words = max(8, min(15, int((span_s + 2.0) * 2.5)))
                bullets = "\n    * " + "\n    * ".join(e.label for e in cluster)
                events_with_times.append((
                    first_rel_s,
                    f"CLUSTER ({len(cluster)} events in {span_s:.1f}s — "
                    f"ONE compressed PBP line, max {max_words} words, "
                    f"naming every champion/objective listed):{bullets}"
                    f"\n    [state after cluster: {tally}]",
                ))
        if verbose:
            n_solo = sum(1 for c in clusters if len(c) == 1)
            n_cluster = len(clusters) - n_solo
            console.print(
                f"  Grouped {len(window_events)} events into {n_solo} solo + "
                f"{n_cluster} multi-event cluster(s)"
            )

        task = progress.add_task("Generating windowed commentary...", total=None)
        generator = CommentaryGenerator()
        lines = await generator.generate_window_commentary(
            events_with_times=events_with_times,
            context_summary=ctx.summary,
            phase=phase,
            window_duration_s=window_duration_s,
            window_offset_ms=0,  # already in video time
            intensity=peak,
        )
        # Clamp to window and reserve the last 5s so audio that runs past
        # the window doesn't get hard-cut at the boundary.
        end_cutoff_ms = max(0, window_duration_ms - 5000)
        lines = [l for l in lines if 0 <= l.game_time_ms <= end_cutoff_ms]
        lines.sort(key=lambda l: l.game_time_ms)
        script = Script(lines=lines)
        progress.update(
            task,
            completed=True,
            description=f"[green]Generated {len(lines)} commentary lines",
        )

        # Lock PBP event calls to actual event timestamps so the overlap
        # resolver can't drift them out of sync with what's on screen.
        _snap_pbp_to_events(
            script,
            window_events=window_events,
            window_start_ms=start_game_time_ms,
        )
        if verbose:
            console.print("  PBP event calls snapped to event times")

        # Find quiet stretches >= 12s and ask the LLM for color fill lines.
        gaps_ms = _detect_gaps(
            script, window_duration_ms=window_duration_ms, threshold_ms=12_000
        )
        if gaps_ms:
            task = progress.add_task(
                f"Filling {len(gaps_ms)} silent gap(s)...", total=None
            )
            existing_summary = " | ".join(
                line.text for line in script.lines[:: max(1, len(script.lines) // 12)]
            )[:1500]
            gap_lines = await generator.fill_gaps(
                gaps=[(s / 1000, e / 1000) for s, e in gaps_ms],
                context_summary=ctx.summary,
                phase=phase,
                existing_summary=existing_summary,
                intensity=peak,
            )
            # Clamp to window and merge
            gap_lines = [
                l for l in gap_lines if 0 <= l.game_time_ms <= window_duration_ms - 5000
            ]
            script.lines.extend(gap_lines)
            script.lines.sort(key=lambda l: l.game_time_ms)
            progress.update(
                task,
                completed=True,
                description=f"[green]Added {len(gap_lines)} fill line(s)",
            )

        if verbose:
            console.print("\n[bold]Commentary preview:[/bold]")
            for line in script.lines[:8]:
                prefix = "PBP" if line.caster == "pbp" else "CLR"
                console.print(
                    f"  [{line.game_time_ms / 1000:5.1f}s] [{prefix}] {line.text}"
                )

        # TTS first so script.lines pick up real audio durations,
        # then mix (which resolves overlaps), THEN write SRT so subtitle
        # timing matches the audio mix exactly.
        task = progress.add_task(f"Rendering TTS audio ({tts_engine})...", total=None)
        tts_dir = Path(tempfile.mkdtemp())
        audio_path = out.with_suffix(".wav")
        try:
            if tts_engine == "bark":
                from replaycaster.tts.engine import TTSEngine
                engine = TTSEngine(tts_dir)
                audio_files = engine.render_script(script)
            else:
                engine = EdgeTTSEngine(tts_dir)
                audio_files = await engine.render_script(script)
            mix_audio(
                script, audio_files, audio_path, game_duration_ms=window_duration_ms
            )
        finally:
            shutil.rmtree(tts_dir, ignore_errors=True)
        progress.update(task, completed=True, description="[green]Audio rendered")

        # Drop any line whose audio runs past the window and write SRT now
        # that game_time_ms and estimated_duration_s reflect real timing.
        script.lines = [
            l for l in script.lines
            if l.game_time_ms + int(l.estimated_duration_s * 1000) <= window_duration_ms
        ]
        srt_path = out.with_suffix(".srt")
        srt_path.write_text(script.to_srt())
        if verbose:
            console.print(f"  Subtitles saved to {srt_path}")

        # Overlay on captured video
        task = progress.add_task("Overlaying onto captured video...", total=None)
        overlay_on_video(
            video_path=Path(video_path),
            audio_path=audio_path,
            srt_path=srt_path,
            output_path=out,
        )
        progress.update(task, completed=True, description=f"[green]Saved {out}")

        if audio_path.exists():
            audio_path.unlink()

    console.print(f"\n[bold green]Done![/bold green] Output: {out}")
    return out
