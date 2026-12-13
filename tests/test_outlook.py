import unittest
from app.data.loader import load_league
from app.engine.core import FantasyEngine


class OutlookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = FantasyEngine(load_league(offline=True))

    def test_shape(self):
        o = self.e.outlook()
        self.assertEqual(o["gw"], self.e.ctx.gw)
        self.assertTrue(o["swings"]["attack_improving"])
        self.assertLessEqual(len(o["market"]["risers"]), 8)
        self.assertTrue(all("net_transfers" in r for r in o["market"]["risers"]))

    def test_news_limited_to_squad(self):
        ids = list(self.e.ctx.players)[:15]
        for r in self.e.outlook(squad_ids=ids)["news"]:
            self.assertIn(r["id"], ids)

    def test_swings_sorted(self):
        sw = self.e.outlook()["swings"]["attack_improving"]
        vals = [r["attack_swing"] for r in sw]
        self.assertEqual(vals, sorted(vals, reverse=True))


if __name__ == "__main__":
    unittest.main()
