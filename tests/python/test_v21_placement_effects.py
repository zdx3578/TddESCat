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

    def test_small_screen_and_unreadable_historical_click(self):
        from scripts.v21_placement_probes import placement_probes
        from scripts.v21_placement_effects import learn, point_status, read_status

        pixels = self.pixels(2)
        self.assertEqual(point_status(pixels, 23, 7), "readable")
        self.assertEqual(point_status(pixels, 63, 1), "outside_frame")
        self.assertEqual(point_status(pixels, -1, 0), "invalid_screen_point")
        self.assertEqual(point_status(pixels, True, 0), "invalid_screen_point")
        self.assertEqual(read_status(pixels, pixels[:-1], 2, 4), "frame_change")
        candidates = [dict(reason="probe_visible_object", source="intervention", control=False,
                           action=dict(id=6, x=x, y=4)) for x in (10, 14, 18, 63)]
        current = self.rows[-1][-1]
        self.assertEqual(set(placement_probes(self.rows, current, candidates)), {(10, 4), (14, 4), (18, 4)})
        for i, (event, _, old, new) in enumerate(self.rows):
            for row in ((event, (6, 63, 63), old, new), (event, (6, 2, 4), Screen(pixels[:2]), new)):
                history = self.rows.copy()
                history[i] = row
                self.assertIsNone(learn(history, 5))
                self.assertFalse(placement_probes(history, current, candidates))
        self.assertNotIn("placement", [part["kind"] for part in self.call(at=63)["parts"]])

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

    def test_compare_only_observed_shifts_and_preserve_unissued_alternative(self):
        from scripts.v21_placement_probes import placement_choice, placement_probes, bound_placement
        from tests.bench.v21_operator_replay import reviewed_arbitration

        candidates = {x: dict(question=f"test{x}", source="intervention", control=False, reason="probe_visible_object",
                              action=dict(id=6, x=x, y=4)) for x in (8, 10, 14, 18, 20)}
        evidence = placement_probes(self.rows, self.rows[-1][-1], candidates.values())
        self.assertEqual({k[0]: p["span"] for k, p in evidence.items()}, {10: -2, 14: 2, 18: 6})
        for (x, _), probe in evidence.items():
            candidates[x]["placement_probe"] = probe
        for tied in ([10, 14, 18], [14, 18]):
            winner, trial = placement_choice(candidates, tied)
            self.assertEqual(winner, 18)
            self.assertEqual(trial["without"]["action"], candidates[tied[0]]["action"])
            arb = dict(choice=candidates[winner], service_index=7, candidates=list(candidates.values()),
                       comparison=dict(placement_experiment=trial))
            check = reviewed_arbitration(arb)
            self.assertTrue(bound_placement(check, candidates[winner]["action"]))
            self.assertFalse(bound_placement(dict(check, candidates=[candidates[winner]]), candidates[winner]["action"]))
        self.assertIsNone(placement_choice(candidates, [8, 14, 18]))
        self.assertIsNone(placement_choice(candidates, [18, 14]))
        candidates[18]["control"] = True
        self.assertIsNone(placement_choice(candidates, [14, 18]))
