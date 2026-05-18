"""Tests for event extraction and scoring."""
from replaycaster.analysis.events import ScoredEvent, extract_and_score_events, _detect_multi_kills
from replaycaster.riot.models import (
    MatchDto, MatchInfo, Participant, TimelineDto, TimelineInfo,
    TimelineFrame, TimelineEvent, Position,
)


def _make_match() -> MatchDto:
    participants = [
        Participant(
            participantId=1, championName="Jinx", teamId=100,
            teamPosition="BOTTOM", kills=5, deaths=2, assists=3, win=True,
        ),
        Participant(
            participantId=2, championName="Thresh", teamId=100,
            teamPosition="UTILITY", kills=1, deaths=3, assists=10, win=True,
        ),
        Participant(
            participantId=6, championName="Zed", teamId=200,
            teamPosition="MIDDLE", kills=4, deaths=4, assists=2, win=False,
        ),
    ]
    return MatchDto(
        metadata={"matchId": "NA1_TEST"},
        info=MatchInfo(gameDuration=1800, participants=participants, teams=[]),
    )


def _make_timeline_with_kills() -> TimelineDto:
    events = [
        TimelineEvent(type="CHAMPION_KILL", timestamp=120000, killerId=1, victimId=6,
                      assistingParticipantIds=[2], position=Position(x=5000, y=5000)),
        TimelineEvent(type="CHAMPION_KILL", timestamp=300000, killerId=6, victimId=1,
                      assistingParticipantIds=[], position=Position(x=7000, y=7000)),
        TimelineEvent(type="ELITE_MONSTER_KILL", timestamp=600000, killerId=1,
                      monsterType="DRAGON", monsterSubType="FIRE_DRAGON",
                      position=Position(x=9800, y=4400)),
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

    assert len(events) == 3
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


def test_multi_kill_detection():
    events = [
        TimelineEvent(type="CHAMPION_KILL", timestamp=100000, killerId=1, victimId=6),
        TimelineEvent(type="CHAMPION_KILL", timestamp=105000, killerId=1, victimId=7),
        TimelineEvent(type="CHAMPION_KILL", timestamp=108000, killerId=1, victimId=8),
    ]
    result = _detect_multi_kills(events)
    # Player 1 should have a triple kill at timestamp 108000
    assert 1 in result
    assert result[1][108000] == 3
