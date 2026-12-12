"""LeagueContext: shared, pre-computed league state used by every algorithm.

It owns
  * fixture lookups (team, GW) -> [(opponent, is_home)]
  * the team-level expected-goals model (observed xG blended with FPL strength)
  * per-position priors + Bayesian shrinkage for per-90 rates
  * percentile pools used to normalise form / ceiling to 0-100
"""
from __future__ import annotations

import bisect
import math
import statistics
from collections import defaultdict
from dataclasses import dataclass

from .. import config as C
from ..models import LeagueData, Player


def clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


@dataclass(slots=True)
class Rates:
    np_xg90: float
    xa90: float
    bps90: float


class LeagueContext:
    def __init__(self, data: LeagueData):
        self.data = data
        self.players: dict[int, Player] = {p.id: p for p in data.players}
        self.teams = {t.id: t for t in data.teams}
        self.gw = data.next_gw
        self._fx: dict[tuple[int, int], list[tuple[int, bool]]] = defaultdict(list)
        self.played: dict[int, int] = defaultdict(int)
        for f in data.fixtures:
            self._fx[(f.home, f.gw)].append((f.away, True))
            self._fx[(f.away, f.gw)].append((f.home, False))
            if f.finished:
                self.played[f.home] += 1
                self.played[f.away] += 1
        self.last_gw = max((f.gw for f in data.fixtures), default=self.gw)
        self._rates: dict[int, Rates] = {}
        self._build_team_rates()
        self._build_priors()
        self._build_pools()

    # ------------------------------------------------------------------ fixtures
    def team_fixtures(self, team_id: int, gw: int) -> list[tuple[int, bool]]:
        return self._fx.get((team_id, gw), [])

    def fixture_counts(self, gw: int) -> dict[int, int]:
        return {t: len(self.team_fixtures(t, gw)) for t in self.teams}

    # --------------------------------------------------------- team-level model
    def _build_team_rates(self) -> None:
        xg: dict[int, float] = defaultdict(float)
        for p in self.players.values():
            xg[p.team_id] += p.xg
        self.team_xg_pg = {t: xg[t] / self.played[t] for t in self.teams if self.played[t] > 0}
        by_team: dict[int, list[tuple[int, float]]] = defaultdict(list)
        for p in self.players.values():
            n = self.played[p.team_id]
            if p.pos in (1, 2) and n and p.minutes >= 0.4 * n * 90:
                by_team[p.team_id].append((p.minutes, p.xgc / (p.minutes / 90)))
        self.team_xgc_pg = {}
        for t, rows in by_team.items():
            top = sorted(rows, reverse=True)[:4]
            self.team_xgc_pg[t] = sum(r for _, r in top) / len(top)
        self.L = clamp(statistics.fmean(self.team_xg_pg.values()), 1.1, 1.8) if self.team_xg_pg else 1.45
        ts = list(self.teams.values())
        self.avg_att = {"home": statistics.fmean(t.str_att_home for t in ts),
                        "away": statistics.fmean(t.str_att_away for t in ts)}
        self.avg_def = {"home": statistics.fmean(t.str_def_home for t in ts),
                        "away": statistics.fmean(t.str_def_away for t in ts)}

    def _w_data(self, team_id: int) -> float:
        return C.DATA_WEIGHT_MAX * min(1.0, self.played[team_id] / C.DATA_WEIGHT_FULL_AT)

    def att_ratio(self, team_id: int, venue: str) -> float:
        """Attack quality relative to league average (1.0 = average)."""
        t = self.teams[team_id]
        s = (t.str_att_home if venue == "home" else t.str_att_away) / (self.avg_att[venue] or 1.0)
        if team_id in self.team_xg_pg:
            w = self._w_data(team_id)
            return w * self.team_xg_pg[team_id] / self.L + (1 - w) * s
        return s

    def def_ratio(self, team_id: int, venue: str) -> float:
        """Goals-conceded multiplier relative to league avg (>1 = leaky defence)."""
        t = self.teams[team_id]
        s = self.avg_def[venue] / ((t.str_def_home if venue == "home" else t.str_def_away) or self.avg_def[venue] or 1.0)
        if team_id in self.team_xgc_pg:
            w = self._w_data(team_id)
            return w * self.team_xgc_pg[team_id] / self.L + (1 - w) * s
        return s

    def fixture_xg(self, team_id: int, opp_id: int, is_home: bool) -> tuple[float, float, float]:
        """-> (xG for team, xG against team, attacking scale vs team's own norm)."""
        v_team, v_opp = ("home", "away") if is_home else ("away", "home")
        h = C.HOME_ADV if is_home else 1 / C.HOME_ADV
        scale = self.def_ratio(opp_id, v_opp) * h
        xgf = self.L * self.att_ratio(team_id, v_team) * scale
        xga = self.L * self.att_ratio(opp_id, v_opp) * self.def_ratio(team_id, v_team) / h
        return clamp(xgf, .3, 3.8), clamp(xga, .3, 3.8), clamp(scale, .45, 2.2)

    def vulnerability(self, opp_id: int, team_is_home: bool) -> float:
        """0-100: how exposed the opponent's defence is (0.7x -> 0, 1.0x avg -> 50, 1.3x -> 100)."""
        r = self.def_ratio(opp_id, "away" if team_is_home else "home")
        return clamp((r - 0.7) / 0.6, 0, 1) * 100

    def cs_prob(self, team_id: int, opp_id: int, is_home: bool) -> float:
        return math.exp(-self.fixture_xg(team_id, opp_id, is_home)[1])

    def run_ease(self, p: Player, gw: int, n: int = 4) -> list[dict]:
        """Per-fixture ease (0-100, higher = better) for the next ``n`` GWs."""
        out = []
        for g in range(gw, min(gw + n, self.last_gw + 1)):
            fxs = self.team_fixtures(p.team_id, g)
            if not fxs:
                out.append({"gw": g, "opp": None, "home": None, "ease": None})
            for opp, home in fxs:
                if p.pos <= 2:
                    ease = clamp((self.cs_prob(p.team_id, opp, home) - .05) / .35, 0, 1) * 100
                else:
                    ease = self.vulnerability(opp, home)
                out.append({"gw": g, "opp": self.teams[opp].short, "home": home, "ease": round(ease, 1)})
        return out

    def mean_ease(self, p: Player, gw: int, n: int = 4) -> float:
        vals = [r["ease"] for r in self.run_ease(p, gw, n) if r["ease"] is not None]
        return statistics.fmean(vals) if vals else 0.0

    # ----------------------------------------------------- per-90 rate modelling
    def np_xg(self, p: Player) -> float:
        """Non-penalty xG. FPL does not publish it, so for 1st-choice takers we
        subtract an estimated penalty xG (or use ``penalties_xg`` if supplied)."""
        if p.penalties_xg is not None:
            pens = p.penalties_xg
        elif p.pen_order == 1:
            pens = min(0.6 * p.xg, (p.minutes / 90) * C.PEN_XG_PER_GAME)
        else:
            pens = 0.0
        return max(0.0, p.xg - pens)

    def _build_priors(self) -> None:
        self.priors = {}
        for pos in (1, 2, 3, 4):
            rows = [p for p in self.players.values() if p.pos == pos and p.minutes >= 270]
            if len(rows) >= 8:
                g = lambda f: statistics.fmean(f(p) / (p.minutes / 90) for p in rows)
                self.priors[pos] = Rates(g(self.np_xg), g(lambda p: p.xa), g(lambda p: p.bps))
            else:
                d = C.PRIORS[pos]
                self.priors[pos] = Rates(d["np_xg90"], d["xa90"], d["bps90"])

    def rates(self, p: Player) -> Rates:
        """Per-90 rates shrunk toward the positional prior (Bayesian smoothing)."""
        if p.id in self._rates:
            return self._rates[p.id]
        pr, k, m = self.priors[p.pos], C.SHRINK_MINUTES, p.minutes
        n90 = m / 90 if m else 0
        raw = (self.np_xg(p) / n90, p.xa / n90, p.bps / n90) if n90 else (0, 0, 0)
        sh = lambda r, prior: (r * m + prior * k) / (m + k)
        out = Rates(sh(raw[0], pr.np_xg90), sh(raw[1], pr.xa90), sh(raw[2], pr.bps90))
        self._rates[p.id] = out
        return out

    def availability(self, p: Player) -> tuple[float, float]:
        """-> (P(plays), P(60+ mins | plays)) from status, news chance & start rate."""
        if p.status in ("i", "s", "u", "n") and not p.chance_next:
            return 0.0, 0.0
        chance = 1.0 if p.chance_next is None else p.chance_next / 100
        if p.status == "d" and p.chance_next is None:
            chance = 0.5
        gp = max(1, self.played[p.team_id])
        if p.minutes == 0:
            return chance * 0.1, 0.5
        start_rate = clamp((p.starts / gp) if p.starts else p.minutes / (gp * 90), 0, 1)
        return chance * min(1.0, 0.1 + 1.05 * start_rate), clamp(start_rate * 0.95, 0.05, 0.97)

    # ------------------------------------------------------------ percentiles
    def ceiling_value(self, p: Player) -> float:
        r = self.rates(p)
        return r.np_xg90 + r.xa90

    def _build_pools(self) -> None:
        pool = [p for p in self.players.values() if p.pos > 1 and p.minutes >= 180]
        self._pool = {
            "form": sorted(p.form for p in pool),
            "ceiling": sorted(self.ceiling_value(p) for p in pool),
        }

    def pct(self, name: str, value: float) -> float:
        arr = self._pool[name]
        if not arr:
            return 50.0
        return 100.0 * bisect.bisect_left(arr, value) / len(arr)
