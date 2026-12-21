import unittest

from scripts.v21_response_operator import Screen, forecast, settle


class ClickPlacements(unittest.TestCase):
    @staticmethod
    def pixels(x):
        frame = [[0]*24 for _ in range(8)]
        for k in range(2, 22, 2):
            frame[4][k] = 5
        for j in (3, 4, 5):
            frame[j][x-1:x+2] = [9]*3
        return frame

    def setUp(self):
        self.rows = [(str(i), (6, b, 4), Screen(self.pixels(a)), Screen(self.pixels(b)))
                     for i, (a, b) in enumerate(((2, 4), (4, 6), (6, 12)), 1)]

    def call(self, version=41, *, enabled=True, at=14):
        return forecast(self.rows, "3", self.rows[-1][-1], (6, at, 4), version=version, placement=enabled)

    def test_rebind_and_overlap(self):
        for old in (self.call(40), self.call(enabled=False), self.call(at=15)):
            self.assertNotIn("placement", [p["kind"] for p in old["parts"]])
        result = self.call()
        self.assertEqual(result["status"], "forecast")
        self.assertEqual(result["scope"], ["1", "2", "3"])
        part, = result["parts"]
        self.assertEqual(part["destination"], (13, 3, 3, 3, 9))
        self.assertEqual(part["underlay"], [0, 0, 0, 0, 5, 0, 0, 0, 0])
        self.assertEqual(len(part["writes"]), 12)

        def receipt(image):
            return dict(game_id="test", guid="guide", levels_completed=0, state="NOT_FINISHED", frame=[image])

        event = dict(event_id="4", before_ref="3", action=dict(id=6, x=14, y=4))
        before, after = receipt(self.pixels(12)), receipt(self.pixels(14))
        self.assertEqual(settle(result, event, before, after)["status"], "supported")
        after["frame"][0][4][13] = 1
        verdict = settle(result, event, before, after)
        self.assertEqual(verdict["status"], "refuted")
        self.assertEqual(verdict["parts"][0]["status"], "refuted")
        self.assertEqual(verdict["score"]["correct"], 12)

    def test_reject_missing_shift_conflict_and_blocked_endpoint(self):
        one = [("3", (6, 8, 4), self.rows[-1][2], Screen(self.pixels(8)))]
        prior = self.rows
        self.rows = self.rows[:2]+one
        self.assertNotIn("placement", [p["kind"] for p in self.call()["parts"]])
        self.rows = prior
        self.rows[-1][-1].pixels[3][14] = 1
        self.assertNotIn("placement", [p["kind"] for p in self.call()["parts"]])

    def test_reject_extra_edits_and_contradictory_origin(self):
        self.rows[-1][-1].pixels[2][10] = 1
        self.assertNotIn("placement", [p["kind"] for p in self.call()["parts"]])
        self.setUp()
        self.rows[-1][-1].pixels[4][6] = 1
        self.assertNotIn("placement", [p["kind"] for p in self.call()["parts"]])
