"""FantasyEngine: the single facade the API / CLI / UI talk to."""
from __future__ import annotations

from ..data.loader import load_league
from ..models import LeagueData
from . import captaincy, chips, differentials, hits, outlook, squad as squad_tools, traps
from .context import LeagueContext
import math

from .xpts import xpts_horizon, xpts_series


class FantasyEngine:
    def __init__(self, data: LeagueData | None = None):
        self.data = data or load_league()
        self.ctx = LeagueContext(self.data)

    # ---------------------------------------------------------------- meta
    def meta(self) -> dict:
        return {"source": self.data.source, "next_gw": self.data.next_gw,
                "is_demo": self.data.source == "demo", "notes": self.data.notes,
                "players": len(self.data.players), "teams": len(self.data.teams)}

    # ---------------------------------------------------------- simple views
    def captain(self, gw=None, top=10, strategy="balanced") -> dict:
        return captaincy.captain_matrix(self.ctx, gw, top, strategy)

    def traps(self, gw=None, horizon=4, top=15) -> dict:
        return traps.detect(self.ctx, gw, horizon, top)

    def differentials(self, **kw) -> list[dict]:
        return differentials.find(self.ctx, **kw)

    def outlook(self, gw=None, squad_ids=None) -> dict:
        gw = gw or self.ctx.gw
        return {"gw": gw, "swings": outlook.fixture_swings(self.ctx, gw), "gw_map": outlook.gw_map(self.ctx, gw),
                "market": outlook.market(self.ctx), "news": outlook.news(self.ctx, squad_ids)}

    def hit(self, moves: list[tuple[int, int]], free_transfers=1, horizon=5, gw=None) -> dict:
        return hits.evaluate(self.ctx, moves, free_transfers, horizon, gw)

    def chips(self, squad_ids, available=None, start_gw=None, horizon=8) -> dict:
        return chips.plan(self.ctx, squad_ids, available, start_gw, horizon)

    # ------------------------------------------------------- team import
    def import_entry(self, entry_id: int, client=None) -> dict:
        """Load a manager's squad by FPL Team ID. With demo data the ids can't match a real
        team, so a clearly-labelled synthetic squad is returned instead (to try the UI)."""
        from ..data.entry import CHIP_KEYS, build_import, fetch_entry
        from ..data.loader import FPLClient
        if self.data.source == "demo" and client is None:
            ids = self.auto_squad()
            return {"entry": {"id": entry_id, "name": "Demo Team (synthetic)", "manager": "", "overall_rank": None,
                              "overall_points": None},
                    "picks_gw": self.data.next_gw - 1, "squad_ids": ids, "captain_id": None, "vice_id": None,
                    "bank": 0.5, "free_transfers": 1, "chips_available": list(CHIP_KEYS.values()), "chips_used": [],
                    "pending_transfers": 0,
                    "warnings": ["⚠️ المحرك يعمل ببيانات تجريبية: الـ Team ID لم يُستخدم وهذه تشكيلة وهمية."]}
        raw = fetch_entry(client or FPLClient(), entry_id, self.data.next_gw)
        return build_import(raw, self.data.next_gw, set(self.ctx.players))

    # ------------------------------------------------------ match deep-dive
    def matches(self, gw: int | None = None) -> list[dict]:
        """Per-fixture xG, clean-sheet odds, win/draw/loss (independent Poisson)."""
        ctx, gw = self.ctx, gw or self.ctx.gw

        def pois(l, k):
            return math.exp(-l) * l ** k / math.factorial(k)

        out = []
        for f in (f for f in self.data.fixtures if f.gw == gw):
            xh, xa, _ = ctx.fixture_xg(f.home, f.away, True)
            ph = pa = pd = 0.0
            for i in range(9):
                for j in range(9):
                    pr = pois(xh, i) * pois(xa, j)
                    ph, pa, pd = (ph + pr, pa, pd) if i > j else (ph, pa + pr, pd) if j > i else (ph, pa, pd + pr)
            t = ctx.teams
            tags = []
            if xh + xa >= 3.5:
                tags.append("Goalfest محتمل")
            if math.exp(-xa) >= .33:
                tags.append(f"CS قوي لـ {t[f.home].short}")
            if math.exp(-xh) >= .33:
                tags.append(f"CS قوي لـ {t[f.away].short}")
            out.append({
                "home": t[f.home].short, "away": t[f.away].short,
                "home_name": t[f.home].name, "away_name": t[f.away].name,
                "xg_home": round(xh, 2), "xg_away": round(xa, 2),
                "cs_home": round(math.exp(-xa), 3), "cs_away": round(math.exp(-xh), 3),
                "p_home": round(ph, 3), "p_draw": round(pd, 3), "p_away": round(pa, 3),
                "total_xg": round(xh + xa, 2), "fdr_home": f.home_fdr, "fdr_away": f.away_fdr,
                "tags": tags,
            })
        return sorted(out, key=lambda m: -m["total_xg"])

    def auto_squad(self) -> list[int]:
        """Greedy value-for-money 15 (2/5/5/3, <=3 per club) - demo / starting point."""
        ctx, gw = self.ctx, self.ctx.gw
        need, chosen, per_club = {1: 2, 2: 5, 3: 5, 4: 3}, [], {}
        ranked = sorted(ctx.players.values(),
                        key=lambda p: -xpts_horizon(ctx, p, gw, 5) / max(p.price, 4.0) ** .5)
        for p in ranked:
            if need[p.pos] and per_club.get(p.team_id, 0) < 3 and ctx.availability(p)[0] >= .75:
                chosen.append(p.id)
                need[p.pos] -= 1
                per_club[p.team_id] = per_club.get(p.team_id, 0) + 1
        return chosen

    # -------------------------------------------------- full squad analysis
    def analyze_squad(self, squad_ids: list[int], bank: float = 0.0, free_transfers: int = 1,
                      available_chips: list[str] | None = None, horizon: int = 5,
                      gw: int | None = None) -> dict:
        ctx, gw = self.ctx, gw or self.ctx.gw
        squad = [ctx.players[i] for i in squad_ids]
        errors = _validate(squad)
        xp = {p.id: sum(xpts_series(ctx, p, gw, 1)) for p in squad}
        sel = squad_tools.best_xi(squad, xp)

        cap = captaincy.captain_matrix(ctx, gw, top=40)
        mine = [r for r in cap["ranking"] if r["id"] in set(squad_ids)]
        lineup = lambda ps: [{"id": p.id, "name": p.name, "pos": p.pos_name,
                              "team": ctx.teams[p.team_id].short, "xpts": round(xp[p.id], 1),
                              "p_play": round(ctx.availability(p)[0], 2)} for p in ps]

        moves = squad_tools.suggest_transfers(ctx, squad, bank, horizon, gw)
        evals = sorted((hits.evaluate(ctx, [m], free_transfers, horizon, gw) for m in moves),
                       key=lambda e: -e["net_vs_rolling_ft"])[:5]
        own_ids = set(squad_ids)
        trap = traps.detect(ctx, gw, 4, 40)
        return {
            "gw": gw, "valid": not errors, "errors": errors,
            "formation": sel["formation"], "xi": lineup(sel["xi"]), "bench": lineup(sel["bench"]),
            "xi_xpts": round(sel["xi_xpts"], 1),
            "captain": mine[0] if mine else None, "vice": mine[1] if len(mine) > 1 else None,
            "traps_in_squad": [t for t in trap["traps"] if t["id"] in own_ids],
            "transfer_options": evals,
            "chips": self.chips(squad_ids, available_chips, gw, 8),
            "total_value": round(sum(p.price for p in squad), 1), "bank": bank,
        }


def _validate(squad) -> list[str]:
    errs = []
    if len(squad) != 15:
        errs.append(f"الفريق يجب أن يحتوي 15 لاعباً (الحالي {len(squad)})")
    need = {1: 2, 2: 5, 3: 5, 4: 3}
    for pos, n in need.items():
        have = sum(1 for p in squad if p.pos == pos)
        if have != n:
            errs.append(f"مراكز غير صحيحة: المركز {pos} يحتاج {n} ولديك {have}")
    if not squad_tools.club_counts_ok(squad):
        errs.append("أكثر من 3 لاعبين من نفس النادي")
    return errs
