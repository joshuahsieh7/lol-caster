from __future__ import annotations

from dataclasses import dataclass, field

from replaycaster.analysis.segments import NarrativeSegment
from replaycaster.riot.constants import DRAGON_NAMES, POSITION_NAMES
from replaycaster.riot.models import MatchDto, TimelineDto


@dataclass
class PlayerSnapshot:
    champion_name: str
    role: str
    team: str  # "Blue" or "Red"
    level: int = 1
    cs: int = 0
    kills: int = 0
    deaths: int = 0
    assists: int = 0
    gold: int = 0


@dataclass
class SegmentContext:
    blue_gold: int = 0
    red_gold: int = 0
    gold_diff: int = 0  # positive = blue ahead
    blue_kills: int = 0
    red_kills: int = 0
    blue_towers: int = 0
    red_towers: int = 0
    blue_dragons: int = 0
    red_dragons: int = 0
    game_time_min: float = 0.0
    players: list[PlayerSnapshot] = field(default_factory=list)
    gold_trend: str = ""  # "extending lead", "closing gap", "even"
    blue_dragon_types: list[str] = field(default_factory=list)
    red_dragon_types: list[str] = field(default_factory=list)
    baron_kills_blue: int = 0
    baron_kills_red: int = 0

    @property
    def summary(self) -> str:
        leader = "Blue" if self.gold_diff >= 0 else "Red"
        diff = abs(self.gold_diff)
        trend_note = f" ({self.gold_trend})" if self.gold_trend else ""

        lines = [
            f"Game time: {self.game_time_min:.1f} min",
            f"Gold: Blue {self.blue_gold:,} vs Red {self.red_gold:,} "
            f"({leader} +{diff:,}{trend_note})",
            f"Kills: Blue {self.blue_kills} vs Red {self.red_kills}",
            f"Towers: Blue {self.blue_towers} vs Red {self.red_towers}",
        ]

        # Dragon details — be explicit about soul status to prevent LLM
        # confusion. "Soul point" = 3 dragons (eligible to TAKE soul next).
        # "Has soul" = 4+ dragons taken. These are NOT the same thing.
        blue_drags = ", ".join(self.blue_dragon_types) if self.blue_dragon_types else "0"
        red_drags = ", ".join(self.red_dragon_types) if self.red_dragon_types else "0"
        lines.append(
            f"Dragons: Blue has {self.blue_dragons} [{blue_drags}], "
            f"Red has {self.red_dragons} [{red_drags}]"
        )
        # Explicit soul status line(s)
        if self.blue_dragons >= 4:
            lines.append("DRAGON SOUL STATUS: Blue HAS dragon soul (4+ dragons).")
        elif self.red_dragons >= 4:
            lines.append("DRAGON SOUL STATUS: Red HAS dragon soul (4+ dragons).")
        elif self.blue_dragons >= 3:
            lines.append(
                "DRAGON SOUL STATUS: Blue is at SOUL POINT (3 dragons) — "
                "they will take soul if they secure the next dragon. "
                "NEITHER team has soul yet."
            )
        elif self.red_dragons >= 3:
            lines.append(
                "DRAGON SOUL STATUS: Red is at SOUL POINT (3 dragons) — "
                "they will take soul if they secure the next dragon. "
                "NEITHER team has soul yet."
            )
        else:
            lines.append("DRAGON SOUL STATUS: Neither team is close to soul.")

        if self.baron_kills_blue > 0 or self.baron_kills_red > 0:
            lines.append(f"Barons: Blue {self.baron_kills_blue} vs Red {self.baron_kills_red}")

        # Player stats table — values are a snapshot at window START.
        # Stats drift during the window; flag this so the LLM doesn't quote
        # exact gold/CS numbers as "right now" 4 minutes later.
        if self.players:
            lines.append("")
            lines.append(
                "Player stats below are SNAPSHOTS AT WINDOW START — KDA, gold "
                "and CS will increase during the window. Quote specific numbers "
                "only in commentary placed near the start of the window."
            )
            lines.append("Blue team:")
            for p in self.players:
                if p.team == "Blue":
                    lines.append(
                        f"  {p.champion_name} ({p.role}) — "
                        f"Lv{p.level}, {p.kills}/{p.deaths}/{p.assists}, "
                        f"{p.cs} CS, {p.gold:,}g"
                    )
            lines.append("Red team:")
            for p in self.players:
                if p.team == "Red":
                    lines.append(
                        f"  {p.champion_name} ({p.role}) — "
                        f"Lv{p.level}, {p.kills}/{p.deaths}/{p.assists}, "
                        f"{p.cs} CS, {p.gold:,}g"
                    )

        return "\n".join(lines)


def build_segment_context(
    segment: NarrativeSegment,
    match: MatchDto,
    timeline: TimelineDto,
) -> SegmentContext:
    """Build game state context at the time of a narrative segment."""
    cutoff = segment.start_ms

    # Find the closest frame before segment start
    best_frame = None
    prev_frame = None  # frame ~2 min earlier for gold trend
    for frame in timeline.info.frames:
        if frame.timestamp <= cutoff:
            best_frame = frame
        if frame.timestamp <= cutoff - 120_000:
            prev_frame = frame

    blue_gold = 0
    red_gold = 0
    players: list[PlayerSnapshot] = []

    if best_frame:
        for pid_str, pf in best_frame.participant_frames.items():
            participant = match.get_participant(pf.participant_id)
            if not participant:
                continue
            is_blue = participant.team_id == 100
            team = "Blue" if is_blue else "Red"

            if is_blue:
                blue_gold += pf.total_gold
            else:
                red_gold += pf.total_gold

            role = POSITION_NAMES.get(
                participant.team_position, participant.team_position or "FILL"
            )

            # Count kills/deaths/assists up to cutoff for this player
            p_kills, p_deaths, p_assists = _count_kda(pf.participant_id, match, timeline, cutoff)

            players.append(
                PlayerSnapshot(
                    champion_name=participant.champion_name,
                    role=role,
                    team=team,
                    level=pf.level,
                    cs=pf.minions_killed + pf.jungle_minions_killed,
                    kills=p_kills,
                    deaths=p_deaths,
                    assists=p_assists,
                    gold=pf.total_gold,
                )
            )

    # Gold trend: compare to 2 min earlier
    gold_diff = blue_gold - red_gold
    gold_trend = ""
    if prev_frame:
        prev_blue = sum(
            pf.total_gold
            for pf in prev_frame.participant_frames.values()
            if match.get_participant(pf.participant_id)
            and match.get_participant(pf.participant_id).team_id == 100
        )
        prev_red = sum(
            pf.total_gold
            for pf in prev_frame.participant_frames.values()
            if match.get_participant(pf.participant_id)
            and match.get_participant(pf.participant_id).team_id != 100
        )
        prev_diff = prev_blue - prev_red
        shift = gold_diff - prev_diff
        if abs(shift) < 500:
            gold_trend = "stable"
        elif (gold_diff >= 0 and shift > 0) or (gold_diff < 0 and shift < 0):
            gold_trend = "extending lead"
        else:
            gold_trend = "closing the gap"

    # Count kills, towers, dragons, barons up to this point
    blue_kills = red_kills = 0
    blue_towers = red_towers = 0
    blue_dragons = red_dragons = 0
    blue_dragon_types: list[str] = []
    red_dragon_types: list[str] = []
    baron_blue = baron_red = 0

    for frame in timeline.info.frames:
        for event in frame.events:
            if event.timestamp > cutoff:
                break
            if event.type == "CHAMPION_KILL":
                killer = match.get_participant(event.killer_id)
                if killer and killer.team_id == 100:
                    blue_kills += 1
                elif killer:
                    red_kills += 1
            elif event.type == "BUILDING_KILL" and event.building_type == "TOWER_BUILDING":
                if event.team_id == 200:  # team_id is the team that LOST the tower
                    blue_towers += 1
                else:
                    red_towers += 1
            elif event.type == "ELITE_MONSTER_KILL":
                killer = match.get_participant(event.killer_id)
                is_blue = killer and killer.team_id == 100
                if event.monster_type == "DRAGON":
                    sub = event.monster_sub_type or ""
                    drake_name = DRAGON_NAMES.get(sub, "Dragon")
                    if is_blue:
                        blue_dragons += 1
                        blue_dragon_types.append(drake_name)
                    elif killer:
                        red_dragons += 1
                        red_dragon_types.append(drake_name)
                elif event.monster_type == "BARON_NASHOR":
                    if is_blue:
                        baron_blue += 1
                    elif killer:
                        baron_red += 1

    # Sort players by role for consistent ordering
    role_order = {"Top": 0, "Jungle": 1, "Mid": 2, "Bot": 3, "Support": 4}
    players.sort(key=lambda p: (p.team, role_order.get(p.role, 5)))

    return SegmentContext(
        blue_gold=blue_gold,
        red_gold=red_gold,
        gold_diff=gold_diff,
        blue_kills=blue_kills,
        red_kills=red_kills,
        blue_towers=blue_towers,
        red_towers=red_towers,
        blue_dragons=blue_dragons,
        red_dragons=red_dragons,
        game_time_min=cutoff / 60000,
        players=players,
        gold_trend=gold_trend,
        blue_dragon_types=blue_dragon_types,
        red_dragon_types=red_dragon_types,
        baron_kills_blue=baron_blue,
        baron_kills_red=baron_red,
    )


def _count_kda(
    participant_id: int,
    match: MatchDto,
    timeline: TimelineDto,
    cutoff: int,
) -> tuple[int, int, int]:
    """Count kills, deaths, assists for a participant up to cutoff timestamp."""
    kills = deaths = assists = 0
    for frame in timeline.info.frames:
        for event in frame.events:
            if event.timestamp > cutoff:
                return kills, deaths, assists
            if event.type != "CHAMPION_KILL":
                continue
            if event.killer_id == participant_id:
                kills += 1
            if event.victim_id == participant_id:
                deaths += 1
            if participant_id in event.assisting_participant_ids:
                assists += 1
    return kills, deaths, assists
