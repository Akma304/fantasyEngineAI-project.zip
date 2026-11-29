"""Squad tools: best XI / bench order, club-limit checks, transfer suggestions."""
from __future__ import annotations

from collections import Counter
from itertools import product

from ..models import Player
from .context import LeagueContext
from .xpts import xpts_horizon

FORMATIONS = [(d, m, f) for d, m, f in product((3, 4, 5), (2, 3, 4, 5), (1, 2, 3)) if d + m + f == 10]


def best_xi(players: list[Player], xp: dict[int, float]) -> dict:
    """Pick the highest-xPts legal XI (1 GK, 3-5 DEF, 2-5 MID, 1-3 FWD).
    Bench = backup GK first, then outfield by xPts (FPL auto-sub order)."""
    by_pos = {pos: sorted((p for p in players if p.pos == pos), key=lambda p: -xp[p.id]) for pos in (1, 2, 3, 4)}
    best = None
    for d, m, f in FORMATIONS:
        if len(by_pos[2]) < d or len(by_pos[3]) < m or len(by_pos[4]) < f or not by_pos[1]:
            continue
        xi = by_pos[1][:1] + by_pos[2][:d] + by_pos[3][:m] + by_pos[4][:f]
        total = sum(xp[p.id] for p in xi)
        if best is None or total > best[0]:
            best = (total, f"{d}-{m}-{f}", xi)
    if best is None:
        return {"xi": [], "bench": [], "formation": None, "xi_xpts": 0.0, "bench_xpts": 0.0}
    total, form, xi = best
    ids = {p.id for p in xi}
    rest = [p for p in players if p.id not in ids]
    gk_bench = [p for p in rest if p.pos == 1]
    outfield = sorted((p for p in rest if p.pos != 1), key=lambda p: -xp[p.id])
    bench = gk_bench + outfield
    return {"xi": xi, "bench": bench, "formation": form, "xi_xpts": total,
            "bench_xpts": sum(xp[p.id] for p in bench)}


def club_counts_ok(players: list[Player], limit: int = 3) -> bool:
    return all(c <= limit for c in Counter(p.team_id for p in players).values())


def suggest_transfers(ctx: LeagueContext, squad: list[Player], bank: float, horizon: int,
                      gw: int, per_player: int = 2, candidates: int = 25) -> list[tuple[int, int]]:
    """Cheap candidate generation (OUT, IN) pairs; ``hits.evaluate`` scores them."""
    squad_ids = {p.id for p in squad}
    xp_h = {p.id: xpts_horizon(ctx, p, gw, horizon) for p in ctx.players.values()}
    # weakest-first: unavailable or lowest projected points per position
    outs = sorted(squad, key=lambda p: (ctx.availability(p)[0] >= .75, xp_h[p.id] / max(p.price, 4)))[:6]
    pairs = []
    for out in outs:
        pool = sorted((q for q in ctx.players.values()
                       if q.pos == out.pos and q.id not in squad_ids
                       and q.price <= out.price + bank and ctx.availability(q)[0] >= .75),
                      key=lambda q: -xp_h[q.id])[:candidates]
        n = 0
        for q in pool:
            new = [x for x in squad if x.id != out.id] + [q]
            if club_counts_ok(new):
                pairs.append((out.id, q.id))
                n += 1
                if n == per_player:
                    break
    return pairs
