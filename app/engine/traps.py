"""Hype & Trap detector.

Idea: compare what a player *has scored* with what his underlying numbers
(xG, xA, xGC, BPS) say he *should* have scored (points/90 gap, z-scored within
position), then combine with the hype signals the crowd reacts to
(ownership, form, price rises) and the upcoming fixtures.

  TRAP     - overperforming + popular + fixtures not supportive -> regression risk
  WATCH    - partial signals
  BUY_LOW  - underperforming but secure minutes + good fixtures -> haul pending
"""
from __future__ import annotations

import statistics

from .. import config as C
from ..models import Player
from .context import LeagueContext, clamp
from .xpts import underlying_pp90


def _gaps(ctx: LeagueContext) -> dict[int, float]:
    gaps = {}
    for p in ctx.players.values():
        if p.minutes >= C.TRAP_MIN_MINUTES:
            actual = p.points / (p.minutes / 90)
            gaps[p.id] = actual - underlying_pp90(ctx, p)
    return gaps


def detect(ctx: LeagueContext, gw: int | None = None, horizon: int = 4, top: int = 15) -> dict:
    gw = gw or ctx.gw
    gaps = _gaps(ctx)
    by_pos: dict[int, tuple[float, float]] = {}
    for pos in (1, 2, 3, 4):
        vals = [g for pid, g in gaps.items() if ctx.players[pid].pos == pos]
        by_pos[pos] = (statistics.fmean(vals), statistics.pstdev(vals) or 1.0) if len(vals) >= 8 else (0.0, 1.5)

    traps, buy_low = [], []
    for pid, gap in gaps.items():
        p = ctx.players[pid]
        mu, sd = by_pos[p.pos]
        z = (gap - mu) / sd
        ease = ctx.mean_ease(p, gw, horizon)
        pp, p60 = ctx.availability(p)
        hype_form = clamp((ctx.pct("form", p.form) - 60) / 40, 0, 1) if p.pos > 1 else 0.0
        net_in = p.transfers_in_event - p.transfers_out_event
        base = {
            "id": p.id, "name": p.name, "team": ctx.teams[p.team_id].short, "pos": p.pos_name,
            "price": p.price, "ownership": p.ownership, "form": p.form,
            "points_per90": round(p.points / (p.minutes / 90), 2),
            "underlying_per90": round(underlying_pp90(ctx, p), 2),
            "gap_z": round(z, 2), "xgi": round(p.xgi, 2), "goal_involvements": p.goals + p.assists,
            "fixture_ease_next": round(ease, 1),
        }
        if z >= C.TRAP_Z_THRESHOLD:
            score = (45 * clamp(z / 2.5, 0, 1) + 20 * clamp(p.ownership / 25, 0, 1)
                     + 20 * (1 - ease / 100) + 15 * hype_form)
            if net_in > 20000:
                score = min(100, score + 5)            # price-rise bandwagon
            verdict = "TRAP" if score >= C.TRAP_SCORE_TRAP else "WATCH" if score >= C.TRAP_SCORE_WATCH else "FAIR"
            if verdict != "FAIR":
                base.update(score=round(score, 1), verdict=verdict, reasons=_trap_reasons(p, z, ease, base))
                traps.append(base)
        elif z <= -C.TRAP_Z_THRESHOLD and ease >= 55 and pp >= 0.8:
            score = 50 * clamp(-z / 2.5, 0, 1) + 30 * ease / 100 + 20 * pp
            base.update(score=round(score, 1), verdict="BUY_LOW", reasons=_buy_reasons(p, z, ease, base))
            buy_low.append(base)

    traps.sort(key=lambda r: -r["score"])
    buy_low.sort(key=lambda r: -r["score"])
    return {"gw": gw, "horizon": horizon, "traps": traps[:top], "buy_low": buy_low[:top]}


def _trap_reasons(p: Player, z: float, ease: float, b: dict) -> list[str]:
    r = [f"⚠️ Overperforming: {b['points_per90']} نقطة/90 مقابل {b['underlying_per90']} متوقعة من xG/xA (z={z:.1f}) → خطر Regression"]
    if p.ownership >= 15:
        r.append(f"ملكية عالية ({p.ownership:.1f}%) = ضغط EO وأنت تدفع ثمن النقاط الماضية")
    if ease < 45:
        r.append(f"الفكسشر القادمة صعبة (Ease {ease:.0f}/100)")
    if p.transfers_in_event - p.transfers_out_event > 20000:
        r.append("موجة تحويلات داخلة (Hype) - السعر مرتفع عادةً قبل الانهيار")
    return r


def _buy_reasons(p: Player, z: float, ease: float, b: dict) -> list[str]:
    return [f"💎 Underperforming: xGI={b['xgi']} لكن المساهمات الفعلية {b['goal_involvements']} (z={z:.1f}) → Haul قادم",
            f"فكسشر داعمة (Ease {ease:.0f}/100) ودقائقه آمنة"]
