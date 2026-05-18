from __future__ import annotations

from dataclasses import dataclass, field

from replaycaster.riot.constants import MONSTER_NAMES
from replaycaster.riot.models import MatchDto, TimelineDto, TimelineEvent


@dataclass
class ScoredEvent:
    event: TimelineEvent
    score: int
    label: str
    multi_kill: int = 0  # 2=double, 3=triple, 4=quadra, 5=penta
    is_first_blood: bool = False

    @property
    def timestamp_s(self) -> float:
        return self.event.timestamp / 1000

    @property
    def game_time(self) -> str:
        total_s = int(self.timestamp_s)
        minutes = total_s // 60
        seconds = total_s % 60
        return f"{minutes}:{seconds:02d}"


def extract_and_score_events(
    match: MatchDto, timeline: TimelineDto
) -> list[ScoredEvent]:
    raw_events: list[TimelineEvent] = []
    for frame in timeline.info.frames:
        for event in frame.events:
            raw_events.append(event)

    raw_events.sort(key=lambda e: e.timestamp)

    first_kill_seen = False
    kill_events = [e for e in raw_events if e.type == "CHAMPION_KILL"]
    multi_kills = _detect_multi_kills(kill_events)

    scored: list[ScoredEvent] = []
    for event in raw_events:
        result = _score_event(event, match, first_kill_seen, multi_kills)
        if result is None:
            continue

        if event.type == "CHAMPION_KILL" and not first_kill_seen:
            result.is_first_blood = True
            result.score = max(result.score, 75)
            first_kill_seen = True

        scored.append(result)

    scored.sort(key=lambda e: e.event.timestamp)
    return scored


def _score_event(
    event: TimelineEvent,
    match: MatchDto,
    first_kill_seen: bool,
    multi_kills: dict[int, dict[int, int]],
) -> ScoredEvent | None:
    if event.type == "CHAMPION_KILL":
        killer = match.get_participant(event.killer_id)
        victim = match.get_participant(event.victim_id)
        killer_name = killer.champion_name if killer else "Unknown"
        victim_name = victim.champion_name if victim else "Unknown"

        mk = multi_kills.get(event.killer_id, {}).get(event.timestamp, 0)
        if mk >= 5:
            score, mk_label = 100, "PENTAKILL"
        elif mk == 4:
            score, mk_label = 90, "QUADRAKILL"
        elif mk == 3:
            score, mk_label = 80, "TRIPLE KILL"
        elif mk == 2:
            score, mk_label = 65, "DOUBLE KILL"
        elif not event.assisting_participant_ids:
            score, mk_label = 50, "solo kill"
        else:
            score, mk_label = 30, "kill"

        assist_names = []
        for aid in event.assisting_participant_ids:
            p = match.get_participant(aid)
            if p:
                assist_names.append(p.champion_name)

        label = f"{killer_name} {mk_label} on {victim_name}"
        if assist_names:
            label += f" (assisted by {', '.join(assist_names)})"

        return ScoredEvent(event=event, score=score, label=label, multi_kill=mk)

    elif event.type == "ELITE_MONSTER_KILL":
        monster = event.monster_type or ""
        sub = event.monster_sub_type or ""

        if monster == "BARON_NASHOR":
            score, name = 85, "Baron Nashor"
        elif sub == "ELDER_DRAGON":
            score, name = 85, "Elder Dragon"
        elif monster == "DRAGON":
            from replaycaster.riot.constants import DRAGON_NAMES
            name = DRAGON_NAMES.get(sub, "Dragon")
            score = 60
        elif monster == "RIFTHERALD":
            score, name = 55, "Rift Herald"
        elif monster == "HORDE":
            score, name = 30, "Void Grubs"
        else:
            score, name = 40, MONSTER_NAMES.get(monster, monster)

        killer = match.get_participant(event.killer_id)
        team = "Blue" if killer and killer.team_id == 100 else "Red"
        label = f"{team} team secures {name}"
        return ScoredEvent(event=event, score=score, label=label)

    elif event.type == "BUILDING_KILL":
        building = event.building_type or ""
        if building == "TOWER_BUILDING":
            score = 45
            lane = event.lane_type or "UNKNOWN"
            label = f"Tower destroyed ({lane.replace('_', ' ').title()})"
        elif building == "INHIBITOR_BUILDING":
            score = 55
            label = "Inhibitor destroyed"
        else:
            return None
        return ScoredEvent(event=event, score=score, label=label)

    elif event.type == "TURRET_PLATE_DESTROYED":
        return ScoredEvent(event=event, score=10, label="Turret plate taken")

    elif event.type == "GAME_END":
        winning_team = "Blue" if event.team_id == 100 else "Red"
        return ScoredEvent(
            event=event, score=100, label=f"{winning_team} team wins!"
        )

    return None


def _detect_multi_kills(
    kill_events: list[TimelineEvent],
) -> dict[int, dict[int, int]]:
    """Returns {killer_id: {timestamp: multi_kill_count}} for the final kill in each streak."""
    result: dict[int, dict[int, int]] = {}
    kills_by_player: dict[int, list[TimelineEvent]] = {}

    for e in kill_events:
        kills_by_player.setdefault(e.killer_id, []).append(e)

    for killer_id, kills in kills_by_player.items():
        kills.sort(key=lambda e: e.timestamp)
        streak_start = 0
        for i in range(1, len(kills)):
            if kills[i].timestamp - kills[i - 1].timestamp > 10000:
                streak_len = i - streak_start
                if streak_len >= 2:
                    result.setdefault(killer_id, {})[
                        kills[i - 1].timestamp
                    ] = streak_len
                streak_start = i

        streak_len = len(kills) - streak_start
        if streak_len >= 2:
            result.setdefault(killer_id, {})[
                kills[-1].timestamp
            ] = streak_len

    return result
