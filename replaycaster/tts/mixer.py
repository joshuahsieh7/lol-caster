from __future__ import annotations

from pathlib import Path

from pydub import AudioSegment
from rich.console import Console

from replaycaster.narration.script import Script, ScriptLine

_console = Console()

# Minimum gap between consecutive lines to prevent overlap
_MIN_GAP_MS = 150


def mix_audio(
    script: Script, wav_files: list[Path], output_path: Path, game_duration_ms: int = 0
) -> Path:
    """Combine individual audio files into a single track aligned to game timestamps.

    Anchored ScriptLines (PBP calls snapped to events) are never moved.
    Surrounding non-anchored lines are reflowed and, if needed, their audio
    clips are trimmed to keep the anchor on time.
    """
    if not wav_files:
        silence = AudioSegment.silent(duration=1000)
        silence.export(str(output_path), format="wav")
        return output_path

    # Pair lines with their audio files BEFORE resolve, since resolve may
    # drop lines that can't be made to fit.
    line_to_clip: dict[int, AudioSegment] = {}
    for line, audio_file in zip(script.lines, wav_files):
        if not audio_file.exists():
            continue
        fmt = "mp3" if audio_file.suffix == ".mp3" else "wav"
        try:
            line_to_clip[id(line)] = AudioSegment.from_file(str(audio_file), format=fmt)
        except Exception:
            continue

    # Resolve overlaps (anchors are immovable; conflicting non-anchors get
    # pushed earlier, then later, then audio-trimmed, then dropped)
    _resolve_overlaps(script, line_to_clip)

    if not script.lines:
        AudioSegment.silent(duration=max(1000, game_duration_ms)).export(
            str(output_path), format="wav"
        )
        return output_path

    last_line = script.lines[-1]
    clip = line_to_clip.get(id(last_line))
    last_audio_len = len(clip) if clip else int(last_line.estimated_duration_s * 1000)
    last_line_end = last_line.game_time_ms + last_audio_len + 500
    total_ms = max(last_line_end, game_duration_ms)

    mixed = AudioSegment.silent(duration=total_ms)
    for line in script.lines:
        clip = line_to_clip.get(id(line))
        if clip is None:
            continue
        position = line.game_time_ms
        if position < len(mixed):
            mixed = mixed.overlay(clip, position=position)

    mixed = mixed.normalize()
    mixed.export(str(output_path), format="wav")
    return output_path


def _audio_ms(line: ScriptLine, clips: dict[int, AudioSegment]) -> int:
    clip = clips.get(id(line))
    if clip is not None:
        return len(clip)
    return int(line.estimated_duration_s * 1000)


def _resolve_overlaps(
    script: Script, clips: dict[int, AudioSegment]
) -> None:
    """Resolve overlaps while keeping anchored lines locked to their times.

    Strategy per conflicting pair (prev, curr) where prev's audio runs into curr:
      - Both unanchored: push curr forward (classic behavior).
      - curr is anchored: try shifting prev backward, then trim prev's audio,
        then drop prev entirely if still impossible.
      - prev is anchored and curr unanchored: push curr forward.

    Every trim or drop is logged so callers can see if any audio cutoffs
    happened in this run.
    """
    if len(script.lines) < 2:
        return

    trims: list[tuple[str, int]] = []  # (text preview, kept_ms)
    drops: list[str] = []

    script.lines.sort(key=lambda line: line.game_time_ms)
    keep: list[ScriptLine] = [script.lines[0]]
    i = 1
    while i < len(script.lines):
        curr = script.lines[i]
        prev = keep[-1]
        prev_audio = _audio_ms(prev, clips)
        prev_end = prev.game_time_ms + prev_audio
        earliest_curr = prev_end + _MIN_GAP_MS

        if curr.game_time_ms >= earliest_curr:
            keep.append(curr)
            i += 1
            continue

        # Conflict.
        if curr.anchored:
            # Try shifting prev earlier so prev_end + gap <= curr.game_time_ms
            need_prev_start = curr.game_time_ms - _MIN_GAP_MS - prev_audio
            prev_floor = 0 if len(keep) < 2 else (
                keep[-2].game_time_ms + _audio_ms(keep[-2], clips) + _MIN_GAP_MS
            )
            if prev.anchored:
                prev_floor = max(prev_floor, prev.game_time_ms)  # can't move prev
            if need_prev_start >= prev_floor:
                prev.game_time_ms = need_prev_start
                keep.append(curr)
                i += 1
                continue
            # Try shifting prev to AFTER curr (the anchor) — reorder them.
            # This rescues short color lines that would otherwise be dropped.
            if not prev.anchored:
                curr_audio = _audio_ms(curr, clips)
                new_prev_start = curr.game_time_ms + curr_audio + _MIN_GAP_MS
                next_floor = (
                    script.lines[i + 1].game_time_ms
                    if i + 1 < len(script.lines) else None
                )
                fits_after = (
                    next_floor is None
                    or new_prev_start + prev_audio + _MIN_GAP_MS <= next_floor
                )
                if fits_after:
                    keep.pop()  # remove prev from current tail
                    keep.append(curr)
                    prev.game_time_ms = new_prev_start
                    keep.append(prev)  # reinsert prev after curr
                    i += 1
                    continue
            # Try trimming prev audio to fit
            available = curr.game_time_ms - _MIN_GAP_MS - prev.game_time_ms
            # If prev is anchored, NEVER drop it — the PBP event call has to
            # be on screen. Trim it down to whatever fits.
            if prev.anchored:
                trim_to = max(500, available)  # at least 0.5s
                clip = clips.get(id(prev))
                if clip is not None and len(clip) > trim_to:
                    fade = min(200, max(50, trim_to // 4))
                    clips[id(prev)] = clip[: trim_to].fade_out(fade)
                    prev.estimated_duration_s = trim_to / 1000
                    trims.append((prev.text[:60], trim_to))
                keep.append(curr)
                i += 1
                continue
            # Non-anchored prev: always drop, never trim. Trimming color
            # mid-sentence creates an audible cutoff AND a subtitle/audio
            # mismatch (SRT shows full text, audio fades early). A clean
            # silent drop is better than either.
            drops.append(prev.text[:60])
            keep.pop()
            if not keep:
                keep.append(curr)
                i += 1
            # don't increment i if we dropped prev — re-check curr
            continue

        # curr not anchored: push it forward
        curr.game_time_ms = earliest_curr
        keep.append(curr)
        i += 1

    script.lines = keep

    if trims or drops:
        _console.print(
            f"  [yellow]Audio resolver:[/yellow] {len(trims)} trimmed, "
            f"{len(drops)} dropped to keep anchored events on time"
        )
        for text, kept_ms in trims:
            _console.print(f"    [yellow]trim[/yellow] ({kept_ms/1000:.1f}s kept): {text!r}")
        for text in drops:
            _console.print(f"    [red]drop[/red]: {text!r}")
    else:
        _console.print("  [green]Audio resolver:[/green] no trims or drops needed")
