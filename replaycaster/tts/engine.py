from __future__ import annotations

from pathlib import Path

from replaycaster.narration.script import Script, ScriptLine


class TTSEngine:
    """Bark TTS wrapper. Requires `bark` and `torch` (install via pip install -e '.[tts]')."""

    def __init__(self, output_dir: Path):
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._model_loaded = False

    def _load_model(self):
        if self._model_loaded:
            return
        try:
            from bark import SAMPLE_RATE, generate_audio, preload_models
            self._generate_audio = generate_audio
            self._sample_rate = SAMPLE_RATE
            preload_models()
            self._model_loaded = True
        except ImportError:
            raise RuntimeError(
                "Bark not installed. Run: pip install -e '.[tts]'\n"
                "Or use --skip-tts to generate video without audio."
            )

    # Voice presets for the two casters
    PBP_VOICE = "v2/en_speaker_6"
    COLOR_VOICE = "v2/en_speaker_3"

    def render_line(self, line: ScriptLine, index: int) -> Path:
        """Render a single script line to a WAV file."""
        self._load_model()
        import numpy as np
        from scipy.io.wavfile import write as wav_write

        voice = self.PBP_VOICE if line.caster == "pbp" else self.COLOR_VOICE
        audio_array = self._generate_audio(line.text, history_prompt=voice)

        out_path = self.output_dir / f"line_{index:04d}.wav"
        wav_write(str(out_path), self._sample_rate, audio_array)
        return out_path

    def render_script(self, script: Script) -> list[Path]:
        """Render all script lines to WAV files."""
        paths = []
        for i, line in enumerate(script.lines):
            path = self.render_line(line, i)
            paths.append(path)
        return paths
