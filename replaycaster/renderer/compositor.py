from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from replaycaster.config import settings


def composite_video(
    frames_dir: Path,
    audio_path: Path | None,
    output_path: Path,
) -> Path:
    """Use FFmpeg to combine rendered frames and audio into a final MP4."""
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("FFmpeg not found. Install it with: brew install ffmpeg")

    cmd = [
        settings.ffmpeg_bin,
        "-y",
        "-framerate",
        str(settings.fps),
        "-i",
        str(frames_dir / "frame_%06d.png"),
    ]

    if audio_path and audio_path.exists():
        cmd.extend(["-i", str(audio_path)])
        cmd.extend(
            [
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "18",
                "-tune",
                "animation",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-pix_fmt",
                "yuv420p",
                "-shortest",
            ]
        )
    else:
        cmd.extend(
            [
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "18",
                "-tune",
                "animation",
                "-pix_fmt",
                "yuv420p",
            ]
        )

    cmd.append(str(output_path))

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg failed:\n{result.stderr}")

    return output_path


def _has_audio_stream(video_path: Path) -> bool:
    """Probe whether a video file has at least one audio stream."""
    ffprobe = settings.ffmpeg_bin.replace("ffmpeg", "ffprobe")
    if not Path(ffprobe).exists():
        ffprobe = "ffprobe"
    try:
        result = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "a",
             "-show_entries", "stream=index", "-of", "csv=p=0", str(video_path)],
            capture_output=True, text=True, timeout=10,
        )
        return bool(result.stdout.strip())
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


_SUBTITLE_STYLE = (
    "FontName=Helvetica,FontSize=20,PrimaryColour=&H00FFFFFF,"
    "OutlineColour=&H00000000,BackColour=&H80000000,BorderStyle=1,"
    "Outline=2,Shadow=1,MarginV=40,Alignment=2"
)


def _subtitles_filter(srt_path: Path) -> str:
    """Build the subtitles filter string with backslash-escaped commas in the style."""
    # libass needs : in paths escaped; commas inside force_style must be backslash-escaped
    escaped_path = str(srt_path).replace("\\", "\\\\").replace(":", "\\:")
    escaped_style = _SUBTITLE_STYLE.replace(",", "\\,")
    return f"subtitles='{escaped_path}':force_style='{escaped_style}'"


def overlay_on_video(
    video_path: Path,
    audio_path: Path | None,
    srt_path: Path | None,
    output_path: Path,
) -> Path:
    """Overlay commentary audio and subtitles onto an existing gameplay video.

    Handles the case where the input video has no audio track (e.g., from
    Core Graphics window capture) by skipping the game-audio mix.
    """
    ffmpeg = settings.ffmpeg_bin
    if not Path(ffmpeg).exists() and shutil.which(ffmpeg) is None:
        raise RuntimeError(f"FFmpeg not found at {ffmpeg}. Install: brew install ffmpeg")

    has_game_audio = _has_audio_stream(video_path)
    has_commentary = audio_path is not None and audio_path.exists()
    burn_subs = srt_path is not None and srt_path.exists()

    cmd = [ffmpeg, "-y", "-i", str(video_path)]
    if has_commentary:
        cmd.extend(["-i", str(audio_path)])

    # Build filter_complex covering both audio and video.
    fc_parts: list[str] = []
    if burn_subs:
        fc_parts.append(f"[0:v]{_subtitles_filter(srt_path)}[vout]")
    if has_commentary and has_game_audio:
        fc_parts.append(
            "[0:a]volume=0.15[game];[1:a]volume=1.0[cast];"
            "[game][cast]amix=inputs=2:duration=longest:dropout_transition=0[aout]"
        )
    elif has_commentary:
        fc_parts.append("[1:a]volume=1.0[aout]")

    if fc_parts:
        cmd.extend(["-filter_complex", ";".join(fc_parts)])

    if burn_subs:
        cmd.extend(["-map", "[vout]"])
    else:
        cmd.extend(["-map", "0:v"])

    if has_commentary:
        cmd.extend(["-map", "[aout]"])
    elif has_game_audio:
        cmd.extend(["-map", "0:a"])

    cmd.extend([
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
    ])
    if has_commentary or has_game_audio:
        cmd.extend(["-c:a", "aac", "-b:a", "192k"])
    cmd.extend(["-shortest", str(output_path)])

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg failed:\n{result.stderr[-1500:]}")

    return output_path
