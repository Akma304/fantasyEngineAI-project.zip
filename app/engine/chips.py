"""Chip strategy planner (Bench Boost, Triple Captain, Free Hit, Wildcard).

For every GW in the planning window we project the user's squad with the xPts
model, then value each chip:

  BB = xPts of the 4 bench players          (peaks in DGWs with a strong bench)
  TC = xPts of the best captain candidate   (the extra x1 multiplier)
  FH = 0.85 * (best-possible XI - my XI)    (peaks in BGWs / DGWs; haircut for
                                             budget & club caps ignored here)
  WC = squad health: injured / rotation / bad-run players + blanks/doubles ahead
"""
from __future__ import annotations

from .. import config as C
from .context import LeagueContext
from .squad import best_xi
from .xpts import xpts_gw

CHIPS = ("WC", "FH", "BB", "TC")


def plan(ctx: LeagueContext, squad_ids: list[int], available: list[str] | None = None,
         start_gw: int | None = None, horizon: int = 8) -> dict:
    start = start_gw or ctx.gw
    available = [c.upper() for c in (available or CHIPS)]
    squad = [ctx.players[i] for i in squad_ids]
    window = range(start, min(start + horizon, ctx.last_gw + 1))
    top_pool = {pos: sorted((p for p in ctx.players.values() if p.pos == pos and ctx.availability(p)[0] >= .8),
                            key=lambda p: -p.points)[:25] for pos in (1, 2, 3, 4)}

    timeline = []
    for gw in window:
        xp = {p.id: xpts_gw(ctx, p, gw) for p in squad}
        sel = best_xi(squad, xp)
        counts = ctx.fixture_counts(gw)
        blanks = [p.name for p in squad if counts[p.team_id] == 0]
        doubles = [p.name for p in squad if counts[p.team_id] >= 2]
        all_xp = {p.id: xpts_gw(ctx, p, gw) for ps in top_pool.values() for p in ps}
        ideal = best_xi([p for ps in top_pool.values() for p in ps], all_xp)["xi_xpts"]
        captain_xp = max((xp[p.id] for p in sel["xi"] if p.pos > 1), default=0.0)
        timeline.append({
            "gw": gw, "xi_xpts": round(sel["xi_xpts"], 1),
            "bb_value": round(sum(xp[p.id] for p in squad) - sel["xi_xpts"], 1),
            "tc_value": round(captain_xp, 1),
            "fh_value": round(max(0.0, C.FH_REALISM * ideal - sel["xi_xpts"]), 1),
            "blank_players": blanks, "double_players": doubles,
            "league_blank_teams": sum(1 for c in counts.values() if c == 0),
            "league_double_teams": sum(1 for c in counts.values() if c >= 2),
        })

    flagged = _flagged(ctx, squad, start)
    rec = {
        "BB": _best(timeline, "bb_value", C.BB_MIN_VALUE, start),
        "TC": _best(timeline, "tc_value", C.TC_MIN_VALUE, start),
        "FH": _best(timeline, "fh_value", C.FH_MIN_VALUE, start),
        "WC": _wildcard(timeline, flagged, start),
    }
    rec = {k: v for k, v in rec.items() if k in available}
    return {"start_gw": start, "horizon": horizon, "available": available,
            "recommendations": rec, "squad_health": flagged, "timeline": timeline,
            "notes": ["Free Hit مقدّر بدون قيود الميزانية/النادي (خُصم 15%)."]}


def _best(timeline: list[dict], key: str, threshold: float, start: int) -> dict:
    row = max(timeline, key=lambda r: r[key])
    ok = row[key] >= threshold
    now = ok and row["gw"] == start
    return {"best_gw": row["gw"], "value": row[key], "threshold": threshold,
            "action": "PLAY_NOW" if now else "PLAN" if ok else "WAIT",
            "reason": _reason(key, row, ok, now)}


def _reason(key: str, row: dict, ok: bool, now: bool) -> str:
    name = {"bb_value": "Bench Boost", "tc_value": "Triple Captain", "fh_value": "Free Hit"}[key]
    if not ok:
        return f"لا توجد جولة تستحق {name} حالياً (أفضل قيمة {row[key]} نقطة في GW{row['gw']}) - انتظر DGW/BGW."
    extra = ""
    if key == "bb_value" and row["double_players"]:
        extra = f" ({len(row['double_players'])} لاعب لديهم DGW)"
    if key == "fh_value" and row["blank_players"]:
        extra = f" ({len(row['blank_players'])} من لاعبيك بدون مباراة)"
    return f"{'العب' if now else 'خطّط لـ'} {name} في GW{row['gw']}: قيمة متوقعة +{row[key]} نقطة{extra}."


def _flagged(ctx: LeagueContext, squad, gw: int) -> list[dict]:
    out = []
    for p in squad:
        pp, p60 = ctx.availability(p)
        issues = []
        if pp < .75:
            issues.append("إصابة/شك")
        if p.minutes and p60 < .5 and p.pos > 1:
            issues.append("Rotation")
        if ctx.mean_ease(p, gw, 4) < 35:
            issues.append("فكسشر صعبة")
        if issues:
            out.append({"id": p.id, "name": p.name, "issues": issues})
    return out


def _wildcard(timeline: list[dict], flagged: list[dict], start: int) -> dict:
    swing = [r["gw"] for r in timeline[:4] if r["league_blank_teams"] or r["league_double_teams"]]
    need = len(flagged) >= C.WC_FLAGGED_MIN or (len(flagged) >= C.WC_FLAGGED_MIN - 1 and swing)
    gw = start if need else (swing[0] - 1 if swing and swing[0] > start else start)
    reason = (f"{len(flagged)} لاعبين فيهم مشاكل - Wildcard الآن يرمّم الهيكل."
              if need else "الفريق بصحة جيدة؛ احتفظ بالـ WC لما قبل أول BGW/DGW كبير.")
    return {"best_gw": gw, "value": len(flagged), "threshold": C.WC_FLAGGED_MIN,
            "action": "PLAY_NOW" if need else "WAIT", "reason": reason}
