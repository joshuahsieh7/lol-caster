from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass
class ScriptLine:
    caster: Literal["pbp", "color"]
    text: str
    game_time_ms: int
    estimated_duration_s: float = 0.0
    intensity: int = 50  # 0-100, derived from segment peak_score
    anchored: bool = False  # locked to event time; resolver may not push it forward

    def __post_init__(self):
        if self.estimated_duration_s == 0.0:
            word_count = len(self.text.split())
            self.estimated_duration_s = word_count / 2.5  # ~150 words/min


@dataclass
class Script:
    lines: list[ScriptLine] = field(default_factory=list)

    def add_line(self, caster: str, text: str, game_time_ms: int):
        self.lines.append(ScriptLine(caster=caster, text=text, game_time_ms=game_time_ms))
        self.lines.sort(key=lambda line: line.game_time_ms)

    @property
    def total_duration_s(self) -> float:
        if not self.lines:
            return 0.0
        return sum(line.estimated_duration_s for line in self.lines)

    def to_srt(self) -> str:
        """Export as SRT subtitle format."""
        srt_lines = []
        for i, line in enumerate(self.lines, 1):
            start = _ms_to_srt_time(line.game_time_ms)
            end_ms = line.game_time_ms + int(line.estimated_duration_s * 1000)
            end = _ms_to_srt_time(end_ms)
            prefix = "[PBP]" if line.caster == "pbp" else "[COLOR]"
            srt_lines.append(f"{i}")
            srt_lines.append(f"{start} --> {end}")
            srt_lines.append(f"{prefix} {line.text}")
            srt_lines.append("")
        return "\n".join(srt_lines)


def _ms_to_srt_time(ms: int) -> str:
    hours = ms // 3600000
    minutes = (ms % 3600000) // 60000
    seconds = (ms % 60000) // 1000
    millis = ms % 1000
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"
