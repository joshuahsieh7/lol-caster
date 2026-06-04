from __future__ import annotations

from dataclasses import dataclass

from replaycaster.riot.constants import MONSTER_NAMES, POSITION_NAMES, DRAGON_NAMES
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


def extract_and_score_events(match: MatchDto, timeline: TimelineDto) -> list[ScoredEvent]:
    raw_events: list[TimelineEvent] = []
    for frame in timeline.info.frames:
        for event in frame.events:
            raw_events.append(event)

    raw_events.sort(key=lambda e: e.timestamp)

    first_kill_seen = False

    scored: list[ScoredEvent] = []
    for event in raw_events:
        result = _score_event(event, match, first_kill_seen)
        if result is None:
            continue

        if event.type == "CHAMPION_KILL" and not first_kill_seen:
            result.is_first_blood = True
            result.score = max(result.score, 75)
            first_kill_seen = True

        scored.append(result)

    # Detect aces
    ace_events = _detect_aces(raw_events, match)
    scored.extend(ace_events)

    scored.sort(key=lambda e: e.event.timestamp)
    return scored


def _get_role_tag(participant, match: MatchDto) -> str:
    """Build a role tag like '(ADC, Blue)' for a participant."""
    if not participant:
        return ""
    role = POSITION_NAMES.get(participant.team_position, participant.team_position or "")
    team = "Blue" if participant.team_id == 100 else "Red"
    if role:
        return f"({role}, {team})"
    return f"({team})"


def _score_event(
    event: TimelineEvent,
    match: MatchDto,
    first_kill_seen: bool,
) -> ScoredEvent | None:
    if event.type == "CHAMPION_KILL":
        killer = match.get_participant(event.killer_id)
        victim = match.get_participant(event.victim_id)
        killer_name = killer.champion_name if killer else "Unknown"
        victim_name = victim.champion_name if victim else "Unknown"
        killer_tag = _get_role_tag(killer, match)
        victim_tag = _get_role_tag(victim, match)

        # Use Riot API's multi_kill_length field
        mk = event.multi_kill_length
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

        label = f"{killer_name} {killer_tag} {mk_label} on {victim_name} {victim_tag}"
        if assist_names:
            label += f" (assisted by {', '.join(assist_names)})"

        return ScoredEvent(event=event, score=score, label=label, multi_kill=mk)

    elif event.type == "ELITE_MONSTER_KILL":
        monster = event.monster_type or ""
        sub = event.monster_sub_type or ""

        if monster == "BARON_NASHOR":
            score, name = 85, "Baron Nashor"
        elif sub == "ELDER_DRAGON":
            score, name = 95, "Elder Dragon"
        elif monster == "DRAGON":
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
        # team_id is the team that LOST the building
        losing_team = "Red" if event.team_id == 200 else "Blue"
        winning_team = "Blue" if event.team_id == 200 else "Red"

        if building == "TOWER_BUILDING":
            score = 45
            lane = event.lane_type or "UNKNOWN"
            tower = event.tower_type or ""
            tower_name = {
                "OUTER_TURRET": "tier-1 outer tower",
                "INNER_TURRET": "tier-2 inner tower",
                "BASE_TURRET": "tier-3 inhibitor tower",
                # NEXUS_TURRET is the pair of twin towers protecting the nexus;
                # spell it out so the LLM doesn't conflate it with the nexus.
                "NEXUS_TURRET": "tier-4 nexus turret (one of two; the nexus itself is still standing)",
            }.get(tower, "tower")
            lane_name = lane.replace("_", " ").title()
            # Embed the attacker/victim and a suggested PBP phrasing right in
            # the label so the LLM can't flip direction.
            label = (
                f"{winning_team} attacks {losing_team}'s base — "
                f"{lane_name} {tower_name} falls. "
                f"PBP must say: '{winning_team} [verb] {losing_team}'s {lane_name} tower!' "
                f"(NEVER swap teams — {winning_team} is the attacker, {losing_team} is the victim)"
            )
        elif building == "INHIBITOR_BUILDING":
            score = 55
            lane = event.lane_type or ""
            lane_name = lane.replace("_", " ").title() if lane else ""
            label = (
                f"{winning_team} attacks {losing_team}'s base — "
                f"{lane_name} inhibitor falls. "
                f"PBP must say: '{winning_team} breaks {losing_team}'s {lane_name} inhibitor!' "
                f"(NEVER swap teams — {winning_team} is the attacker, {losing_team} is the victim)"
            )
        else:
            return None
        return ScoredEvent(event=event, score=score, label=label)

    elif event.type == "TURRET_PLATE_DESTROYED":
        return ScoredEvent(event=event, score=10, label="Turret plate taken")

    elif event.type == "GAME_END":
        winning_team = "Blue" if event.team_id == 100 else "Red"
        return ScoredEvent(event=event, score=100, label=f"{winning_team} team wins!")

    return None


def _detect_aces(events: list[TimelineEvent], match: MatchDto) -> list[ScoredEvent]:
    """Detect when all 5 members of a team die within a 10s window."""
    kill_events = [e for e in events if e.type == "CHAMPION_KILL"]
    aces: list[ScoredEvent] = []

    for team_id in (100, 200):
        team_members = {p.participant_id for p in match.get_team_participants(team_id)}
        if len(team_members) < 5:
            continue  # Need full team for ace detection
        # Track deaths of this team
        team_deaths = [e for e in kill_events if e.victim_id in team_members]

        for i, death in enumerate(team_deaths):
            # Check if all 5 team members died within 10s window starting from this death
            window_end = death.timestamp + 10_000
            window_deaths = {d.victim_id for d in team_deaths[i:] if d.timestamp <= window_end}
            if window_deaths == team_members:
                aced_team = "Blue" if team_id == 100 else "Red"
                acing_team = "Red" if team_id == 100 else "Blue"
                # Use the last death in the ace as the event
                last_death = max(
                    (
                        d
                        for d in team_deaths
                        if d.timestamp <= window_end and d.victim_id in team_members
                    ),
                    key=lambda d: d.timestamp,
                )
                label = f"ACE! {acing_team} team wipes out all of {aced_team} team!"
                aces.append(ScoredEvent(event=last_death, score=88, label=label))
                break  # Only count first ace per window for this team

    return aces
