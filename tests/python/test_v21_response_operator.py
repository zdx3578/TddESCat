from copy import deepcopy
from itertools import product
import unittest

from scripts.v21_read_routing import paid_rows, plan_order, decide, slot_route
from scripts.v21_response_operator import OperatorAudit, Screen, forecast, settle, attempt


class ResponseOperatorTest(unittest.TestCase):
    def test_verifier_binds_prediction_and_scores_all_omissions(self):
        session = dict(response_operator_version=1)
        batches = []
        history = []

        def scene(x, level=0):
            pixels = [[0]*8 for _ in range(5)]
            pixels[1][x] = pixels[2][x] = 3
            pixels[4][1:x+1] = [9]*x
            return dict(frame=[pixels], game_id="a", guid="g", levels_completed=level, state="NOT_FINISHED")

        prior = scene(6)
        for i, (x, level) in enumerate(((5, 0), (4, 0), (3, 0), (2, 1)), 1):
            event = dict(event_id=str(i), before_ref=str(i-1), action=dict(id=1))
            response = scene(x, level)
            if i == 3:
                response["frame"][-1][0][1] = 7
            current = Screen(prior["frame"][-1])
            p = forecast(history, event["before_ref"], current, (1, -1, -1))
            k = settle(p, event, prior, response)
            d = dict(query_batch=dict(transfer=False), response_operator=p)
            batches.append((session, d, dict(response_operator=k), event, prior, response))
            history.append((event["event_id"], (1, -1, -1), current, Screen(response["frame"][-1])))
            prior = response
        audit = OperatorAudit()
        for b in batches:
            audit.verify(*b)
        self.assertFalse(audit.history)
        checks = [b[2]["response_operator"] for b in batches]
        self.assertEqual([k["status"] for k in checks], ["abstained", "supported", "refuted", "boundary"])
        self.assertEqual(checks[2]["score"]["missed"], 1)
        for mutate in (
                lambda s, d, c: s.update(response_operator_version=True),
                lambda s, d, c: d.pop("response_operator"),
                lambda s, d, c: c.pop("response_operator"),
                lambda s, d, c: d["response_operator"].update(sources=["2"]),
                lambda s, d, c: d["response_operator"].update(command=[6, 0, 1]),
                lambda s, d, c: d["response_operator"]["parts"][0]["writes"].pop(),
                lambda s, d, c: c["response_operator"]["score"].update(correct=True),
                lambda s, d, c: c["response_operator"].update(status="refuted")):
            audit = OperatorAudit()
            audit.verify(*batches[0])
            test = deepcopy(batches[1])
            mutate(*test[:3])
            with self.assertRaises(ValueError):
                audit.verify(*test)
        OperatorAudit().verify({}, {}, {}, *batches[0][3:])

    def test_comparable_equality_rules_require_independent_validation(self):
        own = [1, 1, 2, 3, 3, 2, 3, 1]
        neighbour = own[1:] + own[:1]
        proposal = slot_route("a", own, neighbour, neighbour)
        self.assertIn(18, [p["mask"] for p in proposal["alternatives"]])
        self.assertFalse(proposal["other"])
        self.assertEqual(proposal["certified"], 18)
        self.assertFalse(proposal["order"]["swap"])
        self.assertEqual(proposal["order"]["accessed"], [3])
        own.extend([3, 3])
        neighbour = own[1:] + own[:1]
        proposal = slot_route("c", own, neighbour, neighbour)
        self.assertTrue(proposal["order"]["swap"])
        self.assertEqual(proposal["order"]["accessed"], [3, 3])
        self.assertIsNone(slot_route("b", [1, 2], [2, 1], [1, 2])["certified"])

    def test_complete_hidden_cases(self):
        for flat in product(range(4), repeat=4):
            known = [(x//2, x % 2) for x in flat]
            plan = plan_order(known, 2)
            if plan is None:
                self.assertEqual(len({t for k, t in known}), 1)
                continue
            values, targets = zip(*known)
            for missing in product(range(2), repeat=2):
                actual = max(len(paid_rows(values+ext, targets+missing))
                             for ext in product(range(3), repeat=2))
                self.assertEqual(decide(plan, missing.__getitem__)["swap"], actual < 4)

    def test_paid_reordering_preserves_unseen_inputs_and_directional_evidence(self):
        from collections import Counter
        from tests.bench.v21_operator_replay import protected_order_pair

        ring = [(0, 0), (2, 0), (4, 0), (6, 0), (6, 2), (6, 4), (4, 4), (2, 4), (0, 4), (0, 2)]

        def board(seq):
            pixels = [[0]*7 for _ in range(5)]
            for (x, y), v in zip(ring, seq, strict=True):
                pixels[y][x] = v
            return Screen(pixels)

        def prediction(row):
            return dict(parts=[dict(kind="cycle", ring=ring, attempts=[row])])

        a = board([1, 1, 1, 2, 2, 3, 3, 3, 4, 4])
        b = board([1, 1, 2, 2, 1, 1, 1, 2, 2, 1])
        c = board([1, 1, 1, 3, 2, 3, 3, 3, 4, 4])
        rows = [(str(i), 1, a, b) for i in (1, 2)]
        self.assertEqual(attempt(rows, c, ring, 1, True, certified_search=True, protect_order=False)["status"], "fitted")
        same = attempt(rows, c, ring, 1, True, certified_search=True)
        self.assertTrue(same["swap"])
        self.assertEqual((same["status"], same["order_check"]["kind"]), ("new_input", "alternative_only"))
        self.assertEqual(same["order_check"]["paired_lookup"], dict(first=3, second=3))
        self.assertEqual(same["order_check"]["primary_lookup"], dict(first=20, second=0))
        self.assertEqual((same["paid"], same["paired_paid"]), ([], list(range(1, 11))))
        self.assertEqual(attempt([("1", 1, a, a)], c, ring, 1, True)["order_check"]["kind"], "reference_only")
        changed = board([1, 1, 1, 2, 2, 1, 1, 1, 2, 2])
        costly = attempt([rows[0], ("2", 1, a, changed)], c, ring, 1, True, certified_search=True)
        counts = Counter()
        off = attempt([rows[0], ("2", 1, a, changed)], c, ring, 1, False, certified_search=True)
        protected_order_pair(prediction(costly), prediction(off), counts)
        self.assertEqual(counts["verified_targets_both"], 10)
        self.assertEqual(counts["training_targets_both"] + counts["proposal_targets_both"], 40)
        self.assertEqual((counts["next_training_higher"], costly["status"]), (1, "history_conflict"))

        counts = Counter()
        for prefix in product(range(1, 5), repeat=3):
            current = board([*prefix, 2, 2, 3, 3, 3, 4, 4])
            for direction in (-1, 1):
                live, off = [attempt(rows, current, ring, direction, route, certified_search=True)
                             for route in (True, False)]
                legacy = attempt(rows, current, ring, direction, False, certified_search=True, protect_order=False)
                for key in ("status", "reads", "result", "paired"):
                    self.assertEqual(live[key], legacy[key])
                protected_order_pair(prediction(live), prediction(off), counts)
        self.assertEqual((counts["order_same"], counts["order_neither"], counts["order_alternative_only"]), (6, 64, 58))
        for key, value in (("status", "fitted"), ("reads", []), ("training", "stale")):
            with self.assertRaises(ValueError):
                protected_order_pair(prediction(dict(same, **{key: value})), prediction(same), Counter())

    def test_order_conflict_on_new_pairs(self):
        ring = [(0, 0), (0, 2), (2, 2), (2, 0)]

        def board(colors):
            pixels = [[0]*3 for _ in range(3)]
            for (x, y), c in zip(ring, colors):
                pixels[y][x] = c
            return Screen(pixels)

        a, b = board(range(1, 5)), board([2, 1, 4, 3])
        rows = [("x", (1, -1, -1), a, b)]
        self.assertEqual(attempt(rows, b, ring, 1, True)["status"], "order_conflict")
        self.assertEqual(attempt(rows, b, ring, 1, True)["order_check"]["kind"], "different")
        self.assertEqual(forecast(rows, "x", b, (1, -1, -1))["status"], "partial")


if __name__ == "__main__":
    unittest.main()


class OverlappingMotionTest(unittest.TestCase):
    def test_vacated_and_retained_sites_are_disjoint(self):
        def picture(x, y):
            frame = [[0]*21 for _ in range(19)]
            for i, j in product(range(5), range(3)):
                frame[y+j][x+i] = 8
            return Screen(frame)

        def obs(screen):
            return dict(game_id="e", guid="t", state="NOT_FINISHED", levels_completed=0, frame=[screen.pixels])

        command = (2, -1, -1)
        event = dict(action=dict(id=2), event_id="b", before_ref="a")
        for dx, dy in [(1, 0), (-2, 0), (0, 2), (0, -1)]:
            a, b, c = [picture(7+i*dx, 7+i*dy) for i in range(3)]
            rows = [("a", command, a, b)]
            self.assertFalse(forecast(rows, "a", b, command, version=7)["parts"])
            p = forecast(rows, "a", b, command, version=8)
            motion, = p["parts"]
            self.assertEqual(len(motion["writes"]), 2*(3*abs(dx)+5*abs(dy)))
            self.assertEqual(settle(p, event, obs(b), obs(c))["status"], "supported")
            c.pixels[7+max(dy, 2*dy)][7+max(dx, 2*dx)] = 1
            result = settle(p, event, obs(b), obs(c))
            self.assertEqual(result["parts"][0]["status"], "refuted")
            self.assertEqual(result["score"]["missed"], 1)
        a, b = picture(7, 7), picture(8, 8)
        self.assertFalse(forecast([("a", command, a, b)], "a", b, command, version=8)["parts"])

    def test_opposite_direction_recovers_hidden_strip_colors(self):
        before = Screen([[1, 3, 3, 3, 4, 0, 0], [0, 3, 3, 3, 5, 0, 0]])
        moved = Screen([[1, 0, 3, 3, 3, 0, 0], [0, 0, 3, 3, 3, 0, 0]])
        cmd = (3, -1, -1)
        rows = [("left", cmd, moved, before), ("right", (4, -1, -1), before, moved)]
        p = forecast(rows, "right", moved, cmd, version=8)
        motion, = [p for p in p["parts"] if p["kind"] == "translation" and p["box"][-1] == 3]
        self.assertEqual(motion["underlay"], "right")
        self.assertEqual({w for w in motion["writes"] if w[0] == 4}, {(4, 0, 3, 4), (4, 1, 3, 5)})
