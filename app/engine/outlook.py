"""Forward-looking views for the AI expert: fixture swings (3-week foresight), BGW/DGW map, market flow.

Everything here is derived from the official FPL data already loaded - nothing is invented.
Price changes depend on FPL's hidden thresholds, so ``market`` only reports the transfer *flow*.
"""
from __future__ import annotations

import statistics

from .context import LeagueContext, clamp


def _team_ease(ctx: LeagueContext, team_id: int, gws: list[int]) -> tuple[float | None, float | None]:
    att, dfn = [], []
    for g in gws:
        for opp, home in ctx.team_fixtures(team_id, g):
            att.append(ctx.vulnerability(opp, home))                                   # 0-100, higher = easier to score against
            dfn.append(clamp((ctx.cs_prob(team_id, opp, home) - .05) / .35, 0, 1) * 100)  # 0-100, higher = easier clean sheet
    f = lambda a: round(statistics.fmean(a), 1) if a else None
    return f(att), f(dfn)


def fixture_swings(ctx: LeagueContext, gw: int, near: int = 2, far: int = 3, top: int = 6) -> dict:
    """Teams whose run improves / worsens: GWs [gw, gw+near) vs [gw+near, gw+near+far)."""
    now_gws = [g for g in range(gw, gw + near) if g <= ctx.last_gw]
    later_gws = [g for g in range(gw + near, gw + near + far) if g <= ctx.last_gw]
    rows = []
    for t in ctx.teams.values():
        a0, d0 = _team_ease(ctx, t.id, now_gws)
        a1, d1 = _team_ease(ctx, t.id, later_gws)
        if a1 is None:
            continue
        rows.append({"team": t.short, "attack_now": a0, "attack_later": a1,
                     "attack_swing": None if a0 is None else round(a1 - a0, 1),
                     "defence_now": d0, "defence_later": d1,
                     "defence_swing": None if d0 is None else round(d1 - d0, 1),
                     "later_fixtures": [f"{ctx.teams[o].short}({'H' if h else 'A'})"
                                        for g in later_gws for o, h in ctx.team_fixtures(t.id, g)]})
    by = lambda k, rev: sorted([r for r in rows if r[k] is not None], key=lambda r: r[k], reverse=rev)[:top]
    return {"window_now": now_gws, "window_later": later_gws,
            "attack_improving": by("attack_swing", True), "attack_worsening": by("attack_swing", False),
            "defence_improving": by("defence_swing", True), "defence_worsening": by("defence_swing", False)}


def gw_map(ctx: LeagueContext, gw: int, n: int = 8) -> list[dict]:
    """Blank / double gameweeks among the already-scheduled fixtures."""
    out = []
    for g in range(gw, min(gw + n, ctx.last_gw + 1)):
        cnt = ctx.fixture_counts(g)
        blanks = sorted(ctx.teams[t].short for t, c in cnt.items() if c == 0)
        doubles = sorted(ctx.teams[t].short for t, c in cnt.items() if c >= 2)
        if blanks or doubles:
            out.append({"gw": g, "blank": blanks, "double": doubles})
    return out


def market(ctx: LeagueContext, top: int = 8, min_own: float = 1.0) -> dict:
    """Transfer flow this GW (proxy for price pressure) + FPL's own injury/availability news."""
    rows = []
    for p in ctx.players.values():
        if p.ownership < min_own:
            continue
        rows.append({"id": p.id, "name": p.name, "team": ctx.teams[p.team_id].short, "pos": p.pos_name,
                     "price": p.price, "ownership": p.ownership,
                     "net_transfers": p.transfers_in_event - p.transfers_out_event})
    rows.sort(key=lambda r: -r["net_transfers"])
    return {"risers": rows[:top], "fallers": rows[-top:][::-1]}


def news(ctx: LeagueContext, ids: list[int] | None = None, min_own: float = 5.0, top: int = 15) -> list[dict]:
    """Players with an FPL availability flag (injury / doubt / suspension). ``ids`` limits to a squad."""
    pool = [ctx.players[i] for i in ids if i in ctx.players] if ids else \
        [p for p in ctx.players.values() if p.ownership >= min_own]
    rows = [{"id": p.id, "name": p.name, "team": ctx.teams[p.team_id].short, "status": p.status,
             "chance_next": p.chance_next, "news": p.news, "ownership": p.ownership}
            for p in pool if p.status != "a" or (p.chance_next is not None and p.chance_next < 100)]
    rows.sort(key=lambda r: -r["ownership"])
    return rows[:top]
