"""Hit (-4) cost calculator: expected value + risk of a transfer plan.

For each move (OUT -> IN):  gain = sum xPts(IN) - sum xPts(OUT) over the horizon.
Net = total gain - 4 * hits - FT_BANK_VALUE * (free transfers consumed).
Uncertainty: weekly FPL points are noisy, so we model sd_gw = 1.8 + 0.85*sqrt(mu)
per player, assume independence, and report P(net > 0) with a normal CDF.
"""
from __future__ import annotations

import math

from .. import config as C
from .context import LeagueContext
from .xpts import xpts_series


def _sd(series: list[float]) -> float:
    return math.sqrt(sum((1.8 + 0.85 * math.sqrt(max(mu, 0.5))) ** 2 for mu in series))


def _phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def evaluate(ctx: LeagueContext, moves: list[tuple[int, int]], free_transfers: int = 1,
             horizon: int = 5, gw: int | None = None) -> dict:
    gw = gw or ctx.gw
    n_moves = len(moves)
    hits = max(0, n_moves - free_transfers)
    cost = C.HIT_COST * hits
    ft_used = min(n_moves, free_transfers)

    per_gw_gain: list[float] = []
    var, details = 0.0, []
    forced = False
    for out_id, in_id in moves:
        p_out, p_in = ctx.players[out_id], ctx.players[in_id]
        s_out, s_in = xpts_series(ctx, p_out, gw, horizon), xpts_series(ctx, p_in, gw, horizon)
        if not per_gw_gain:
            per_gw_gain = [0.0] * len(s_out)
        for i, (a, b) in enumerate(zip(s_in, s_out)):
            per_gw_gain[i] += a - b
        var += _sd(s_in) ** 2 + _sd(s_out) ** 2
        if ctx.availability(p_out)[0] < 0.25:
            forced = True
        details.append({
            "out": {"id": p_out.id, "name": p_out.name, "price": p_out.price, "xpts": round(sum(s_out), 1)},
            "in": {"id": p_in.id, "name": p_in.name, "price": p_in.price, "xpts": round(sum(s_in), 1)},
            "gain": round(sum(s_in) - sum(s_out), 1),
        })

    gain = sum(per_gw_gain)
    net = gain - cost
    net_vs_roll = net - C.FT_BANK_VALUE * ft_used
    sd = math.sqrt(var) or 1.0
    prob = _phi(net / sd)

    cum, breakeven = 0.0, None
    for i, g in enumerate(per_gw_gain, 1):
        cum += g
        if breakeven is None and cum >= cost:
            breakeven = i

    min_net, min_prob = (C.HIT_MIN_NET, C.HIT_MIN_PROB) if hits else (C.FREE_MIN_NET, C.FREE_MIN_PROB)
    if forced and net_vs_roll > -1:
        verdict = "FORCED"        # the OUT player is not available - move is required anyway
    elif net_vs_roll >= min_net and prob >= min_prob:
        verdict = "TAKE"
    else:
        verdict = "HOLD"

    return {
        "gw": gw, "horizon": horizon, "moves": details, "hits": hits, "hit_cost": cost,
        "expected_gain": round(gain, 1), "net_after_hit": round(net, 1),
        "net_vs_rolling_ft": round(net_vs_roll, 1), "prob_positive": round(prob, 2),
        "breakeven_gws": breakeven, "per_gw_gain": [round(g, 1) for g in per_gw_gain],
        "verdict": verdict, "summary": _summary(verdict, hits, net, prob, breakeven, horizon),
    }


def _ltr(x: str) -> str:
    """Bidi-isolate numbers so "-2.7" is not rendered as "2.7-" inside Arabic text."""
    return f"\u2066{x}\u2069"


def _summary(verdict: str, hits: int, net: float, prob: float, be: int | None, horizon: int) -> str:
    n, pr = _ltr(format(net, "+.1f")), _ltr(format(prob, ".0%"))      # no nested f-strings: py3.10 safe
    if verdict == "FORCED":
        return "حركة إجبارية: اللاعب الخارج غير متاح - نفّذها بأقل تكلفة ممكنة."
    if verdict == "TAKE":
        tail = f"، تعوّض الـ Hit خلال {be} جولة." if hits and be else "."
        return f"✅ نفّذ الحركة: صافي متوقع {n} نقطة (احتمال الربح {pr}){tail}"
    why = "ما يغطي تكلفة الـ Hit" if hits else "أقل من قيمة الاحتفاظ بالـ FT"
    return f"⛔ احتفظ: الصافي المتوقع {n} نقطة خلال {horizon} جولات ({why}) واحتمال الربح {pr}."
