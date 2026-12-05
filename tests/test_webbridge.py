import json
import os
import unittest

os.environ["FEAI_OFFLINE"] = "1"

from app import serve, webbridge as wb                      # noqa: E402
from app.data.sample import generate_sample                 # noqa: E402


class WebBridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        boot, fx = generate_sample()
        cls.boot, cls.fx = boot, fx
        cls.r = json.loads(wb.load(json.dumps(boot), json.dumps(fx)))

    def test_load_marks_data_live_not_demo(self):
        self.assertEqual(self.r["status"], 200)
        self.assertFalse(self.r["body"]["is_demo"])

    def test_bad_data_is_rejected_never_replaced_by_demo(self):
        r = json.loads(wb.load("{}", "[]"))
        self.assertEqual(r["status"], 502)
        r = json.loads(wb.load(json.dumps({"elements": [], "teams": []}), "[]"))
        self.assertEqual(r["status"], 502)

    def test_get_post_and_unknown(self):
        self.assertEqual(json.loads(wb.get("/api/captain?top=3"))["status"], 200)
        self.assertEqual(json.loads(wb.get("/api/nope"))["status"], 404)
        self.assertEqual(json.loads(wb.get("/api/entry/5"))["status"], 400)     # entry is handled in JS
        self.assertEqual(json.loads(wb.post("/api/hit", json.dumps({"moves": [{"out_id": -1, "in_id": -2}]})))["status"], 422)

    def test_entry_from_bundle_with_freehit_walkback(self):
        e = serve.engine()
        squad = e.auto_squad()
        mk = lambda chip: {"active_chip": chip, "entry_history": {"bank": 12},
                           "picks": [{"element": i, "position": n + 1, "is_captain": n == 12, "is_vice_captain": n == 13}
                                     for n, i in enumerate(squad)]}
        gw = e.data.next_gw - 1
        bundle = {"entry/7": {"id": 7, "name": "T"}, "entry/7/history": {"current": [], "chips": []},
                  "entry/7/transfers": [], f"entry/7/event/{gw}/picks": mk("freehit"),
                  f"entry/7/event/{gw - 1}/picks": mk(None)}
        r = json.loads(wb.entry(7, json.dumps(bundle)))
        self.assertEqual(r["status"], 200)
        self.assertEqual(r["body"]["squad_ids"], squad)
        self.assertEqual(r["body"]["picks_gw"], gw - 1)
        r = json.loads(wb.entry(7, json.dumps({"entry/7": {}})))
        self.assertEqual(r["status"], 404)


if __name__ == "__main__":
    unittest.main()
