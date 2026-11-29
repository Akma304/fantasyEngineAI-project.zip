"""Captaincy & Vice-Captaincy matrix.

score = 0.25*Form + 0.35*OpponentVulnerability + 0.15*Venue
      + 0.15*SetPieces + 0.10*Ceiling                     (each 0-100)
then   x P(play)  x  (1 + 0.8 per extra fixture)          (DGW aware)

Plus an Effective-Ownership (EO) estimate so the pick can be tuned to the
user's goal: "protect" (shield rank, high EO) vs "chase" (differential captain).
"""
from __future__ import annotations

import math
import statistics

from .. import config as C
from ..models import Player
from .context import LeagueContext, clamp
from .xpts import xpts_gw


def set_piece_score(p: Player) -> float:
    s = {1: 70, 2: 25}.get(p.pen_order, 0)
    s += {1: 18, 2: 8}.get(p.corner_order, 0)
    s += {1: 12, 2: 5}.get(p.dfk_order, 0)
    return min(100.0, float(s))


def _components(ctx: LeagueContext, p: Player, fixtures: list[tuple[int, bool]]) -> dict[str, float]:
    return {
        "form": ctx.pct("form", p.form),
        "opponent": statistics.fmean(ctx.vulnerability(o, h) for o, h in fixtures),
        "venue": statistics.fmean(C.VENUE_SCORE["home" if h else "away"] for _, h in fixtures),
        "set_piece": set_piece_score(p),
        "ceiling": ctx.pct("ceiling", ctx.ceiling_value(p)),
    }


def estimate_eo(rows: list[dict], tau: float = 6.0) -> None:
    """Adds ``captain_share`` and ``eo`` (in-place). Captain share is a softmax over
    the matrix score of the top 10 - the crowd roughly follows the obvious pick.
    EO ~= ownership + captain% (a captained player counts double)."""
    top = rows[:10]
    if not top:
        return
    m = max(r["score"] for r in top)
    exps = [math.exp((r["score"] - m) / tau) for r in top]
    z = sum(exps)
    for r in rows:
        r["captain_share"] = 0.0
        r["eo"] = r["ownership"]
    for r, e in zip(top, exps):
        share = 0.85 * e / z * 100
        r["captain_share"] = round(share, 1)
        r["eo"] = round(r["ownership"] + share, 1)


def captain_matrix(ctx: LeagueContext, gw: int | None = None, top: int = 10,
                   strategy: str = "balanced") -> dict:
    """strategy: balanced | protect (high-EO shield) | chase (differential captain)."""
    gw = gw or ctx.gw
    rows: list[dict] = []
    for p in ctx.players.values():
        if p.pos == 1:
            continue
        pp, _ = ctx.availability(p)
        fixtures = ctx.team_fixtures(p.team_id, gw)
        if pp < 0.25 or not fixtures:
            continue
        comp = _components(ctx, p, fixtures)
        raw = sum(C.CAPTAIN_WEIGHTS[k] * v for k, v in comp.items())
        mult = 1 + C.DGW_EXTRA_FIXTURE_VALUE * (len(fixtures) - 1)
        score = raw * pp * mult
        xp = xpts_gw(ctx, p, gw)
        rows.append({
            "id": p.id, "name": p.name, "team": ctx.teams[p.team_id].short, "pos": p.pos_name,
            "price": p.price, "ownership": p.ownership, "fixtures": len(fixtures),
            "opponents": [f"{ctx.teams[o].short}({'H' if h else 'A'})" for o, h in fixtures],
            "p_play": round(pp, 2), "score": round(score, 2), "xpts": round(xp, 2),
            "captain_ev": round(2 * xp, 2),
            "components": {k: round(v, 1) for k, v in comp.items()},
            "flags": _flags(p, pp, len(fixtures)),
        })
    rows.sort(key=lambda r: -r["score"])
    estimate_eo(rows)
    best = rows[0]["score"] if rows else 1.0
    for r in rows:
        r["score_norm"] = round(100 * r["score"] / best, 1)

    pick = _choose(rows, strategy)
    vice = next((r for r in rows if r["id"] != pick["id"] and r["team"] != pick["team"]), None) \
        if pick else None
    return {"gw": gw, "strategy": strategy, "weights": C.CAPTAIN_WEIGHTS,
            "captain": pick, "vice": vice, "ranking": rows[:top]}


def _choose(rows: list[dict], strategy: str):
    if not rows:
        return None
    best = rows[0]["score"]
    if strategy == "protect":          # shield: highest EO among near-top options
        near = [r for r in rows if r["score"] >= 0.92 * best]
        return max(near, key=lambda r: r["eo"])
    if strategy == "chase":            # punt: lowest EO among strong options
        near = [r for r in rows if r["score"] >= 0.80 * best]
        return min(near, key=lambda r: r["eo"])
    return rows[0]


def _flags(p: Player, pp: float, n_fix: int) -> list[str]:
    f = []
    if n_fix > 1:
        f.append("DGW")
    if pp < 0.9:
        f.append("FITNESS_RISK")
    if p.pen_order == 1:
        f.append("PENALTIES")
    return f
