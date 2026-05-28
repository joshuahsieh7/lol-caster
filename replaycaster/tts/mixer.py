from __future__ import annotations

from pathlib import Path

from pydub import AudioSegment

from replaycaster.narration.script import Script


def mix_audio(script: Script, wav_files: list[Path], output_path: Path) -> Path:
    """Combine individual WAV files into a single audio track aligned to game timestamps."""
    if not wav_files:
        # Generate silence
        silence = AudioSegment.silent(duration=1000)
        silence.export(str(output_path), format="wav")
        return output_path

    # Determine total duration from last script line
    last_line = script.lines[-1]
    total_ms = last_line.game_time_ms + int(last_line.estimated_duration_s * 1000) + 1000

    # Start with silence
    mixed = AudioSegment.silent(duration=total_ms)

    for line, audio_file in zip(script.lines, wav_files):
        if not audio_file.exists():
            continue
        fmt = "mp3" if audio_file.suffix == ".mp3" else "wav"
        clip = AudioSegment.from_file(str(audio_file), format=fmt)
        position = line.game_time_ms
        if position < len(mixed):
            mixed = mixed.overlay(clip, position=position)

    # Normalize volume
    mixed = mixed.normalize()
    mixed.export(str(output_path), format="wav")
    return output_path
