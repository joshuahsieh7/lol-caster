from __future__ import annotations

from dataclasses import dataclass

from replaycaster.analysis.segments import NarrativeSegment
from replaycaster.riot.models import MatchDto, TimelineDto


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

    @property
    def summary(self) -> str:
        leader = "Blue" if self.gold_diff >= 0 else "Red"
        diff = abs(self.gold_diff)
        lines = [
            f"Game time: {self.game_time_min:.1f} min",
            f"Gold: Blue {self.blue_gold:,} vs Red {self.red_gold:,} ({leader} +{diff:,})",
            f"Kills: Blue {self.blue_kills} vs Red {self.red_kills}",
            f"Towers: Blue {self.blue_towers} vs Red {self.red_towers}",
            f"Dragons: Blue {self.blue_dragons} vs Red {self.red_dragons}",
        ]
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
    for frame in timeline.info.frames:
        if frame.timestamp <= cutoff:
            best_frame = frame

    blue_gold = 0
    red_gold = 0
    if best_frame:
        for pid_str, pf in best_frame.participant_frames.items():
            participant = match.get_participant(pf.participant_id)
            if participant and participant.team_id == 100:
                blue_gold += pf.total_gold
            else:
                red_gold += pf.total_gold

    # Count kills, towers, dragons up to this point
    blue_kills = red_kills = 0
    blue_towers = red_towers = 0
    blue_dragons = red_dragons = 0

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
            elif event.type == "ELITE_MONSTER_KILL" and event.monster_type == "DRAGON":
                killer = match.get_participant(event.killer_id)
                if killer and killer.team_id == 100:
                    blue_dragons += 1
                elif killer:
                    red_dragons += 1

    return SegmentContext(
        blue_gold=blue_gold,
        red_gold=red_gold,
        gold_diff=blue_gold - red_gold,
        blue_kills=blue_kills,
        red_kills=red_kills,
        blue_towers=blue_towers,
        red_towers=red_towers,
        blue_dragons=blue_dragons,
        red_dragons=red_dragons,
        game_time_min=cutoff / 60000,
    )
