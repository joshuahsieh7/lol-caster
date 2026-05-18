from __future__ import annotations

from pydantic import BaseModel, Field


class Position(BaseModel):
    x: int
    y: int


class ParticipantFrame(BaseModel):
    participant_id: int = Field(alias="participantId")
    position: Position
    current_gold: int = Field(alias="currentGold", default=0)
    total_gold: int = Field(alias="totalGold", default=0)
    level: int = 1
    xp: int = 0
    minions_killed: int = Field(alias="minionsKilled", default=0)
    jungle_minions_killed: int = Field(alias="jungleMinionsKilled", default=0)

    model_config = {"populate_by_name": True}


class TimelineEvent(BaseModel):
    type: str
    timestamp: int  # milliseconds
    killer_id: int = Field(alias="killerId", default=0)
    victim_id: int = Field(alias="victimId", default=0)
    assisting_participant_ids: list[int] = Field(
        alias="assistingParticipantIds", default_factory=list
    )
    position: Position | None = None
    monster_type: str | None = Field(alias="monsterType", default=None)
    monster_sub_type: str | None = Field(alias="monsterSubType", default=None)
    building_type: str | None = Field(alias="buildingType", default=None)
    tower_type: str | None = Field(alias="towerType", default=None)
    lane_type: str | None = Field(alias="laneType", default=None)
    team_id: int = Field(alias="teamId", default=0)
    item_id: int = Field(alias="itemId", default=0)
    skill_slot: int = Field(alias="skillSlot", default=0)
    multi_kill_length: int = Field(alias="multiKillLength", default=0)

    model_config = {"populate_by_name": True}


class TimelineFrame(BaseModel):
    timestamp: int
    participant_frames: dict[str, ParticipantFrame] = Field(
        alias="participantFrames", default_factory=dict
    )
    events: list[TimelineEvent] = Field(default_factory=list)

    model_config = {"populate_by_name": True}


class TimelineInfo(BaseModel):
    frame_interval: int = Field(alias="frameInterval", default=60000)
    frames: list[TimelineFrame] = Field(default_factory=list)

    model_config = {"populate_by_name": True}


class TimelineDto(BaseModel):
    metadata: dict = Field(default_factory=dict)
    info: TimelineInfo

    model_config = {"populate_by_name": True}


class Participant(BaseModel):
    participant_id: int = Field(alias="participantId")
    puuid: str = ""
    summoner_name: str = Field(alias="summonerName", default="")
    riot_id_game_name: str = Field(alias="riotIdGameName", default="")
    champion_name: str = Field(alias="championName", default="")
    champion_id: int = Field(alias="championId", default=0)
    team_id: int = Field(alias="teamId", default=0)
    team_position: str = Field(alias="teamPosition", default="")
    kills: int = 0
    deaths: int = 0
    assists: int = 0
    total_damage_dealt_to_champions: int = Field(
        alias="totalDamageDealtToChampions", default=0
    )
    gold_earned: int = Field(alias="goldEarned", default=0)
    win: bool = False

    model_config = {"populate_by_name": True}

    @property
    def display_name(self) -> str:
        return self.riot_id_game_name or self.summoner_name or f"Player {self.participant_id}"


class TeamObjective(BaseModel):
    first: bool = False
    kills: int = 0


class TeamObjectives(BaseModel):
    baron: TeamObjective = Field(default_factory=TeamObjective)
    champion: TeamObjective = Field(default_factory=TeamObjective)
    dragon: TeamObjective = Field(default_factory=TeamObjective)
    herald: TeamObjective = Field(default_factory=TeamObjective, alias="riftHerald")
    tower: TeamObjective = Field(default_factory=TeamObjective)

    model_config = {"populate_by_name": True}


class Team(BaseModel):
    team_id: int = Field(alias="teamId")
    win: bool = False
    objectives: TeamObjectives = Field(default_factory=TeamObjectives)

    model_config = {"populate_by_name": True}


class MatchInfo(BaseModel):
    game_duration: int = Field(alias="gameDuration", default=0)
    game_mode: str = Field(alias="gameMode", default="")
    game_version: str = Field(alias="gameVersion", default="")
    participants: list[Participant] = Field(default_factory=list)
    teams: list[Team] = Field(default_factory=list)

    model_config = {"populate_by_name": True}


class MatchDto(BaseModel):
    metadata: dict = Field(default_factory=dict)
    info: MatchInfo

    model_config = {"populate_by_name": True}

    def get_participant(self, participant_id: int) -> Participant | None:
        for p in self.info.participants:
            if p.participant_id == participant_id:
                return p
        return None

    def get_team_participants(self, team_id: int) -> list[Participant]:
        return [p for p in self.info.participants if p.team_id == team_id]
