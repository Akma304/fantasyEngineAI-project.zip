"""Expected-points (xPts) model - the common currency of every other module.

xPts(fixture) = appearance + goals + assists + clean sheet - goals conceded
                + GK saves + bonus + penalty bonus + defensive contribution
All terms are scaled by P(play) and expected minutes. It is a transparent
heuristic (not a trained ML model) - calibrate constants in ``config.py``.
"""
from __future__ import annotations

import math

from .. import config as C
from ..models import Player
from .context import LeagueContext, clamp


def xpts_fixture(ctx: LeagueContext, p: Player, opp: int, is_home: bool) -> float:
    pp, p60 = ctx.availability(p)
    if pp <= 0:
        return 0.0
    _, xga, scale = ctx.fixture_xg(p.team_id, opp, is_home)
    r = ctx.rates(p)
    mins = pp * (0.35 + 0.60 * p60)                       # expected share of 90'
    g = C.GOAL_PTS[p.pos]

    pts = pp * (1 + p60)                                  # appearance (1 / 2 pts)
    pts += mins * scale * (r.np_xg90 * g + r.xa90 * C.ASSIST_PTS)
    if p.pen_order == 1:                                  # penalty-taker premium
        pts += mins * C.PEN_RATE * (C.PEN_CONV * g - (1 - C.PEN_CONV) * 2)
    pts += pp * p60 * math.exp(-xga) * C.CS_PTS[p.pos]    # clean sheet (Poisson)
    if p.pos <= 2:
        pts -= mins * xga / 2.0                           # -1 per 2 goals conceded
    if p.pos == 1:
        pts += pp * p60 * (2.0 + 1.4 * xga) / 3.0         # saves
    pts += mins * clamp((r.bps90 - 12) / 22 * 1.1, 0, 1.3)  # bonus from BPS rate
    pts += pp * p60 * C.DEF_CONTRIB[p.pos]
    return pts


def xpts_gw(ctx: LeagueContext, p: Player, gw: int) -> float:
    cache = ctx.__dict__.setdefault("_xp_cache", {})      # per-context memo
    key = (p.id, gw)
    if key not in cache:
        cache[key] = sum(xpts_fixture(ctx, p, o, h) for o, h in ctx.team_fixtures(p.team_id, gw))
    return cache[key]


def xpts_series(ctx: LeagueContext, p: Player, gw: int, n: int) -> list[float]:
    return [xpts_gw(ctx, p, g) for g in range(gw, min(gw + n, ctx.last_gw + 1))]


def xpts_horizon(ctx: LeagueContext, p: Player, gw: int, n: int) -> float:
    return sum(xpts_series(ctx, p, gw, n))


def underlying_pp90(ctx: LeagueContext, p: Player) -> float:
    """Points/90 the player *should* have scored given his raw xG/xA/xGC so far.
    Used by the trap detector (compare with actual points/90)."""
    n90 = p.minutes / 90
    if n90 <= 0:
        return 0.0
    xgc90 = p.xgc / n90
    g = C.GOAL_PTS[p.pos]
    pts = 2.0 + (p.xg / n90) * g + (p.xa / n90) * C.ASSIST_PTS
    pts += math.exp(-xgc90) * C.CS_PTS[p.pos]
    if p.pos <= 2:
        pts -= xgc90 / 2
    pts += clamp((p.bps / n90 - 12) / 22 * 1.1, 0, 1.3)
    return pts + C.DEF_CONTRIB[p.pos]
