from __future__ import annotations

from pathlib import Path

from rich.console import Console

from replaycaster.narration.script import Script, ScriptLine

_console = Console()


class EdgeTTSEngine:
    """Edge TTS engine using Microsoft's free TTS service. CPU-only, no GPU needed."""

    # Two distinct voices for the casting duo
    PBP_VOICE = "en-US-GuyNeural"            # Energetic voice for play-by-play
    COLOR_VOICE = "en-US-ChristopherNeural"   # Calmer voice for color commentary

    def __init__(self, output_dir: Path):
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        try:
            import edge_tts  # noqa: F401
        except ImportError:
            raise RuntimeError(
                "edge-tts not installed. Run: pip install edge-tts"
            )

    async def _render_line_async(self, line: ScriptLine, index: int) -> Path | None:
        """Render a single script line to an MP3 file."""
        import edge_tts

        voice = self.PBP_VOICE if line.caster == "pbp" else self.COLOR_VOICE
        out_path = self.output_dir / f"line_{index:04d}.mp3"

        try:
            communicate = edge_tts.Communicate(line.text, voice)
            await communicate.save(str(out_path))
            return out_path
        except Exception as e:
            _console.print(
                f"[yellow]Warning:[/yellow] TTS failed for line {index} "
                f"(\"{line.text[:40]}...\") — {e}"
            )
            return None

    async def render_script(self, script: Script) -> list[Path]:
        """Render all script lines to audio files."""
        paths = []
        for i, line in enumerate(script.lines):
            path = await self._render_line_async(line, i)
            if path is not None:
                paths.append(path)
            else:
                # Append a placeholder so indexing stays aligned with script.lines
                paths.append(Path("/dev/null"))
        return paths
