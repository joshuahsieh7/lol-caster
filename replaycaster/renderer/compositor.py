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
        raise RuntimeError(
            "FFmpeg not found. Install it with: brew install ffmpeg"
        )

    cmd = [
        "ffmpeg", "-y",
        "-framerate", str(settings.fps),
        "-i", str(frames_dir / "frame_%06d.png"),
    ]

    if audio_path and audio_path.exists():
        cmd.extend(["-i", str(audio_path)])
        cmd.extend([
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "23",
            "-c:a", "aac",
            "-b:a", "128k",
            "-pix_fmt", "yuv420p",
            "-shortest",
        ])
    else:
        cmd.extend([
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "23",
            "-pix_fmt", "yuv420p",
        ])

    cmd.append(str(output_path))

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg failed:\n{result.stderr}")

    return output_path
