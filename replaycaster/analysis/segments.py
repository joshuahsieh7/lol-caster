from __future__ import annotations

from dataclasses import dataclass, field

from replaycaster.analysis.events import ScoredEvent


@dataclass
class NarrativeSegment:
    phase: str  # "early", "mid", "late"
    start_ms: int
    end_ms: int
    events: list[ScoredEvent] = field(default_factory=list)
    peak_score: int = 0

    @property
    def duration_s(self) -> float:
        return (self.end_ms - self.start_ms) / 1000

    @property
    def start_time(self) -> str:
        s = self.start_ms // 1000
        return f"{s // 60}:{s % 60:02d}"

    @property
    def end_time(self) -> str:
        s = self.end_ms // 1000
        return f"{s // 60}:{s % 60:02d}"


def segment_events(
    events: list[ScoredEvent], game_duration_ms: int
) -> list[NarrativeSegment]:
    """Group scored events into narrative segments based on game phase and event clustering."""
    EARLY_END = 14 * 60 * 1000   # 14 min
    MID_END = 25 * 60 * 1000     # 25 min
    CLUSTER_GAP = 30_000          # 30s gap between clusters
    MIN_SCORE = 25                # minimum score to be narrated

    narration_events = [e for e in events if e.score >= MIN_SCORE]
    if not narration_events:
        return []

    # Cluster events that are close in time
    clusters: list[list[ScoredEvent]] = []
    current_cluster: list[ScoredEvent] = [narration_events[0]]

    for event in narration_events[1:]:
        if event.event.timestamp - current_cluster[-1].event.timestamp <= CLUSTER_GAP:
            current_cluster.append(event)
        else:
            clusters.append(current_cluster)
            current_cluster = [event]
    clusters.append(current_cluster)

    segments: list[NarrativeSegment] = []
    for cluster in clusters:
        start = cluster[0].event.timestamp
        end = cluster[-1].event.timestamp

        if start < EARLY_END:
            phase = "early"
        elif start < MID_END:
            phase = "mid"
        else:
            phase = "late"

        # Pad segment window: 5s before first event, 10s after last
        seg_start = max(0, start - 5000)
        seg_end = min(game_duration_ms, end + 10000)

        peak = max(e.score for e in cluster)
        segments.append(
            NarrativeSegment(
                phase=phase,
                start_ms=seg_start,
                end_ms=seg_end,
                events=cluster,
                peak_score=peak,
            )
        )

    return segments
