"""Tests for event extraction and scoring."""

from replaycaster.analysis.events import extract_and_score_events
from replaycaster.riot.models import (
    MatchDto,
    MatchInfo,
    Participant,
    TimelineDto,
    TimelineInfo,
    TimelineFrame,
    TimelineEvent,
    Position,
)


def _make_match() -> MatchDto:
    participants = [
        Participant(
            participantId=1,
            championName="Jinx",
            teamId=100,
            teamPosition="BOTTOM",
            kills=5,
            deaths=2,
            assists=3,
            win=True,
        ),
        Participant(
            participantId=2,
            championName="Thresh",
            teamId=100,
            teamPosition="UTILITY",
            kills=1,
            deaths=3,
            assists=10,
            win=True,
        ),
        Participant(
            participantId=6,
            championName="Zed",
            teamId=200,
            teamPosition="MIDDLE",
            kills=4,
            deaths=4,
            assists=2,
            win=False,
        ),
    ]
    return MatchDto(
        metadata={"matchId": "NA1_TEST"},
        info=MatchInfo(gameDuration=1800, participants=participants, teams=[]),
    )


def _make_timeline_with_kills() -> TimelineDto:
    events = [
        TimelineEvent(
            type="CHAMPION_KILL",
            timestamp=120000,
            killerId=1,
            victimId=6,
            assistingParticipantIds=[2],
            position=Position(x=5000, y=5000),
        ),
        TimelineEvent(
            type="CHAMPION_KILL",
            timestamp=300000,
            killerId=6,
            victimId=1,
            assistingParticipantIds=[],
            position=Position(x=7000, y=7000),
        ),
        TimelineEvent(
            type="ELITE_MONSTER_KILL",
            timestamp=600000,
            killerId=1,
            monsterType="DRAGON",
            monsterSubType="FIRE_DRAGON",
            position=Position(x=9800, y=4400),
        ),
    ]
    frames = [
        TimelineFrame(timestamp=0, participantFrames={}, events=[]),
        TimelineFrame(timestamp=60000, participantFrames={}, events=[events[0]]),
        TimelineFrame(timestamp=300000, participantFrames={}, events=[events[1]]),
        TimelineFrame(timestamp=600000, participantFrames={}, events=[events[2]]),
    ]
    return TimelineDto(
        metadata={},
        info=TimelineInfo(frameInterval=60000, frames=frames),
    )


def test_extract_events_basic():
    match = _make_match()
    timeline = _make_timeline_with_kills()
    events = extract_and_score_events(match, timeline)

    # 3 base events + possible ace events
    assert len(events) >= 3
    # First kill should be first blood
    assert events[0].is_first_blood
    assert events[0].score == 75


def test_solo_kill_scored_higher():
    match = _make_match()
    timeline = _make_timeline_with_kills()
    events = extract_and_score_events(match, timeline)

    # Second kill (Zed kills Jinx, no assists) = solo kill
    solo = events[1]
    assert "solo kill" in solo.label
    assert solo.score == 50


def test_dragon_scored():
    match = _make_match()
    timeline = _make_timeline_with_kills()
    events = extract_and_score_events(match, timeline)

    dragon = events[2]
    assert "Infernal Drake" in dragon.label
    assert dragon.score == 60


def test_multi_kill_via_api_field():
    """Test that multi_kill_length from Riot API is used for scoring."""
    match = _make_match()
    events = [
        TimelineEvent(
            type="CHAMPION_KILL",
            timestamp=100000,
            killerId=1,
            victimId=6,
            multiKillLength=3,  # Riot API says triple kill
        ),
    ]
    frames = [
        TimelineFrame(timestamp=0, participantFrames={}, events=[]),
        TimelineFrame(timestamp=60000, participantFrames={}, events=events),
    ]
    timeline = TimelineDto(
        metadata={},
        info=TimelineInfo(frameInterval=60000, frames=frames),
    )
    scored = extract_and_score_events(match, timeline)
    kill_events = [e for e in scored if "TRIPLE KILL" in e.label]
    assert len(kill_events) == 1
    assert kill_events[0].score == 80
    assert kill_events[0].multi_kill == 3


def test_event_labels_include_roles():
    """Test that kill labels include champion roles."""
    match = _make_match()
    timeline = _make_timeline_with_kills()
    events = extract_and_score_events(match, timeline)

    # First kill: Jinx (Bot, Blue) kills Zed (Mid, Red)
    first = events[0]
    assert "(Bot, Blue)" in first.label
    assert "(Mid, Red)" in first.label


def test_elder_dragon_scored_higher():
    """Test that Elder Dragon scores higher than regular dragon."""
    match = _make_match()
    events = [
        TimelineEvent(
            type="ELITE_MONSTER_KILL",
            timestamp=1800000,
            killerId=1,
            monsterType="DRAGON",
            monsterSubType="ELDER_DRAGON",
            position=Position(x=9800, y=4400),
        ),
    ]
    frames = [
        TimelineFrame(timestamp=0, participantFrames={}, events=[]),
        TimelineFrame(timestamp=1800000, participantFrames={}, events=events),
    ]
    timeline = TimelineDto(
        metadata={},
        info=TimelineInfo(frameInterval=60000, frames=frames),
    )
    scored = extract_and_score_events(match, timeline)
    elder = [e for e in scored if "Elder Dragon" in e.label]
    assert len(elder) == 1
    assert elder[0].score == 95
