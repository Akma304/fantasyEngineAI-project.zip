"""Run with:  python -m unittest discover -s tests   (or pytest, if installed)."""
import os
import unittest

os.environ["FEAI_OFFLINE"] = "1"

from app import config as C                                    # noqa: E402
from app.cli import auto_squad                                  # noqa: E402
from app.data.loader import build_league, load_league           # noqa: E402
from app.data.sample import generate_sample                     # noqa: E402
from app.engine.core import FantasyEngine                       # noqa: E402
from app.engine.squad import best_xi                            # noqa: E402
from app.engine.xpts import xpts_gw                             # noqa: E402


class EngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = FantasyEngine(load_league(offline=True))
        cls.squad = auto_squad(cls.e)

    # ---- data layer -------------------------------------------------------
    def test_parser_handles_string_numbers_and_nulls(self):
        boot, fx = generate_sample()
        lg = build_league(boot, fx, "demo")
        p = lg.players[0]
        self.assertIsInstance(p.xg, float)
        self.assertIsInstance(p.ownership, float)
        self.assertEqual(lg.next_gw, 9)
        self.assertEqual(len(lg.teams), 20)

    def test_offline_fallback_is_flagged_as_demo(self):
        self.assertTrue(self.e.meta()["is_demo"])

    # ---- captaincy --------------------------------------------------------
    def test_weights_sum_to_one(self):
        self.assertAlmostEqual(sum(C.CAPTAIN_WEIGHTS.values()), 1.0)

    def test_captain_ranking_sorted_and_vice_differs(self):
        r = self.e.captain(top=10)
        scores = [x["score"] for x in r["ranking"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertNotEqual(r["captain"]["team"], r["vice"]["team"])

    def test_strategies_return_valid_pick(self):
        base = self.e.captain()["captain"]
        protect = self.e.captain(strategy="protect")["captain"]
        chase = self.e.captain(strategy="chase")["captain"]
        self.assertGreaterEqual(protect["eo"], base["eo"] - 1e-9)
        self.assertLessEqual(chase["eo"], base["eo"] + 1e-9)

    def test_blank_gw_excluded_and_double_gw_has_two_fixtures(self):
        blank = self.e.captain(gw=30, top=40)["ranking"]
        counts = self.e.ctx.fixture_counts(30)
        blank_short = {self.e.ctx.teams[t].short for t, n in counts.items() if n == 0}
        self.assertTrue(blank_short)
        self.assertFalse({r["team"] for r in blank} & blank_short)
        dgw = self.e.captain(gw=31, top=5)["ranking"]
        self.assertTrue(all(r["fixtures"] == 2 for r in dgw[:3]))

    # ---- xPts -------------------------------------------------------------
    def test_injured_player_projects_zero(self):
        ctx = self.e.ctx
        p = next(p for p in ctx.players.values() if p.status == "i" and p.chance_next == 0)
        self.assertEqual(xpts_gw(ctx, p, 9), 0.0)

    # ---- traps / differentials -------------------------------------------
    def test_traps_are_overperformers_and_buylow_underperformers(self):
        r = self.e.traps(top=30)
        self.assertTrue(all(t["gap_z"] >= C.TRAP_Z_THRESHOLD for t in r["traps"]))
        self.assertTrue(all(b["gap_z"] <= -C.TRAP_Z_THRESHOLD for b in r["buy_low"]))

    def test_differentials_respect_ownership_cap(self):
        rows = self.e.differentials(max_ownership=10, top=30)
        self.assertTrue(rows)
        self.assertTrue(all(r["ownership"] < 10 for r in rows))
        self.assertEqual(rows[0]["score"], max(r["score"] for r in rows))

    # ---- hits -------------------------------------------------------------
    def test_identical_swap_has_no_gain(self):
        pid = self.squad[0]
        r = self.e.hit([(pid, pid)], free_transfers=1)
        self.assertEqual(r["expected_gain"], 0.0)
        self.assertEqual(r["verdict"], "HOLD")

    def test_hit_cost_counts_only_extra_transfers(self):
        a, b = self.squad[2:4], self.squad[5:7]
        r = self.e.hit([(a[0], a[1]), (b[0], b[1])], free_transfers=1)
        self.assertEqual((r["hits"], r["hit_cost"]), (1, 4))
        r0 = self.e.hit([(a[0], a[1]), (b[0], b[1])], free_transfers=2)
        self.assertEqual(r0["hit_cost"], 0)

    # ---- squad / chips ----------------------------------------------------
    def test_best_xi_is_legal(self):
        ctx = self.e.ctx
        sq = [ctx.players[i] for i in self.squad]
        xp = {p.id: xpts_gw(ctx, p, 9) for p in sq}
        sel = best_xi(sq, xp)
        self.assertEqual(len(sel["xi"]), 11)
        self.assertEqual(len(sel["bench"]), 4)
        self.assertEqual(sel["bench"][0].pos, 1)                 # backup GK first
        d, m, f = (int(x) for x in sel["formation"].split("-"))
        self.assertTrue(3 <= d <= 5 and 2 <= m <= 5 and 1 <= f <= 3)

    def test_chip_planner_finds_blank_and_double(self):
        plan = self.e.chips(self.squad, start_gw=29, horizon=4)
        tl = {r["gw"]: r for r in plan["timeline"]}
        self.assertEqual(tl[30]["league_blank_teams"], 8)
        self.assertEqual(tl[31]["league_double_teams"], 8)
        self.assertEqual(plan["recommendations"]["FH"]["best_gw"], 31)

    def test_matches_probabilities_sum_to_one_and_blank_gw_empty(self):
        for m in self.e.matches():
            self.assertAlmostEqual(m["p_home"] + m["p_draw"] + m["p_away"], 1.0, delta=0.01)
        self.assertEqual(len(self.e.matches(30)), 6)            # 10 fixtures - 4 moved to GW31
        self.assertEqual(len(self.e.matches(31)), 14)

    def test_auto_squad_is_valid(self):
        r = self.e.analyze_squad(self.e.auto_squad())
        self.assertTrue(r["valid"], r["errors"])

    def test_full_squad_analysis(self):
        r = self.e.analyze_squad(self.squad, bank=0.5)
        self.assertTrue(r["valid"], r["errors"])
        self.assertEqual(len(r["xi"]), 11)
        self.assertTrue(r["transfer_options"])

    def test_invalid_squad_reports_errors(self):
        r = self.e.analyze_squad(self.squad[:14])
        self.assertFalse(r["valid"])


if __name__ == "__main__":
    unittest.main()
