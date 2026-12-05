import os
import unittest
import urllib.error

os.environ["FEAI_OFFLINE"] = "1"

from app.data.entry import EntryError, chips_available, estimate_free_transfers   # noqa: E402
from app.data.loader import load_league                                           # noqa: E402
from app.engine.core import FantasyEngine                                         # noqa: E402


class FakeClient:
    """Stands in for FPLClient; returns canned FPL-shaped JSON."""
    def __init__(self, squad, **over):
        self.calls = []
        self.data = {
            "entry/777": {"id": 777, "name": "Test FC", "player_first_name": "Mo", "player_last_name": "S",
                          "summary_overall_rank": 12345, "summary_overall_points": 480},
            "entry/777/history": {"current": [{"event": g, "event_transfers": 1 if g == 4 else 0} for g in range(1, 9)],
                                  "chips": [{"name": "wildcard", "event": 6}]},
            "entry/777/transfers": [],
            "entry/777/event/8/picks": self._picks(squad, chip=None),
        }
        self.data.update(over)

    @staticmethod
    def _picks(squad, chip):
        return {"active_chip": chip, "entry_history": {"bank": 12},
                "picks": [{"element": e, "position": i + 1, "is_captain": i == 12, "is_vice_captain": i == 13}
                          for i, e in enumerate(squad)]}

    def get_json(self, endpoint, key=None, ttl=60):
        self.calls.append(endpoint)
        if endpoint not in self.data:
            raise urllib.error.HTTPError(endpoint, 404, "nf", {}, None)
        return self.data[endpoint]


class EntryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = FantasyEngine(load_league(offline=True))
        cls.e.data.source = "live"          # pretend ids are real so import is allowed
        cls.squad = cls.e.auto_squad()

    def test_basic_import(self):
        r = self.e.import_entry(777, FakeClient(self.squad))
        self.assertEqual(r["squad_ids"], self.squad)
        self.assertEqual(r["captain_id"], self.squad[12])
        self.assertEqual(r["bank"], 1.2)
        self.assertEqual(r["entry"]["name"], "Test FC")
        self.assertEqual(r["chips_available"], ["FH", "BB", "TC"])      # WC used in first half

    def test_pending_transfer_is_applied_to_squad_bank_and_captain(self):
        out_id, new_id = self.squad[12], next(i for i in self.e.ctx.players if i not in self.squad)
        fc = FakeClient(self.squad, **{"entry/777/transfers": [
            {"event": 9, "element_out": out_id, "element_in": new_id, "element_out_cost": 130, "element_in_cost": 100, "time": "t"},
            {"event": 3, "element_out": 1, "element_in": 2, "element_out_cost": 50, "element_in_cost": 50, "time": "t"}]})
        r = self.e.import_entry(777, fc)
        self.assertIn(new_id, r["squad_ids"])
        self.assertNotIn(out_id, r["squad_ids"])
        self.assertEqual(r["captain_id"], new_id)                       # captain was the sold player
        self.assertEqual(r["bank"], 4.2)                                # 1.2 + (13.0 sold - 10.0 bought)
        self.assertEqual(r["pending_transfers"], 1)

    def test_free_hit_week_is_skipped(self):
        fc = FakeClient(self.squad, **{
            "entry/777/event/8/picks": FakeClient._picks(self.squad[::-1], "freehit"),
            "entry/777/event/7/picks": FakeClient._picks(self.squad, None)})
        r = self.e.import_entry(777, fc)
        self.assertEqual(r["picks_gw"], 7)
        self.assertEqual(r["squad_ids"], self.squad)

    def test_unknown_id_gives_friendly_error(self):
        with self.assertRaises(EntryError) as cm:
            self.e.import_entry(999, FakeClient(self.squad))
        self.assertIn("غير موجود", str(cm.exception))

    def test_demo_data_returns_labelled_synthetic_squad(self):
        demo = FantasyEngine(load_league(offline=True))
        r = demo.import_entry(777)
        self.assertEqual(len(r["squad_ids"]), 15)
        self.assertIn("وهمية", r["warnings"][0])

    def test_error_carries_http_status(self):
        with self.assertRaises(EntryError) as cm:
            self.e.import_entry(999, FakeClient(self.squad))
        self.assertEqual(cm.exception.status, 404)

    def test_free_transfer_estimate(self):
        h = lambda used, chips=(): {"current": [{"event": g, "event_transfers": u} for g, u in used.items()],
                                    "chips": [{"name": n, "event": g} for n, g in chips]}
        self.assertEqual(estimate_free_transfers(h({}), 9), 5)                         # never transferred: banked to the cap
        self.assertEqual(estimate_free_transfers(h({g: 1 for g in range(2, 9)}), 9), 1)  # 1 transfer every week
        self.assertEqual(estimate_free_transfers(h({8: 3}), 9), 3)                       # bank was 5, used 3 -> 2, +1
        self.assertEqual(estimate_free_transfers(h({8: 7}), 9), 1)                       # 7 transfers = hits -> empty, +1
        self.assertEqual(estimate_free_transfers(h({8: 15}, [("wildcard", 8)]), 9), 5)   # WC week consumes nothing
        self.assertEqual(estimate_free_transfers(h({}), 2), 1)

    def test_chip_halves(self):
        hist = {"chips": [{"name": "bboost", "event": 5}, {"name": "3xc", "event": 22}]}
        self.assertEqual(chips_available(hist, 9)[0], ["WC", "FH", "TC"])
        self.assertEqual(chips_available(hist, 25)[0], ["WC", "FH", "BB"])


if __name__ == "__main__":
    unittest.main()


class ChipHalfBoundaryTests(unittest.TestCase):
    """Real bootstrap-static: chip set 1 = GW2-19, set 2 = GW20-38."""

    def test_gw19_chip_still_counts_for_first_half_and_resets_at_gw20(self):
        hist = {"chips": [{"name": "wildcard", "event": 19}, {"name": "bboost", "event": 5}]}
        avail19, _ = chips_available(hist, 19)          # planning GW19 -> still first half
        self.assertNotIn("WC", avail19); self.assertNotIn("BB", avail19)
        avail20, _ = chips_available(hist, 20)          # GW20 -> fresh set
        self.assertEqual(sorted(avail20), ["BB", "FH", "TC", "WC"])
        avail21, _ = chips_available({"chips": [{"name": "wildcard", "event": 20}]}, 21)
        self.assertNotIn("WC", avail21)
