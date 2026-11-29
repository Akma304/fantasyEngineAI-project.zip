"""Differential finder: low ownership + high projected upside + secure minutes.

score = 45 * pct(xPts over horizon) + 25 * pct(xGI/90) + 15 * minutes security
      + 10 * set-piece role + 5 * (how far below the ownership cap)
"""
from __future__ import annotations

import bisect

from .. import config as C
from .captaincy import set_piece_score
from .context import LeagueContext
from .xpts import xpts_horizon


def find(ctx: LeagueContext, gw: int | None = None, horizon: int = 4,
         max_ownership: float = C.DIFF_MAX_OWNERSHIP, pos: int | None = None,
         max_price: float | None = None, top: int = 15) -> list[dict]:
    gw = gw or ctx.gw
    pool = [p for p in ctx.players.values() if p.minutes >= 270 and ctx.availability(p)[0] >= 0.7]
    xp = {p.id: xpts_horizon(ctx, p, gw, horizon) for p in pool}
    xgi90 = {p.id: ctx.ceiling_value(p) for p in pool}
    xp_sorted, xgi_sorted = sorted(xp.values()), sorted(xgi90.values())
    pct = lambda arr, v: 100 * bisect.bisect_left(arr, v) / len(arr)

    rows = []
    for p in pool:
        if p.ownership >= max_ownership or (pos and p.pos != pos) or (max_price and p.price > max_price):
            continue
        pp, p60 = ctx.availability(p)
        score = (45 * pct(xp_sorted, xp[p.id]) / 100 + 25 * pct(xgi_sorted, xgi90[p.id]) / 100
                 + 15 * pp * p60 + 10 * set_piece_score(p) / 100
                 + 5 * (1 - p.ownership / max_ownership))
        rows.append({
            "id": p.id, "name": p.name, "team": ctx.teams[p.team_id].short, "pos": p.pos_name,
            "price": p.price, "ownership": p.ownership,
            "tier": "PUNT_<5%" if p.ownership < C.DIFF_PUNT_OWNERSHIP else "DIFFERENTIAL_<10%",
            "score": round(score, 1), f"xpts_next{horizon}": round(xp[p.id], 1),
            "np_xg90+xa90": round(xgi90[p.id], 2), "form": p.form,
            "run": ctx.run_ease(p, gw, horizon),
            "set_pieces": {"pen": p.pen_order, "corner": p.corner_order, "dfk": p.dfk_order},
        })
    rows.sort(key=lambda r: -r["score"])
    return rows[:top]
