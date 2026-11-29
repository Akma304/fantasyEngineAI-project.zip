"""Plain dataclasses shared by every module (no third-party dependencies)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

POS_NAMES = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}


@dataclass(slots=True)
class Team:
    id: int
    name: str
    short: str
    str_att_home: float = 1200
    str_att_away: float = 1200
    str_def_home: float = 1200
    str_def_away: float = 1200


@dataclass(slots=True)
class Player:
    id: int
    name: str
    team_id: int
    pos: int                       # 1 GK, 2 DEF, 3 MID, 4 FWD
    price: float                   # in £m
    ownership: float               # selected_by_percent
    form: float = 0.0
    points: int = 0
    minutes: int = 0
    starts: int = 0
    goals: int = 0
    assists: int = 0
    xg: float = 0.0
    xa: float = 0.0
    xgi: float = 0.0
    xgc: float = 0.0
    bps: int = 0
    clean_sheets: int = 0
    threat: float = 0.0
    status: str = "a"              # a, d, i, s, u, n
    chance_next: Optional[int] = None
    news: str = ""
    pen_order: Optional[int] = None
    corner_order: Optional[int] = None
    dfk_order: Optional[int] = None
    penalties_xg: Optional[float] = None   # optional np-xG helper if the source has it
    transfers_in_event: int = 0
    transfers_out_event: int = 0

    @property
    def pos_name(self) -> str:
        return POS_NAMES[self.pos]


@dataclass(slots=True)
class Fixture:
    gw: int
    home: int
    away: int
    finished: bool = False
    home_fdr: int = 3
    away_fdr: int = 3


@dataclass(slots=True)
class LeagueData:
    players: list[Player]
    teams: list[Team]
    fixtures: list[Fixture]
    next_gw: int
    source: str = "live"           # "live" | "cache" | "demo"
    notes: list[str] = field(default_factory=list)
