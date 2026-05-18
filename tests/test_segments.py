"""Tests for narrative segmentation."""
from replaycaster.analysis.events import ScoredEvent
from replaycaster.analysis.segments import segment_events
from replaycaster.riot.models import TimelineEvent, Position


def _make_event(timestamp: int, score: int, label: str = "test") -> ScoredEvent:
    return ScoredEvent(
        event=TimelineEvent(type="CHAMPION_KILL", timestamp=timestamp, position=Position(x=0, y=0)),
        score=score,
        label=label,
    )


def test_segments_cluster_close_events():
    events = [
        _make_event(60000, 50, "kill 1"),
        _make_event(65000, 30, "kill 2"),
        _make_event(70000, 30, "kill 3"),
        # Gap > 30s
        _make_event(200000, 60, "dragon"),
    ]
    segments = segment_events(events, 1800000)

    assert len(segments) == 2
    assert len(segments[0].events) == 3
    assert len(segments[1].events) == 1


def test_segments_filter_low_score():
    events = [
        _make_event(60000, 10, "plate"),  # below threshold
        _make_event(120000, 50, "kill"),
    ]
    segments = segment_events(events, 1800000)

    assert len(segments) == 1
    assert segments[0].events[0].label == "kill"


def test_segments_assign_phase():
    events = [
        _make_event(300000, 50, "early kill"),       # 5 min = early
        _make_event(900000, 60, "mid dragon"),       # 15 min = mid
        _make_event(1600000, 85, "late baron"),      # 26.6 min = late
    ]
    segments = segment_events(events, 1800000)

    assert segments[0].phase == "early"
    assert segments[1].phase == "mid"
    assert segments[2].phase == "late"
